"""Tenant-isolated admissions and public engagement for school websites.

Applicant records and documents are private application data. Public endpoints
expose only school configuration, acknowledgements, and token-authorized tracking.
"""
import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, abort, jsonify, render_template_string, request, send_file
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from werkzeug.utils import secure_filename

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
DOCUMENT_TYPES = {
    ".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-")),
    ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
}
DEFAULT_FIELDS = [
    {"key": "full_name", "label": "Applicant full name", "type": "text", "required": True},
    {"key": "email", "label": "Email address", "type": "email", "required": True},
    {"key": "phone", "label": "Phone number", "type": "tel", "required": False},
    {"key": "grade_applying", "label": "Grade or class applying for", "type": "text", "required": True},
    {"key": "academic_year", "label": "Academic year", "type": "text", "required": True},
    {"key": "date_of_birth", "label": "Date of birth", "type": "date", "required": False},
    {"key": "guardian_name", "label": "Parent or guardian name", "type": "text", "required": False},
    {"key": "message", "label": "Additional information", "type": "textarea", "required": False},
]
FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,100}@[^@\s.]+(?:\.[^@\s.]+)+$")
APPLICATION_STATES = {
    "submitted", "under_review", "information_requested", "accepted",
    "waitlisted", "rejected", "withdrawn",
}
ENGAGEMENT_KINDS = {"inquiry", "contact_request", "event_registration"}


