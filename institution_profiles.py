"""Institution profile extensions, version history and controlled sensitive changes.

The legacy schools table remains authoritative for tenant identity and core fields.
This module adds optional profile metadata without replacing existing records.
"""
import json
import re
from datetime import date

from flask import Blueprint, abort, jsonify, render_template, request
from flask_login import current_user, login_required


PROFILE_LIST_FIELDS = {
    "educational_levels": 20,
    "curriculum_references": 20,
    "instruction_languages": 20,
    "institution_services": 30,
}
PROFILE_TEXT_FIELDS = {
    "display_name": 160,
    "education_system": 120,
}
PUBLIC_FIELDS = {
    "display_name", "description", "institution_type", "classification",
    "country_code", "region", "city", "website_url", "contact_email",
    "contact_phone", "educational_levels", "instruction_languages",
    "education_system", "curriculum_references", "institution_services",
}
SENSITIVE_SCHOOL_FIELDS = {
    "name", "legal_name", "institution_type", "classification",
    "ownership_type", "owner_name", "registration_number", "country_code",
    "contact_email",
}
SCHOOL_PROFILE_FIELDS = {
    "name", "legal_name", "institution_type", "classification",
    "ownership_type", "owner_name", "registration_number", "country_code",
    "contact_email", "website_url", "description", "address_line1",
    "address_line2", "city", "county", "region", "postal_code",
    "timezone", "contact_phone",
}