def initialize_school_admissions_schema(connection_factory):
    connection = connection_factory()
    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS school_admissions_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
            opens_at TEXT,
            closes_at TEXT,
            periods_json TEXT NOT NULL DEFAULT '[]',
            fields_json TEXT NOT NULL DEFAULT '[]',
            consent_text TEXT NOT NULL DEFAULT 'I consent to this school processing my information for this request.',
            consent_version INTEGER NOT NULL DEFAULT 1,
            retention_days INTEGER NOT NULL DEFAULT 365 CHECK(retention_days BETWEEN 30 AND 3650),
            updated_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(school_id,website_id)
        );
        CREATE TABLE IF NOT EXISTS school_admissions_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            reference TEXT NOT NULL UNIQUE,
            tracking_token_hash TEXT NOT NULL,
            applicant_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL DEFAULT '',
            grade_applying TEXT NOT NULL,
            academic_year TEXT NOT NULL,
            answers_json TEXT NOT NULL DEFAULT '{}',
            consent_text TEXT NOT NULL,
            consent_version INTEGER NOT NULL,
            consent_at TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'submitted'
                CHECK(state IN ('submitted','under_review','information_requested','accepted','waitlisted','rejected','withdrawn')),
            decision_reason TEXT NOT NULL DEFAULT '',
            assigned_to INTEGER REFERENCES users(id),
            decided_by INTEGER REFERENCES users(id),
            decided_at TEXT,
            retention_expires_at TEXT NOT NULL,
            submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(school_id,id)
        );
        CREATE INDEX IF NOT EXISTS idx_school_admissions_applications
            ON school_admissions_applications(school_id,website_id,state,submitted_at);
        CREATE TABLE IF NOT EXISTS school_admissions_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            application_id INTEGER NOT NULL,
            stored_name TEXT NOT NULL,
            original_name TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            byte_size INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            FOREIGN KEY(school_id,application_id)
                REFERENCES school_admissions_applications(school_id,id) ON DELETE CASCADE,
            UNIQUE(school_id,website_id,stored_name)
        );
        CREATE INDEX IF NOT EXISTS idx_school_admissions_documents
            ON school_admissions_documents(school_id,application_id);
        CREATE TABLE IF NOT EXISTS school_admissions_engagement (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('inquiry','contact_request','event_registration')),
            event_slug TEXT NOT NULL DEFAULT '',
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            consent_text TEXT NOT NULL,
            consent_at TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'new',
            retention_expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_school_admissions_engagement
            ON school_admissions_engagement(school_id,website_id,kind,state,created_at);
        CREATE TABLE IF NOT EXISTS school_admissions_rate_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            source_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_school_admissions_rate_events
            ON school_admissions_rate_events(school_id,website_id,source_hash,created_at);
        CREATE TABLE IF NOT EXISTS school_admissions_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            actor_user_id INTEGER REFERENCES users(id),
            application_id INTEGER,
            action TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_school_admissions_audit
            ON school_admissions_audit(school_id,website_id,created_at);
        """)
        columns = {row["name"] for row in connection.execute(
            "PRAGMA table_info(school_admissions_config)"
        ).fetchall()}
        if "periods_json" not in columns:
            connection.execute(
                "ALTER TABLE school_admissions_config ADD COLUMN periods_json TEXT NOT NULL DEFAULT '[]'"
            )
    finally:
        connection.close()


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _json(value, fallback):
    try:
        return json.loads(value or "")
    except (TypeError, ValueError):
        return fallback


def _public_website(connection, slug):
    row = connection.execute(
        """SELECT w.*,s.name AS school_name FROM school_websites w
           JOIN schools s ON s.id=w.school_id
           WHERE w.slug=? AND w.status='published'
             AND s.status='active' AND s.lifecycle_status='active'""",
        (slug,),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def _admin_website(connection, school_id, website_id):
    row = connection.execute(
        """SELECT * FROM school_websites WHERE id=? AND school_id=?""",
        (website_id, school_id),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def _admin_access(connection, website, require_school_context):
    if not current_user.is_authenticated:
        abort(401)
    school_id = require_school_context()
    if not school_id or int(school_id) != int(website["school_id"]):
        abort(404)
    from authorization import has_permission
    if not has_permission(connection, "student.manage_admissions",
                           int(school_id), None, None, None):
        abort(403)
    return int(school_id)


def _config(connection, website):
    row = connection.execute(
        """SELECT * FROM school_admissions_config
           WHERE school_id=? AND website_id=?""",
        (website["school_id"], website["id"]),
    ).fetchone()
    if row is None:
        return {
            "enabled": 0, "opens_at": None, "closes_at": None,
            "periods": [], "fields": DEFAULT_FIELDS,
            "consent_text": "I consent to this school processing my information for this request.",
            "consent_version": 1, "retention_days": 365,
        }
    result = dict(row)
    result["fields"] = _json(result.pop("fields_json"), DEFAULT_FIELDS)
    result["periods"] = _json(result.pop("periods_json", "[]"), [])
    return result


def _validate_config(data):
    enabled = bool(data.get("enabled", False))
    opens_at = str(data.get("opens_at") or "").strip() or None
    closes_at = str(data.get("closes_at") or "").strip() or None
    periods = data.get("periods", [])
    if not isinstance(periods, list) or len(periods) > 12:
        abort(400, description="Configure no more than 12 admissions periods.")
    normalized_periods = []
    for period in periods:
        if not isinstance(period, dict):
            abort(400, description="Each admissions period must be an object.")
        label = str(period.get("label", "")).strip()[:100]
        academic_year = str(period.get("academic_year", "")).strip()[:40]
        start_text = str(period.get("opens_at", "")).strip()
        end_text = str(period.get("closes_at", "")).strip()
        start, end = _iso(start_text), _iso(end_text)
        if not label or not start or not end or start >= end:
            abort(400, description="Each admissions period needs a name and valid opening/closing timestamps.")
        normalized_periods.append({
            "label": label, "academic_year": academic_year,
            "opens_at": start_text, "closes_at": end_text,
            "enabled": bool(period.get("enabled", True)),
        })
    if enabled and not normalized_periods:
        start, end = _iso(opens_at), _iso(closes_at)
        if not start or not end or start >= end:
            abort(400, description="An enabled application period needs valid opening and closing dates, with closing after opening.")
    if enabled and normalized_periods and not any(period["enabled"] for period in normalized_periods):
        abort(400, description="At least one admissions period must be enabled.")
    fields = data.get("fields", DEFAULT_FIELDS)
    if not isinstance(fields, list) or not 1 <= len(fields) <= 25:
        abort(400, description="Configure between 1 and 25 application fields.")
    normalized, seen = [], set()
    allowed_types = {"text", "email", "tel", "date", "textarea", "select"}
    for item in fields:
        if not isinstance(item, dict):
            abort(400, description="Each application field must be an object.")
        key = str(item.get("key", "")).strip()
        label = str(item.get("label", "")).strip()[:100]
        field_type = str(item.get("type", "text")).strip()
        if (not FIELD_KEY_RE.fullmatch(key) or key in seen
                or key in {"csrf_token", "website_url", "consent", "answers", "tracking_token", "reference"}
                or not label or field_type not in allowed_types):
            abort(400, description="Application field keys, labels or types are invalid.")
        seen.add(key)
        field = {"key": key, "label": label, "type": field_type,
                 "required": bool(item.get("required", False))}
        if field_type == "select":
            options = item.get("options", [])
            if not isinstance(options, list) or not 1 <= len(options) <= 30:
                abort(400, description="Select fields require 1 to 30 options.")
            field["options"] = [str(option).strip()[:100] for option in options if str(option).strip()]
            if not field["options"]:
                abort(400, description="Select fields require at least one valid option.")
        normalized.append(field)
    for required in ("full_name", "email", "grade_applying"):
        if required not in seen:
            abort(400, description=f"The {required} field must be included.")
        next(field for field in normalized if field["key"] == required)["required"] = True
    if any(period["academic_year"] for period in normalized_periods):
        if "academic_year" not in seen:
            abort(400, description="Add an academic_year field when periods are tied to academic years.")
        next(field for field in normalized if field["key"] == "academic_year")["required"] = True
    consent_text = str(data.get("consent_text", "")).strip()[:1000]
    if len(consent_text) < 10:
        abort(400, description="Provide a clear consent statement of at least 10 characters.")
    try:
        retention_days = int(data.get("retention_days", 365))
    except (TypeError, ValueError):
        abort(400, description="Retention days must be a number.")
    if not 30 <= retention_days <= 3650:
        abort(400, description="Retention must be between 30 and 3650 days.")
    return {
        "enabled": int(enabled), "opens_at": opens_at, "closes_at": closes_at,
        "periods_json": json.dumps(normalized_periods, sort_keys=True),
        "fields_json": json.dumps(normalized, sort_keys=True),
        "consent_text": consent_text, "retention_days": retention_days,
    }


def _active_periods(config):
    if not config or not config.get("enabled"):
        return []
    now = _now()
    periods = config.get("periods") or []
    if periods:
        return [period for period in periods if period.get("enabled")
                and _iso(period.get("opens_at")) and _iso(period.get("closes_at"))
                and _iso(period["opens_at"]) <= now <= _iso(period["closes_at"])]
    start, end = _iso(config.get("opens_at")), _iso(config.get("closes_at"))
    return ([{"label": "Current application period", "academic_year": "",
              "opens_at": config.get("opens_at"), "closes_at": config.get("closes_at")}]
            if start and end and start <= now <= end else [])


def _period_open(config):
    return bool(_active_periods(config))


def _request_data():
    if request.is_json:
        return request.get_json(silent=True) or {}
    return request.form.to_dict(flat=True)


def _answers(data, config):
    incoming = data.get("answers", data)
    if not isinstance(incoming, dict):
        abort(400, description="Application answers must be an object.")
    fields = config["fields"]
    values = {}
    for field in fields:
        key = field["key"]
        value = str(incoming.get(key, "") or "").strip()
        if len(value) > (5000 if field["type"] == "textarea" else 500):
            abort(400, description=f"{field['label']} is too long.")
        if field.get("required") and not value:
            abort(400, description=f"{field['label']} is required.")
        if (field["type"] == "email" or key == "email") and value and not EMAIL_RE.fullmatch(value):
            abort(400, description=f"{field['label']} is not a valid email address.")
        if field["type"] == "date" and value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                abort(400, description=f"{field['label']} must be a valid date.")
        if field["type"] == "select" and value and value not in field.get("options", []):
            abort(400, description=f"Choose a valid option for {field['label']}.")
        values[key] = value
    if not values.get("full_name") or not values.get("email") or not values.get("grade_applying"):
        abort(400, description="Applicant name, email and grade applying for are required.")
    if not EMAIL_RE.fullmatch(values["email"]):
        abort(400, description="Applicant email address is invalid.")
    periods = config.get("periods") or []
    if periods:
        active_years = {period["academic_year"] for period in _active_periods(config)
                        if period.get("academic_year")}
        if active_years and values.get("academic_year") not in active_years:
            abort(400, description="Choose an academic year with an open admissions period.")
    return values


def _source_hash(connection, website, secret):
    remote = request.remote_addr or "unknown"
    material = f"{website['school_id']}:{website['id']}:{remote}".encode()
    return hmac.new(secret.encode(), material, hashlib.sha256).hexdigest()


def _rate_limit(connection, website, secret, max_requests=5):
    source_hash = _source_hash(connection, website, secret)
    connection.execute(
        "DELETE FROM school_admissions_rate_events WHERE created_at < datetime('now','-1 day')"
    )
    count = connection.execute(
        """SELECT COUNT(*) AS n FROM school_admissions_rate_events
           WHERE school_id=? AND website_id=? AND source_hash=?
             AND created_at >= datetime('now','-15 minutes')""",
        (website["school_id"], website["id"], source_hash),
    ).fetchone()["n"]
    if int(count) >= max_requests:
        abort(429, description="Too many requests. Please try again later.")
    connection.execute(
        """INSERT INTO school_admissions_rate_events
           (school_id,website_id,source_hash) VALUES(?,?,?)""",
        (website["school_id"], website["id"], source_hash),
    )


def _consent(data, config):
    accepted = data.get("consent")
    if str(accepted).lower() not in {"1", "true", "yes", "on"}:
        abort(400, description="Consent is required before submitting this request.")


def _default_assignee(connection, website):
    row = connection.execute(
        """SELECT m.user_id FROM school_memberships m
           JOIN users u ON u.id=m.user_id
           WHERE m.school_id=? AND m.status='active' AND u.status='active'
             AND m.role IN ('admissions_officer','registrar','school_admin','principal')
           ORDER BY CASE m.role WHEN 'admissions_officer' THEN 0
             WHEN 'registrar' THEN 1 WHEN 'school_admin' THEN 2 ELSE 3 END,
             m.is_primary DESC,m.user_id LIMIT 1""",
        (website["school_id"],),
    ).fetchone()
    return int(row["user_id"]) if row else None


def _audit(connection, website, actor_id, action, application_id=None, details=None):
    connection.execute(
        """INSERT INTO school_admissions_audit
           (school_id,website_id,actor_user_id,application_id,action,details_json)
           VALUES(?,?,?,?,?,?)""",
        (website["school_id"], website["id"], actor_id, application_id, action,
         json.dumps(details or {}, sort_keys=True)[:4000]),
    )


def create_school_admissions_blueprint(connection_factory, require_school_context, instance_dir, secret_key):
    bp = Blueprint("school_admissions", __name__)
    private_root = Path(instance_dir) / "private_admissions_documents"

    def _tracking_application(connection, website, reference, token):
        if not token:
            abort(404)
        row = connection.execute(
            """SELECT * FROM school_admissions_applications
               WHERE school_id=? AND website_id=? AND reference=?""",
            (website["school_id"], website["id"], reference),
        ).fetchone()
        if row is None:
            abort(404)
        candidate = hashlib.sha256(str(token).encode()).hexdigest()
        if not hmac.compare_digest(candidate, row["tracking_token_hash"]):
            abort(404)
        if _iso(row["retention_expires_at"]) and _iso(row["retention_expires_at"]) < _now():
            abort(404)
        return row

    def _save_engagement(connection, website, config, kind, data, event_slug=""):
        if str(data.get("website_url", "")).strip():
            return None
        _rate_limit(connection, website, secret_key)
        _consent(data, config)
        name = str(data.get("name", "")).strip()[:160]
        email = str(data.get("email", "")).strip().lower()[:254]
        phone = str(data.get("phone", "")).strip()[:60]
        message = str(data.get("message", "")).strip()[:5000]
        if not name or not EMAIL_RE.fullmatch(email):
            abort(400, description="A name and valid email address are required.")
        if not message and kind != "event_registration":
            abort(400, description="Please include a message.")
        days = int(config.get("retention_days", 365))
        expires = (_now() + timedelta(days=days)).isoformat()
        cursor = connection.execute(
            """INSERT INTO school_admissions_engagement
               (school_id,website_id,kind,event_slug,name,email,phone,message,details_json,
                consent_text,consent_at,retention_expires_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (website["school_id"], website["id"], kind, event_slug, name, email,
             phone, message, json.dumps({}), config["consent_text"],
             _now().isoformat(), expires),
        )
        return int(cursor.lastrowid)

    @bp.get("/school-sites/<website_slug>/admissions/config")
    def public_admissions_config(website_slug):
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            config = _config(connection, website)
            return jsonify({
                "school_name": website["school_name"],
                "enabled": bool(config.get("enabled")),
                "open": _period_open(config),
                "opens_at": config.get("opens_at"),
                "closes_at": config.get("closes_at"),
                "periods": config.get("periods", []),
                "fields": config.get("fields", DEFAULT_FIELDS),
                "consent_text": config["consent_text"],
                "csrf_token": generate_csrf(),
            })
        finally:
            connection.close()


    @bp.get("/school-sites/<website_slug>/admissions/apply")
    def public_admissions_form(website_slug):
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            config = _config(connection, website)
            is_open = _period_open(config)
            template = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ school_name }} — Admissions</title>
<style>
body{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;color:#172033;line-height:1.5}
main{border:1px solid #d9e0e8;border-radius:12px;padding:1.5rem}label{display:block;font-weight:600;margin-top:1rem}
input,select,textarea,button{font:inherit;max-width:100%;width:100%;padding:.65rem;border:1px solid #98a6b8;border-radius:6px;box-sizing:border-box}
input[type=checkbox]{width:auto}button{margin-top:1rem;background:#174a7e;color:white;cursor:pointer}
.notice{padding:.8rem;background:#f1f5f9;border-radius:6px}#honeypot{position:absolute;left:-10000px}
</style></head><body><main><h1>{{ school_name }} admissions</h1>
<p class="notice">{% if is_open %}Applications are currently open. Complete the form below.{% else %}Online applications are currently closed. You can still track an application already submitted.{% endif %}</p>
{% if is_open %}<form id="application-form" data-endpoint="{{ submit_url }}">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<div id="honeypot"><label>Leave this field empty<input name="website_url" tabindex="-1" autocomplete="off"></label></div>
{% for field in fields %}<label for="field-{{ field.key }}">{{ field.label }}{% if field.required %} *{% endif %}</label>
{% if field.type == "textarea" %}<textarea id="field-{{ field.key }}" name="{{ field.key }}" {% if field.required %}required{% endif %}></textarea>
{% elif field.type == "select" %}<select id="field-{{ field.key }}" name="{{ field.key }}" {% if field.required %}required{% endif %}><option value="">Select an option</option>{% for option in field.options %}<option value="{{ option }}">{{ option }}</option>{% endfor %}</select>
{% else %}<input id="field-{{ field.key }}" name="{{ field.key }}" type="{{ field.type }}" {% if field.required %}required{% endif %}>{% endif %}
{% endfor %}
<label><input type="checkbox" name="consent" value="true" required> {{ consent_text }}</label>
<button type="submit">Submit application</button></form>{% endif %}
<section id="receipt" hidden><h2>Application received</h2><p id="receipt-message"></p>
<p><strong>Save your tracking token now.</strong> It is shown only once.</p>
<p id="receipt-token"></p></section>
<section id="documents" hidden><h2>Upload supporting documents</h2>
<form id="document-form" enctype="multipart/form-data" data-endpoint="{{ submit_url }}">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="tracking_token" id="document-token">
<label>PDF, JPEG or PNG document (maximum 5 MB)<input type="file" name="file" accept=".pdf,.jpg,.jpeg,.png" required></label>
<button type="submit">Upload document</button></form></section>
<section><h2>Track an application</h2><form id="tracking-form" data-endpoint="{{ tracking_url }}">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}">
<label>Application reference<input name="reference" required></label>
<label>Tracking token<input name="tracking_token" required></label>
<button type="submit">Check status</button></form><p id="tracking-result" aria-live="polite"></p></section>
<p id="form-result" role="status" aria-live="polite"></p></main>
<script>
const form=document.getElementById('application-form');
if(form){form.addEventListener('submit',async event=>{event.preventDefault();const response=await fetch(form.dataset.endpoint,{method:'POST',body:new FormData(form)});const data=await response.json();if(!response.ok){document.getElementById('form-result').textContent=data.description||data.message||'Unable to submit application.';return;}form.hidden=true;document.getElementById('receipt').hidden=false;document.getElementById('documents').hidden=false;document.getElementById('receipt-message').textContent='Reference: '+data.reference;document.getElementById('receipt-token').textContent=data.tracking_token;document.getElementById('document-token').value=data.tracking_token;document.querySelector('#tracking-form [name=reference]').value=data.reference;document.querySelector('#tracking-form [name=tracking_token]').value=data.tracking_token;});}
document.getElementById('document-form')?.addEventListener('submit',async event=>{event.preventDefault();const form=event.currentTarget;const data=new FormData(form);const reference=document.querySelector('#tracking-form [name=reference]').value;const response=await fetch(form.dataset.endpoint+'/'+encodeURIComponent(reference)+'/documents',{method:'POST',body:data});const result=await response.json();document.getElementById('form-result').textContent=response.ok?'Document uploaded.':(result.description||'Upload failed.');});
document.getElementById('tracking-form').addEventListener('submit',async event=>{event.preventDefault();const form=event.currentTarget;const response=await fetch(form.dataset.endpoint,{method:'POST',body:new FormData(form)});const data=await response.json();document.getElementById('tracking-result').textContent=response.ok?'Status: '+data.state+' — documents received: '+data.documents_received:(data.description||'Unable to find this application.');});
</script></body></html>"""
            return render_template_string(
                template, school_name=website["school_name"], is_open=is_open,
                fields=config.get("fields", DEFAULT_FIELDS),
                consent_text=config["consent_text"], csrf_token=generate_csrf(),
                submit_url=f"/school-sites/{website_slug}/admissions/applications",
                tracking_url="/school-sites/" + website_slug + "/admissions/track",
            )
        finally:
            connection.close()

    @bp.get("/school-sites/<website_slug>/contact/request")
    def public_contact_form(website_slug):
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            config = _config(connection, website)
            template = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Contact {{ school_name }}</title>
<style>body{font-family:system-ui,sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem}label{display:block;margin-top:1rem;font-weight:600}input,textarea,button{font:inherit;width:100%;padding:.65rem;box-sizing:border-box}button{margin-top:1rem}</style></head>
<body><main><h1>Contact {{ school_name }}</h1><form id="contact-form" data-endpoint="{{ endpoint }}">
<input type="hidden" name="csrf_token" value="{{ csrf_token }}"><label>Name<input name="name" required maxlength="160"></label>
<label>Email<input type="email" name="email" required maxlength="254"></label><label>Phone<input name="phone" maxlength="60"></label>
<label>How can we help?<textarea name="message" required maxlength="5000"></textarea></label>
<label><input type="checkbox" name="consent" value="true" required> {{ consent_text }}</label>
<div style="position:absolute;left:-10000px"><label>Leave empty<input name="website_url" tabindex="-1"></label></div>
<button type="submit">Send request</button></form><p id="contact-result" role="status" aria-live="polite"></p></main>
<script>document.getElementById('contact-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.currentTarget;const r=await fetch(f.dataset.endpoint,{method:'POST',body:new FormData(f)});const d=await r.json();document.getElementById('contact-result').textContent=r.ok?d.message:(d.description||'Unable to send request.');if(r.ok)f.reset();});</script></body></html>"""
            return render_template_string(
                template, school_name=website["school_name"],
                endpoint=f"/school-sites/{website_slug}/contact-requests",
                csrf_token=generate_csrf(), consent_text=config["consent_text"],
            )
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/admissions/applications")
    def submit_application(website_slug):
        data = _request_data()
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            config = _config(connection, website)
            if str(data.get("website_url", "")).strip():
                return jsonify({"received": True, "message": "Thank you. Your request was received."}), 202
            if not _period_open(config):
                abort(403, description="This school's application period is currently closed.")
            _rate_limit(connection, website, secret_key)
            _consent(data, config)
            answers = _answers(data, config)
            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            reference = f"ADM-{int(website['school_id']):04d}-{secrets.token_hex(4).upper()}"
            days = int(config.get("retention_days", 365))
            expires = (_now() + timedelta(days=days)).isoformat()
            cursor = connection.execute(
                """INSERT INTO school_admissions_applications
                   (school_id,website_id,reference,tracking_token_hash,applicant_name,email,
                    phone,grade_applying,academic_year,answers_json,consent_text,
                    consent_version,consent_at,retention_expires_at,assigned_to)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (website["school_id"], website["id"], reference, token_hash,
                 answers["full_name"], answers["email"], answers.get("phone", ""),
                 answers["grade_applying"], answers.get("academic_year", ""),
                 json.dumps(answers, sort_keys=True), config["consent_text"],
                 config.get("consent_version", 1), _now().isoformat(), expires,
                 _default_assignee(connection, website)),
            )
            application_id = int(cursor.lastrowid)
            _audit(connection, website, None, "application.submitted", application_id)
            connection.commit()
            return jsonify({
                "received": True, "reference": reference, "tracking_token": token,
                "state": "submitted",
                "tracking_instructions": "Keep the reference and token private to check your application status.",
            }), 201
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/admissions/applications/<reference>/documents")
    def upload_applicant_document(website_slug, reference):
        connection = connection_factory()
        saved_path = None
        try:
            website = _public_website(connection, website_slug)
            token = request.form.get("tracking_token", "")
            application = _tracking_application(connection, website, reference, token)
            if application["state"] in {"withdrawn", "rejected"}:
                abort(403)
            existing_count = connection.execute(
                """SELECT COUNT(*) AS n FROM school_admissions_documents
                   WHERE school_id=? AND website_id=? AND application_id=?""",
                (website["school_id"], website["id"], application["id"]),
            ).fetchone()["n"]
            if int(existing_count) >= 10:
                abort(400, description="An application may contain at most 10 documents.")
            file = request.files.get("file")
            if not file or not file.filename:
                abort(400, description="Choose a document to upload.")
            original = secure_filename(file.filename)[:180]
            extension = Path(original).suffix.lower()
            signature = DOCUMENT_TYPES.get(extension)
            if not signature:
                abort(400, description="Only PDF, JPEG and PNG documents are accepted.")
            content = file.stream.read(MAX_DOCUMENT_BYTES + 1)
            if not content or len(content) > MAX_DOCUMENT_BYTES:
                abort(413, description="Each document must be 5 MB or smaller.")
            mime_type, validator = signature
            if not validator(content):
                abort(400, description="The uploaded file signature does not match its extension.")
            stored = uuid.uuid4().hex + extension
            directory = private_root / str(website["school_id"]) / str(website["id"])
            directory.mkdir(parents=True, exist_ok=True)
            saved_path = directory / stored
            saved_path.write_bytes(content)
            cursor = connection.execute(
                """INSERT INTO school_admissions_documents
                   (school_id,website_id,application_id,stored_name,original_name,mime_type,byte_size)
                   VALUES(?,?,?,?,?,?,?)""",
                (website["school_id"], website["id"], application["id"], stored,
                 original, mime_type, len(content)),
            )
            _audit(connection, website, None, "application.document_uploaded",
                   int(application["id"]), {"document_id": int(cursor.lastrowid)})
            connection.commit()
            return jsonify({"uploaded": True, "document_id": int(cursor.lastrowid)}), 201
        except Exception:
            connection.rollback()
            if saved_path and saved_path.exists():
                saved_path.unlink()
            raise
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/admissions/track")
    def track_application(website_slug):
        data = _request_data()
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            application = _tracking_application(
                connection, website, str(data.get("reference", "")).strip(),
                str(data.get("tracking_token", "")).strip(),
            )
            document_count = connection.execute(
                """SELECT COUNT(*) AS n FROM school_admissions_documents
                   WHERE school_id=? AND application_id=?""",
                (website["school_id"], application["id"]),
            ).fetchone()["n"]
            return jsonify({
                "reference": application["reference"],
                "state": application["state"],
                "submitted_at": application["submitted_at"],
                "updated_at": application["updated_at"],
                "decision_reason": application["decision_reason"]
                    if application["state"] in {"accepted", "waitlisted", "rejected", "information_requested"} else "",
                "documents_received": int(document_count),
            })
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/admissions/withdraw")
    def withdraw_application(website_slug):
        data = _request_data()
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            application = _tracking_application(
                connection, website, str(data.get("reference", "")).strip(),
                str(data.get("tracking_token", "")).strip(),
            )
            if application["state"] in {"accepted", "rejected", "withdrawn"}:
                abort(409, description="This application can no longer be withdrawn online.")
            connection.execute(
                """UPDATE school_admissions_applications SET state='withdrawn',
                   updated_at=CURRENT_TIMESTAMP,
                   retention_expires_at=? WHERE id=? AND school_id=? AND website_id=?""",
                ((_now() + timedelta(days=30)).isoformat(), application["id"],
                 website["school_id"], website["id"]),
            )
            _audit(connection, website, None, "application.withdrawn", int(application["id"]))
            connection.commit()
            return jsonify({"withdrawn": True, "state": "withdrawn"})
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/inquiries")
    @bp.post("/school-sites/<website_slug>/contact-requests")
    def submit_inquiry(website_slug):
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            data = _request_data()
            config = _config(connection, website)
            kind = "inquiry" if request.path.endswith("/inquiries") else "contact_request"
            row_id = _save_engagement(connection, website, config, kind, data)
            connection.commit()
            return jsonify({"received": True, "message": "Thank you. The school has received your request."}), 202
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.post("/school-sites/<website_slug>/events/<event_slug>/register")
    def register_for_event(website_slug, event_slug):
        connection = connection_factory()
        try:
            website = _public_website(connection, website_slug)
            event = connection.execute(
                """SELECT id,title FROM school_website_cms_content
                   WHERE school_id=? AND website_id=? AND content_type='event'
                     AND slug=? AND state='published'""",
                (website["school_id"], website["id"], event_slug),
            ).fetchone()
            if event is None:
                abort(404)
            data = _request_data()
            config = _config(connection, website)
            if not data.get("consent"):
                abort(400, description="Consent is required before registering.")
            row_id = _save_engagement(
                connection, website, config, "event_registration", data, event_slug
            )
            connection.commit()
            return jsonify({"registered": True, "message": "Your event registration was received."}), 201
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/admissions/config")
    @login_required
    def get_admissions_config(website_id):
        school_id = require_school_context()
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            config = _config(connection, website)
            config.pop("id", None)
            config.pop("school_id", None)
            config.pop("website_id", None)
            config.pop("fields_json", None)
            return jsonify(config=config)
        finally:
            connection.close()

    @bp.put("/api/school-websites/<int:website_id>/admissions/config")
    @login_required
    def update_admissions_config(website_id):
        school_id = require_school_context()
        data = request.get_json(silent=True) or {}
        normalized = _validate_config(data)
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            current = connection.execute(
                """SELECT consent_version FROM school_admissions_config
                   WHERE school_id=? AND website_id=?""",
                (school_id, website_id),
            ).fetchone()
            version = int(current["consent_version"] if current else 0) + 1
            connection.execute(
                """INSERT INTO school_admissions_config
                   (school_id,website_id,enabled,opens_at,closes_at,periods_json,fields_json,
                    consent_text,consent_version,retention_days,updated_by)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(school_id,website_id) DO UPDATE SET
                   enabled=excluded.enabled,opens_at=excluded.opens_at,
                   closes_at=excluded.closes_at,periods_json=excluded.periods_json,
                   fields_json=excluded.fields_json,
                   consent_text=excluded.consent_text,consent_version=excluded.consent_version,
                   retention_days=excluded.retention_days,updated_by=excluded.updated_by,
                   updated_at=CURRENT_TIMESTAMP""",
                (school_id, website_id, normalized["enabled"], normalized["opens_at"],
                 normalized["closes_at"], normalized["periods_json"], normalized["fields_json"],
                 normalized["consent_text"], version, normalized["retention_days"], current_user.id),
            )
            _audit(connection, website, int(current_user.id), "admissions.config_updated",
                   details={"enabled": bool(normalized["enabled"]), "consent_version": version})
            connection.commit()
            return jsonify({"saved": True, "consent_version": version})
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/admissions/applications")
    @login_required
    def list_applications(website_id):
        school_id = require_school_context()
        state = request.args.get("state", "").strip()
        limit = min(max(int(request.args.get("limit", 50)), 1), 100)
        offset = max(int(request.args.get("offset", 0)), 0)
        if state and state not in APPLICATION_STATES:
            abort(400, description="Unknown application state.")
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            sql = """SELECT id,reference,applicant_name,email,phone,grade_applying,
                     academic_year,state,assigned_to,submitted_at,updated_at
                     FROM school_admissions_applications
                     WHERE school_id=? AND website_id=?"""
            params = [school_id, website_id]
            if state:
                sql += " AND state=?"
                params.append(state)
            sql += " ORDER BY submitted_at DESC,id DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            rows = connection.execute(sql, params).fetchall()
            return jsonify(applications=[dict(row) for row in rows])
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/admissions/applications/<int:application_id>")
    @login_required
    def get_application(website_id, application_id):
        school_id = require_school_context()
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            row = connection.execute(
                """SELECT * FROM school_admissions_applications
                   WHERE id=? AND school_id=? AND website_id=?""",
                (application_id, school_id, website_id),
            ).fetchone()
            if row is None:
                abort(404)
            result = dict(row)
            result["answers"] = _json(result.pop("answers_json"), {})
            result.pop("tracking_token_hash", None)
            documents = connection.execute(
                """SELECT id,original_name,mime_type,byte_size,uploaded_at
                   FROM school_admissions_documents
                   WHERE school_id=? AND website_id=? AND application_id=? ORDER BY id""",
                (school_id, website_id, application_id),
            ).fetchall()
            result["documents"] = [dict(document) for document in documents]
            return jsonify(application=result)
        finally:
            connection.close()

    @bp.patch("/api/school-websites/<int:website_id>/admissions/applications/<int:application_id>/decision")
    @login_required
    def update_application_decision(website_id, application_id):
        school_id = require_school_context()
        data = request.get_json(silent=True) or {}
        state = str(data.get("state", "")).strip()
        reason = str(data.get("reason", "")).strip()[:2000]
        assigned_to = data.get("assigned_to")
        if state not in APPLICATION_STATES - {"submitted", "withdrawn"}:
            abort(400, description="Choose a valid review or admissions decision.")
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            application = connection.execute(
                """SELECT id,state FROM school_admissions_applications
                   WHERE id=? AND school_id=? AND website_id=?""",
                (application_id, school_id, website_id),
            ).fetchone()
            if application is None:
                abort(404)
            if application["state"] in {"accepted", "waitlisted", "rejected", "withdrawn"}:
                abort(409, description="A final admissions decision cannot be changed through this endpoint.")
            if assigned_to is not None:
                if not isinstance(assigned_to, int):
                    abort(400, description="Assigned staff member ID must be an integer.")
                membership = connection.execute(
                    """SELECT 1 FROM school_memberships
                       WHERE school_id=? AND user_id=? AND status='active'
                         AND role IN ('admissions_officer','registrar','school_admin','principal')""",
                    (school_id, assigned_to),
                ).fetchone()
                if not membership:
                    abort(400, description="Assigned staff must have an active membership in this school.")
            decided = state in {"accepted", "waitlisted", "rejected"}
            connection.execute(
                """UPDATE school_admissions_applications SET state=?,decision_reason=?,
                   assigned_to=COALESCE(?,assigned_to),
                   decided_by=CASE WHEN ? THEN ? ELSE decided_by END,
                   decided_at=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE decided_at END,
                   updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND school_id=? AND website_id=?""",
                (state, reason, assigned_to, int(decided), current_user.id,
                 int(decided), application_id, school_id, website_id),
            )
            _audit(connection, website, int(current_user.id), "application.state_changed",
                   application_id, {"from": application["state"], "to": state})
            connection.commit()
            return jsonify({"updated": True, "state": state})
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/admissions/applications/<int:application_id>/documents/<int:document_id>")
    @login_required
    def download_application_document(website_id, application_id, document_id):
        school_id = require_school_context()
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            row = connection.execute(
                """SELECT * FROM school_admissions_documents
                   WHERE id=? AND school_id=? AND website_id=? AND application_id=?""",
                (document_id, school_id, website_id, application_id),
            ).fetchone()
            if row is None:
                abort(404)
            path = private_root / str(school_id) / str(website_id) / row["stored_name"]
            if not path.is_file():
                abort(404)
            return send_file(path, mimetype=row["mime_type"], as_attachment=True,
                             download_name=row["original_name"], conditional=True)
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/admissions/engagement")
    @login_required
    def list_engagement(website_id):
        school_id = require_school_context()
        kind = request.args.get("kind", "").strip()
        if kind and kind not in ENGAGEMENT_KINDS:
            abort(400)
        connection = connection_factory()
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            sql = """SELECT id,kind,event_slug,name,email,phone,message,state,created_at
                     FROM school_admissions_engagement
                     WHERE school_id=? AND website_id=?"""
            params = [school_id, website_id]
            if kind:
                sql += " AND kind=?"
                params.append(kind)
            sql += " ORDER BY created_at DESC,id DESC LIMIT 100"
            rows = connection.execute(sql, params).fetchall()
            return jsonify(requests=[dict(row) for row in rows])
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/admissions/retention/purge")
    @login_required
    def purge_expired_records(website_id):
        school_id = require_school_context()
        connection = connection_factory()
        removed_files = []
        try:
            website = _admin_website(connection, school_id, website_id)
            _admin_access(connection, website, require_school_context)
            expired = connection.execute(
                """SELECT id FROM school_admissions_applications
                   WHERE school_id=? AND website_id=? AND retention_expires_at<=?""",
                (school_id, website_id, _now().isoformat()),
            ).fetchall()
            application_ids = [int(row["id"]) for row in expired]
            if application_ids:
                placeholders = ",".join("?" for _ in application_ids)
                docs = connection.execute(
                    f"""SELECT stored_name FROM school_admissions_documents
                        WHERE school_id=? AND website_id=? AND application_id IN ({placeholders})""",
                    [school_id, website_id, *application_ids],
                ).fetchall()
                directory = private_root / str(school_id) / str(website_id)
                removed_files = [directory / row["stored_name"] for row in docs]
                connection.execute(
                    f"""DELETE FROM school_admissions_applications
                        WHERE school_id=? AND website_id=? AND id IN ({placeholders})""",
                    [school_id, website_id, *application_ids],
                )
            engagement_cursor = connection.execute(
                """DELETE FROM school_admissions_engagement
                   WHERE school_id=? AND website_id=? AND retention_expires_at<=?""",
                (school_id, website_id, _now().isoformat()),
            )
            _audit(connection, website, int(current_user.id), "admissions.retention_purge",
                   details={"applications": len(application_ids),
                            "engagement": engagement_cursor.rowcount})
            connection.commit()
            for path in removed_files:
                if path.is_file():
                    path.unlink()
            return jsonify({"applications_removed": len(application_ids),
                            "engagement_removed": engagement_cursor.rowcount})
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    return bp