def initialize_institution_profile_schema(connection_factory):
    """Create additive SQLite profile tables and baseline snapshots."""
    connection = connection_factory()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS school_institution_profiles (
            school_id INTEGER PRIMARY KEY REFERENCES schools(id),
            display_name TEXT,
            establishment_date TEXT,
            educational_levels_json TEXT NOT NULL DEFAULT '[]',
            education_system TEXT,
            curriculum_references_json TEXT NOT NULL DEFAULT '[]',
            instruction_languages_json TEXT NOT NULL DEFAULT '[]',
            institution_services_json TEXT NOT NULL DEFAULT '[]',
            logo_asset_key TEXT,
            public_visibility INTEGER NOT NULL DEFAULT 0 CHECK(public_visibility IN (0,1)),
            public_fields_json TEXT NOT NULL DEFAULT '[]',
            verification_status TEXT NOT NULL DEFAULT 'unverified'
                CHECK(verification_status IN ('unverified','pending','verified','rejected')),
            version INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS school_profile_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL REFERENCES schools(id),
            version INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            changed_by INTEGER,
            change_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(school_id, version)
        );
        CREATE INDEX IF NOT EXISTS idx_school_profile_versions_school
            ON school_profile_versions(school_id, version DESC);
        CREATE TABLE IF NOT EXISTS school_profile_change_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL REFERENCES schools(id),
            requested_by INTEGER NOT NULL,
            changes_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','approved','rejected','cancelled')),
            reviewed_by INTEGER,
            review_note TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_school_profile_change_requests
            ON school_profile_change_requests(school_id, status, created_at);
        CREATE TRIGGER IF NOT EXISTS trg_school_profile_after_insert
        AFTER INSERT ON schools
        BEGIN
            INSERT OR IGNORE INTO school_institution_profiles(school_id,display_name)
            VALUES (NEW.id,NEW.name);
        END;
        """)
        schools = connection.execute(
            "SELECT id,name FROM schools ORDER BY id"
        ).fetchall()
        for school in schools:
            connection.execute(
                """INSERT OR IGNORE INTO school_institution_profiles
                   (school_id,display_name) VALUES (?,?)""",
                (school["id"], school["name"]),
            )
        # Record one baseline snapshot for legacy schools, without changing their IDs or data.
        rows = connection.execute("""
            SELECT p.school_id,p.version,p.display_name,s.*
            FROM school_institution_profiles p
            JOIN schools s ON s.id=p.school_id
            WHERE NOT EXISTS (
                SELECT 1 FROM school_profile_versions v WHERE v.school_id=p.school_id
            )
        """).fetchall()
        for row in rows:
            profile = connection.execute(
                "SELECT * FROM school_institution_profiles WHERE school_id=?",
                (row["school_id"],),
            ).fetchone()
            school = connection.execute(
                "SELECT * FROM schools WHERE id=?", (row["school_id"],)
            ).fetchone()
            snapshot = {"institution": dict(school), "profile": dict(profile)}
            connection.execute(
                """INSERT OR IGNORE INTO school_profile_versions
                   (school_id,version,snapshot_json,change_reason)
                   VALUES (?,?,?,'baseline')""",
                (row["school_id"], profile["version"],
                 json.dumps(snapshot, sort_keys=True)),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _json_list(value, maximum, field):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(field + " must be a list with no more than " + str(maximum) + " entries.")
    cleaned = []
    seen = set()
    for item in value:
        if not isinstance(item, str):
            raise ValueError(field + " entries must be text.")
        item = item.strip()
        if not item or len(item) > 100:
            raise ValueError(field + " entries must contain 1 to 100 characters.")
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


def _snapshot(connection, school_id):
    school = connection.execute(
        "SELECT * FROM schools WHERE id=?", (school_id,)
    ).fetchone()
    profile = connection.execute(
        "SELECT * FROM school_institution_profiles WHERE school_id=?", (school_id,)
    ).fetchone()
    return {"institution": dict(school) if school else {},
            "profile": dict(profile) if profile else {}}


def _ensure_baseline_version(connection, school_id):
    profile = connection.execute(
        "SELECT version FROM school_institution_profiles WHERE school_id=?",
        (school_id,),
    ).fetchone()
    if profile and not connection.execute(
        "SELECT 1 FROM school_profile_versions WHERE school_id=? LIMIT 1",
        (school_id,),
    ).fetchone():
        connection.execute(
            """INSERT INTO school_profile_versions
               (school_id,version,snapshot_json,change_reason)
               VALUES (?,?,?,'baseline')""",
            (school_id, profile["version"],
             json.dumps(_snapshot(connection, school_id), sort_keys=True)),
        )


def _record_version(connection, school_id, actor_id, reason):
    _ensure_baseline_version(connection, school_id)
    profile = connection.execute(
        "SELECT version FROM school_institution_profiles WHERE school_id=?",
        (school_id,),
    ).fetchone()
    next_version = (profile["version"] if profile else 0) + 1
    connection.execute(
        """UPDATE school_institution_profiles SET version=?,updated_at=CURRENT_TIMESTAMP
           WHERE school_id=?""",
        (next_version, school_id),
    )
    connection.execute(
        """INSERT INTO school_profile_versions
           (school_id,version,snapshot_json,changed_by,change_reason)
           VALUES (?,?,?,?,?)""",
        (school_id, next_version,
         json.dumps(_snapshot(connection, school_id), sort_keys=True),
         actor_id, reason[:240]),
    )
    return next_version


def _audit(connection, actor_id, school_id, action, details):
    connection.execute(
        """INSERT INTO school_network_audit
           (actor_user_id,action,target_school_id,details)
           VALUES (?,?,?,?)""",
        (actor_id, action, school_id, json.dumps(details, sort_keys=True)[:5000]),
    )


def create_institution_profile_blueprint(connection_factory):
    bp = Blueprint("institution_profiles", __name__)

    def _access(school_id, permission):
        from school_network import _school_access
        return _school_access(school_id, connection_factory, permission)

    @bp.get("/school-network/institutions/<int:school_id>/profile")
    @login_required
    def institution_profile_page(school_id):
        _access(school_id, "school.manage_profile")
        return render_template("school_network/institution_profile.html", school_id=school_id)

    @bp.get("/api/v1/schools/<int:school_id>/institution-profile")
    @login_required
    def get_institution_profile(school_id):
        _access(school_id, "school.manage_profile")
        connection = connection_factory()
        try:
            school = connection.execute(
                "SELECT * FROM schools WHERE id=?", (school_id,)
            ).fetchone()
            profile = connection.execute(
                "SELECT * FROM school_institution_profiles WHERE school_id=?",
                (school_id,),
            ).fetchone()
            if school is None or profile is None:
                abort(404)
            data = dict(profile)
            for field, column in (
                ("educational_levels", "educational_levels_json"),
                ("curriculum_references", "curriculum_references_json"),
                ("instruction_languages", "instruction_languages_json"),
                ("institution_services", "institution_services_json"),
                ("public_fields", "public_fields_json"),
            ):
                data[field] = json.loads(data.pop(column) or "[]")
            return jsonify({"data": {"institution": dict(school), "profile": data}})
        finally:
            connection.close()

    @bp.patch("/api/v1/schools/<int:school_id>/institution-profile")
    @login_required
    def update_institution_profile(school_id):
        access = _access(school_id, "school.manage_profile")
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not payload:
            return jsonify({"error": {"code": "invalid_json",
                                      "message": "A non-empty JSON object is required."}}), 400
        allowed = set(PROFILE_LIST_FIELDS) | set(PROFILE_TEXT_FIELDS) | {
            "establishment_date", "public_visibility", "public_fields"
        } | SCHOOL_PROFILE_FIELDS
        unknown = sorted(set(payload) - allowed)
        if unknown:
            return jsonify({"error": {"code": "unknown_fields",
                                      "fields": unknown}}), 422
        changes = {}
        school_changes = {}
        try:
            for field, maximum in PROFILE_TEXT_FIELDS.items():
                if field in payload:
                    value = payload[field]
                    if not isinstance(value, str) or len(value.strip()) > maximum:
                        raise ValueError(field + " must be text no longer than " + str(maximum) + " characters.")
                    changes[field] = value.strip() or None
            for field, maximum in PROFILE_LIST_FIELDS.items():
                if field in payload:
                    changes[field + "_json"] = json.dumps(_json_list(payload[field], maximum, field))
            if "establishment_date" in payload:
                value = payload["establishment_date"]
                if value in (None, ""):
                    changes["establishment_date"] = None
                else:
                    if not isinstance(value, str):
                        raise ValueError("Establishment date must use YYYY-MM-DD.")
                    date.fromisoformat(value)
                    changes["establishment_date"] = value
            if "public_visibility" in payload:
                if not isinstance(payload["public_visibility"], bool):
                    raise ValueError("public_visibility must be a boolean.")
                changes["public_visibility"] = int(payload["public_visibility"])
            if "public_fields" in payload:
                selected = _json_list(payload["public_fields"], len(PUBLIC_FIELDS), "public_fields")
                if not set(selected).issubset(PUBLIC_FIELDS):
                    raise ValueError("One or more selected public fields are not permitted.")
                changes["public_fields_json"] = json.dumps(selected)
            for field in SCHOOL_PROFILE_FIELDS:
                if field in payload:
                    value = payload[field]
                    if not isinstance(value, str):
                        raise ValueError(field + " must be text.")
                    school_changes[field] = value.strip()
        except (ValueError, TypeError) as exc:
            return jsonify({"error": {"code": "validation_error", "message": str(exc)}}), 422
        if not changes and not school_changes:
            return jsonify({"error": {"code": "no_changes", "message": "No profile fields were supplied."}}), 400

        sensitive = {key: value for key, value in school_changes.items()
                     if key in SENSITIVE_SCHOOL_FIELDS}
        ordinary = {key: value for key, value in school_changes.items()
                    if key not in SENSITIVE_SCHOOL_FIELDS}
        if access != "platform" and sensitive:
            # Sensitive identity/ownership changes are staged for independent platform review.
            pass
        elif access == "platform":
            ordinary.update(sensitive)
            sensitive = {}

        connection = connection_factory()
        try:
            connection.execute("BEGIN IMMEDIATE")
            if changes or ordinary:
                _ensure_baseline_version(connection, school_id)
            if changes:
                assignments = ",".join(key + "=?" for key in changes)
                connection.execute(
                    "UPDATE school_institution_profiles SET " + assignments +
                    ",updated_at=CURRENT_TIMESTAMP WHERE school_id=?",
                    (*changes.values(), school_id),
                )
            if ordinary:
                from school_network import _validate_school
                school = connection.execute(
                    "SELECT * FROM schools WHERE id=?", (school_id,)
                ).fetchone()
                merged = dict(school)
                merged.update(ordinary)
                checked, errors = _validate_school(merged, require_registration=False)
                if errors:
                    connection.rollback()
                    return jsonify({"error": {"code": "validation_error", "messages": errors}}), 422
                assignments = ",".join(key + "=?" for key in ordinary)
                connection.execute(
                    "UPDATE schools SET " + assignments +
                    ",updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (*[checked[key] for key in ordinary], school_id),
                )
            request_id = None
            if sensitive:
                cursor = connection.execute(
                    """INSERT INTO school_profile_change_requests
                       (school_id,requested_by,changes_json)
                       VALUES (?,?,?)""",
                    (school_id, int(current_user.id),
                     json.dumps(sensitive, sort_keys=True)),
                )
                request_id = cursor.lastrowid
                _audit(connection, int(current_user.id), school_id,
                       "school.profile_sensitive_change_requested",
                       {"request_id": request_id, "fields": sorted(sensitive)})
            version = (
                _record_version(connection, school_id, int(current_user.id), "institution profile updated")
                if changes or ordinary else
                connection.execute(
                    "SELECT version FROM school_institution_profiles WHERE school_id=?",
                    (school_id,),
                ).fetchone()["version"]
            )
            _audit(connection, int(current_user.id), school_id,
                   "school.institution_profile_updated",
                   {"version": version, "fields": sorted(set(changes) | set(ordinary))})
            connection.commit()
            response = {"school_id": school_id, "version": version,
                        "updated_fields": sorted(set(changes) | set(ordinary))}
            if request_id:
                response["pending_change_request_id"] = request_id
            return jsonify({"data": response}), 202 if request_id else 200
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/api/v1/schools/<int:school_id>/profile-versions")
    @login_required
    def list_profile_versions(school_id):
        _access(school_id, "school.view_dashboard")
        connection = connection_factory()
        try:
            rows = connection.execute(
                """SELECT version,changed_by,change_reason,created_at
                   FROM school_profile_versions WHERE school_id=?
                   ORDER BY version DESC LIMIT 50""",
                (school_id,),
            ).fetchall()
            return jsonify({"data": [dict(row) for row in rows]})
        finally:
            connection.close()

    @bp.get("/api/v1/schools/<int:school_id>/profile-versions/<int:version>")
    @login_required
    def get_profile_version(school_id, version):
        _access(school_id, "school.view_dashboard")
        connection = connection_factory()
        try:
            row = connection.execute(
                """SELECT version,snapshot_json,changed_by,change_reason,created_at
                   FROM school_profile_versions WHERE school_id=? AND version=?""",
                (school_id, version),
            ).fetchone()
            if row is None:
                abort(404)
            result = dict(row)
            result["snapshot"] = json.loads(result.pop("snapshot_json"))
            return jsonify({"data": result})
        finally:
            connection.close()

    @bp.get("/api/v1/schools/<int:school_id>/profile-change-requests")
    @login_required
    def list_profile_change_requests(school_id):
        _access(school_id, "school.view_dashboard")
        connection = connection_factory()
        try:
            rows = connection.execute(
                """SELECT id,school_id,requested_by,changes_json,status,reviewed_by,
                          review_note,created_at,reviewed_at
                   FROM school_profile_change_requests WHERE school_id=?
                   ORDER BY id DESC LIMIT 100""",
                (school_id,),
            ).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["changes"] = json.loads(item.pop("changes_json"))
                result.append(item)
            return jsonify({"data": result})
        finally:
            connection.close()

    @bp.post("/api/v1/platform/schools/<int:school_id>/profile-change-requests/<int:request_id>/review")
    @login_required
    def review_profile_change_request(school_id, request_id):
        from school_network import _is_platform_owner
        from authorization import require_permission
        if not _is_platform_owner():
            abort(403)
        require_permission("platform.manage_schools", connection_factory)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or payload.get("action") not in {"approve", "reject"}:
            return jsonify({"error": {"code": "invalid_action",
                                      "message": "Choose approve or reject."}}), 422
        note = str(payload.get("note") or "").strip()[:500]
        connection = connection_factory()
        try:
            connection.execute("BEGIN IMMEDIATE")
            change = connection.execute(
                """SELECT * FROM school_profile_change_requests
                   WHERE id=? AND school_id=? AND status='pending'""",
                (request_id, school_id),
            ).fetchone()
            if change is None:
                abort(404)
            changes = json.loads(change["changes_json"])
            if payload["action"] == "approve":
                school = connection.execute(
                    "SELECT * FROM schools WHERE id=?", (school_id,)
                ).fetchone()
                if school is None:
                    abort(404)
                from school_network import _validate_school
                _ensure_baseline_version(connection, school_id)
                merged = dict(school)
                merged.update(changes)
                checked, errors = _validate_school(merged, require_registration=False)
                if errors:
                    connection.rollback()
                    return jsonify({"error": {"code": "validation_error", "messages": errors}}), 422
                assignments = ",".join(key + "=?" for key in changes)
                connection.execute(
                    "UPDATE schools SET " + assignments +
                    ",updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (*[checked[key] for key in changes], school_id),
                )
                _record_version(connection, school_id, int(current_user.id),
                                "sensitive institution profile change approved")
                _audit(connection, int(current_user.id), school_id,
                       "school.profile_sensitive_change_approved",
                       {"request_id": request_id, "fields": sorted(changes)})
                status = "approved"
            else:
                _audit(connection, int(current_user.id), school_id,
                       "school.profile_sensitive_change_rejected",
                       {"request_id": request_id})
                status = "rejected"
            connection.execute(
                """UPDATE school_profile_change_requests SET status=?,reviewed_by=?,
                   review_note=?,reviewed_at=CURRENT_TIMESTAMP WHERE id=?""",
                (status, int(current_user.id), note, request_id),
            )
            connection.commit()
            return jsonify({"data": {"request_id": request_id, "status": status}})
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/api/v1/public/institutions/<slug>")
    def get_public_institution(slug):
        connection = connection_factory()
        try:
            row = connection.execute(
                """SELECT s.*,p.* FROM schools s
                   JOIN school_institution_profiles p ON p.school_id=s.id
                   WHERE s.slug=? AND s.status='active' AND s.lifecycle_status='active'
                     AND p.public_visibility=1""",
                (slug,),
            ).fetchone()
            if row is None:
                abort(404)
            selected = json.loads(row["public_fields_json"] or "[]")
            allowed = PUBLIC_FIELDS
            data = {}
            for field in selected:
                if field in allowed:
                    if field == "display_name":
                        data[field] = row["display_name"] or row["name"]
                    elif field in PROFILE_LIST_FIELDS:
                        column = field + "_json"
                        data[field] = json.loads(row[column] or "[]")
                    else:
                        data[field] = row[field]
            return jsonify({"data": data})
        finally:
            connection.close()

    return bp
