"""Centralized, tenant-aware public school website management.

Public website content is deliberately isolated from ERP tables. Public rendering
reads only published website/page records and a small allow-list of institutional
profile fields. All schema changes are additive and idempotent.
"""
import json
import re
import secrets
from pathlib import Path

from school_website_cms import initialize_school_website_cms_schema
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, abort, current_app, jsonify, render_template_string, request
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from markupsafe import Markup


SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
HOST_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))+$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
WEBSITE_STATES = {"draft", "published", "suspended", "archived"}
PAGE_STATES = {"draft", "published", "archived"}
DEFAULT_THEME = {
    "primary_color": "#174A7E",
    "secondary_color": "#E8A838",
    "logo_url": "",
    "tagline": "",
    "footer_text": "",
    "accent_color": "#E8A838",
    "background_color": "#F5F7FA",
    "text_color": "#243247",
    "font_family": "system",
    "heading_font_family": "system",
}


def initialize_school_website_schema(connection_factory):
    """Create isolated website tables without modifying existing school/ERP rows."""
    connection = connection_factory()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS school_websites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL REFERENCES schools(id),
            name TEXT NOT NULL,
            slug TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK(status IN ('draft','published','suspended','archived')),
            owner_user_id INTEGER REFERENCES users(id),
            theme_json TEXT NOT NULL DEFAULT '{}',
            created_by INTEGER REFERENCES users(id),
            updated_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            published_at TEXT,
            UNIQUE(slug),
            UNIQUE(school_id, id)
        );
        CREATE INDEX IF NOT EXISTS idx_school_websites_public
            ON school_websites(slug,status,school_id);
        CREATE TABLE IF NOT EXISTS school_website_pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER NOT NULL,
            school_id INTEGER NOT NULL,
            slug TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK(status IN ('draft','published','archived')),
            is_home INTEGER NOT NULL DEFAULT 0 CHECK(is_home IN (0,1)),
            show_in_navigation INTEGER NOT NULL DEFAULT 1 CHECK(show_in_navigation IN (0,1)),
            navigation_order INTEGER NOT NULL DEFAULT 0,
            created_by INTEGER REFERENCES users(id),
            updated_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(website_id,slug),
            UNIQUE(website_id,id)
        );
        CREATE INDEX IF NOT EXISTS idx_website_pages_public
            ON school_website_pages(website_id,status,navigation_order);
        CREATE TABLE IF NOT EXISTS school_website_domains (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER NOT NULL,
            school_id INTEGER NOT NULL,
            hostname TEXT NOT NULL UNIQUE,
            verification_token TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','verified','disabled')),
            verified_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS school_website_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL REFERENCES schools(id),
            website_id INTEGER REFERENCES school_websites(id),
            actor_user_id INTEGER REFERENCES users(id),
            action TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_website_audit_tenant
            ON school_website_audit(school_id,website_id,created_at);
        CREATE TABLE IF NOT EXISTS school_website_page_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            page_id INTEGER NOT NULL,
            version_number INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            created_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id) REFERENCES school_websites(school_id,id),
            FOREIGN KEY(website_id,page_id) REFERENCES school_website_pages(website_id,id),
            UNIQUE(page_id,version_number)
        );
        CREATE INDEX IF NOT EXISTS idx_website_revisions_page
            ON school_website_page_revisions(school_id,website_id,page_id,version_number DESC);
        """)
        page_columns = {row["name"] for row in connection.execute("PRAGMA table_info(school_website_pages)").fetchall()}
        additive_columns = {
            "layout_json": "TEXT NOT NULL DEFAULT '{}'",
            "published_slug": "TEXT",
            "published_title": "TEXT",
            "published_content": "TEXT",
            "published_layout_json": "TEXT",
        }
        for column, declaration in additive_columns.items():
            if column not in page_columns:
                connection.execute("ALTER TABLE school_website_pages ADD COLUMN " + column + " " + declaration)
        # Preserve the exact live version of pages that were already published before this builder existed.
        connection.execute(
            """UPDATE school_website_pages
               SET published_slug=slug,published_title=title,published_content=content,
                   published_layout_json=layout_json
               WHERE status='published' AND published_slug IS NULL"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_website_pages_published_slug ON school_website_pages(website_id,school_id,published_slug,status)"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_website_pages_published_slug ON school_website_pages(website_id,published_slug) WHERE published_slug IS NOT NULL"
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    initialize_school_website_cms_schema(connection_factory)


def _json_object(value, default=None):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else (default or {})
        except (TypeError, ValueError):
            pass
    return default or {}


def _audit(connection, school_id, website_id, action, details=None):
    connection.execute(
        """INSERT INTO school_website_audit
           (school_id,website_id,actor_user_id,action,details_json)
           VALUES(?,?,?,?,?)""",
        (school_id, website_id, current_user.id if current_user.is_authenticated else None,
         action, json.dumps(details or {}, sort_keys=True)),
    )


def _tenant_id(require_school_context):
    if not current_user.is_authenticated:
        abort(401)
    school_id = require_school_context()
    if not school_id:
        abort(403)
    return int(school_id)


def _permission(name, connection_factory, school_id):
    from authorization import require_permission
    require_permission(name, connection_factory, school_id=school_id)


def _website_row(connection, school_id, website_id):
    row = connection.execute(
        "SELECT * FROM school_websites WHERE id=? AND school_id=?",
        (website_id, school_id),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def _authorize_website(connection_factory, website, school_id, permission="school.manage_websites"):
    if int(website["school_id"]) != int(school_id):
        abort(404)
    if int(website["owner_user_id"] or -1) == int(current_user.id):
        return
    _permission(permission, connection_factory, school_id)


def _clean_theme(theme, existing=None):
    result = dict(DEFAULT_THEME)
    prior = _json_object(existing)
    for key in ("primary_color", "secondary_color", "accent_color", "background_color", "text_color"):
        value = str(prior.get(key, "")).strip()
        if COLOR_RE.fullmatch(value):
            result[key] = value
    for key in ("tagline", "footer_text"):
        if key in prior:
            result[key] = str(prior[key]).strip()[:240]
    for key in ("font_family", "heading_font_family"):
        if prior.get(key) in FONT_CHOICES:
            result[key] = prior[key]
    prior_logo = str(prior.get("logo_url", "")).strip()
    if prior_logo:
        parsed_logo = urlparse(prior_logo)
        if parsed_logo.scheme == "https" and parsed_logo.netloc:
            result["logo_url"] = prior_logo
    if not isinstance(theme, dict):
        return result
    for key in ("primary_color", "secondary_color"):
        if key in theme:
            value = str(theme[key]).strip()
            if not COLOR_RE.fullmatch(value):
                abort(400, description="Theme colors must be six-digit hexadecimal colors.")
            result[key] = value
    if "logo_url" in theme:
        value = str(theme["logo_url"]).strip()
        if value:
            parsed = urlparse(value)
            if parsed.scheme != "https" or not parsed.netloc:
                abort(400, description="Logo URLs must use HTTPS.")
        result["logo_url"] = value
    for key in ("tagline", "footer_text"):
        if key in theme:
            result[key] = str(theme[key]).strip()[:240]
    for key in ("accent_color", "background_color", "text_color"):
        if key in theme:
            value = str(theme[key]).strip()
            if not COLOR_RE.fullmatch(value):
                abort(400, description="Theme colors must be six-digit hexadecimal colors.")
            result[key] = value
    for key in ("font_family", "heading_font_family"):
        if key in theme:
            value = str(theme[key]).strip()
            if value not in FONT_CHOICES:
                abort(400, description="Choose a supported typography preset.")
            result[key] = value
    return result



SECTION_TYPES = {
    "hero", "text", "feature_grid", "image", "cta", "staff_directory",
    "news_list", "events_list", "admissions_steps", "academics_grid", "contact_card",
}
FONT_CHOICES = {
    "system": "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "rounded": "'Trebuchet MS', Arial, sans-serif",
    "humanist": "'Segoe UI', Tahoma, sans-serif",
}


def _safe_public_url(value, allow_root=True):
    value = str(value or "").strip()[:1000]
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme == "https" and parsed.netloc:
        return value
    if allow_root and value.startswith("/") and not value.startswith("//"):
        return value
    abort(400, description="Links and images must use HTTPS or a safe site-relative path.")


def _clean_layout(value):
    """Validate a bounded declarative page tree; never accept executable markup."""
    layout = _json_object(value)
    sections = layout.get("sections", [])
    if not isinstance(sections, list) or len(sections) > 30:
        abort(400, description="A page can contain up to 30 visual sections.")
    cleaned = []
    text_fields = ("eyebrow", "heading", "body", "button_label", "caption", "alt")
    for raw in sections:
        if not isinstance(raw, dict) or raw.get("type") not in SECTION_TYPES:
            abort(400, description="Choose a supported website section.")
        section = {"type": raw["type"]}
        for field in text_fields:
            if field in raw:
                section[field] = str(raw[field] or "").strip()[:5000]
        if "image_url" in raw:
            section["image_url"] = _safe_public_url(raw["image_url"], allow_root=False)
        if raw.get("type") == "image" and not str(raw.get("alt", "")).strip():
            abort(400, description="Add descriptive alternative text to each content image.")
        if "button_url" in raw:
            section["button_url"] = _safe_public_url(raw["button_url"])
        if raw.get("alignment") in {"left", "center"}:
            section["alignment"] = raw["alignment"]
        if raw.get("variant") in {"plain", "soft", "accent", "dark"}:
            section["variant"] = raw["variant"]
        items = raw.get("items", [])
        if not isinstance(items, list) or len(items) > 12:
            abort(400, description="Each section can contain up to 12 items.")
        safe_items = []
        for item in items:
            if not isinstance(item, dict):
                abort(400, description="Section items must be structured content.")
            entry = {}
            for key in ("title", "subtitle", "body", "date", "role", "name"):
                if key in item:
                    entry[key] = str(item[key] or "").strip()[:1000]
            for key in ("url", "image_url"):
                if key in item:
                    entry[key] = _safe_public_url(item[key], allow_root=(key == "url"))
            safe_items.append(entry)
        if items:
            section["items"] = safe_items
        cleaned.append(section)
    return {"sections": cleaned}


def _page_snapshot(row):
    return {
        "title": row["title"], "slug": row["slug"], "content": row["content"],
        "status": row["status"], "is_home": int(row["is_home"]),
        "show_in_navigation": int(row["show_in_navigation"]),
        "navigation_order": int(row["navigation_order"]),
        "layout": _clean_layout(row["layout_json"] if "layout_json" in row.keys() else {}),
    }


def _record_page_revision(connection, school_id, website_id, page_id, snapshot, label=""):
    current = connection.execute(
        "SELECT COALESCE(MAX(version_number),0) AS version FROM school_website_page_revisions WHERE page_id=? AND school_id=?",
        (page_id, school_id),
    ).fetchone()["version"]
    version = int(current) + 1
    connection.execute(
        """INSERT INTO school_website_page_revisions
           (school_id,website_id,page_id,version_number,snapshot_json,label,created_by)
           VALUES(?,?,?,?,?,?,?)""",
        (school_id, website_id, page_id, version,
         json.dumps(snapshot, sort_keys=True), str(label or "")[:160], current_user.id),
    )
    return version


def _starter_layout(page_type, title):
    heading = str(title or "Welcome")[:160]
    templates = {
        "home": [{"type": "hero", "eyebrow": "Welcome", "heading": heading,
                  "body": "Discover our school, our people and the opportunities we provide.",
                  "button_label": "Explore admissions", "button_url": "/"}],
        "about": [{"type": "text", "heading": "About our school", "body": "Share your school's story, mission and values."},
                  {"type": "feature_grid", "heading": "Our values", "items": [
                      {"title": "Excellence", "body": "A commitment to learning and growth."},
                      {"title": "Community", "body": "Working together with families."}]}],
        "admissions": [{"type": "hero", "heading": "Admissions", "body": "Learn how to join our school."},
                       {"type": "admissions_steps", "heading": "How to apply", "items": [
                           {"title": "Enquire", "body": "Contact our admissions team."},
                           {"title": "Apply", "body": "Submit the required application information."},
                           {"title": "Visit", "body": "Arrange a school visit."}]}],
        "academics": [{"type": "text", "heading": "Academics", "body": "Describe your curriculum and learning approach."},
                      {"type": "academics_grid", "heading": "Learning areas", "items": [
                          {"title": "Early years", "body": "Foundational learning."},
                          {"title": "Primary", "body": "Core skills and discovery."},
                          {"title": "Secondary", "body": "Deeper subject learning."}]}],
        "staff": [{"type": "staff_directory", "heading": "Meet our staff", "body": "Add staff members approved for public display.", "items": []}],
        "news": [{"type": "news_list", "heading": "School news", "items": []}],
        "events": [{"type": "events_list", "heading": "Upcoming events", "items": []}],
        "contact": [{"type": "contact_card", "heading": "Contact our school", "body": "We would be happy to hear from you."}],
    }
    return {"sections": templates.get(page_type, [{"type": "text", "heading": heading, "body": ""}])}


def _render_builder_sections(layout, school):
    sections = _clean_layout(layout).get("sections", [])
    return Markup(render_template_string(
        """{% for s in sections %}
<section class="builder-section section-{{ s.type }} variant-{{ s.variant or 'plain' }}" aria-labelledby="section-heading-{{ loop.index }}">
{% if s.eyebrow %}<p class="eyebrow">{{ s.eyebrow }}</p>{% endif %}
{% if s.heading %}<h2 id="section-heading-{{ loop.index }}">{{ s.heading }}</h2>{% endif %}
{% if s.body %}<p class="section-body">{{ s.body }}</p>{% endif %}
{% if s.type == 'image' and s.image_url %}<figure><img src="{{ s.image_url }}" alt="{{ s.alt or s.caption or '' }}" loading="lazy">{% if s.caption %}<figcaption>{{ s.caption }}</figcaption>{% endif %}</figure>{% endif %}
{% if s.type == 'hero' and s.image_url %}<img class="hero-image" src="{{ s.image_url }}" alt="{{ s.alt or '' }}" loading="lazy">{% endif %}
{% if s.type in ['feature_grid','staff_directory','news_list','events_list','admissions_steps','academics_grid'] %}
<div class="content-grid">{% for item in s['items'] or [] %}<article class="content-card">
{% if item.image_url %}<img src="{{ item.image_url }}" alt="" loading="lazy">{% endif %}
{% if item.date %}<p class="date">{{ item.date }}</p>{% endif %}
{% if item.title or item.name %}<h3>{{ item.title or item.name }}</h3>{% endif %}
{% if item.subtitle or item.role %}<p class="muted">{{ item.subtitle or item.role }}</p>{% endif %}
{% if item.body %}<p>{{ item.body }}</p>{% endif %}
{% if item.url %}<a href="{{ item.url }}">Read more</a>{% endif %}
</article>{% endfor %}</div>{% endif %}
{% if s.type == 'contact_card' %}<address>{% if school.contact_email %}<p>Email: <a href="mailto:{{ school.contact_email }}">{{ school.contact_email }}</a></p>{% endif %}{% if school.contact_phone %}<p>Phone: {{ school.contact_phone }}</p>{% endif %}{% if school.city or school.country_code %}<p>{{ school.city or '' }} {{ school.country_code or '' }}</p>{% endif %}</address>{% endif %}
{% if s.button_label and s.button_url %}<p><a class="action-button" href="{{ s.button_url }}">{{ s.button_label }}</a></p>{% endif %}
</section>{% endfor %}""",
        sections=sections, school=school,
    ))


def _page_payload(row):
    return {
        "id": row["id"], "slug": row["slug"], "title": row["title"],
        "content": row["content"], "status": row["status"],
        "is_home": bool(row["is_home"]),
        "show_in_navigation": bool(row["show_in_navigation"]),
        "navigation_order": row["navigation_order"],
        "layout": _clean_layout(row["layout_json"] if "layout_json" in row.keys() else {}),
    }


def _public_response(connection, website, page_slug, preview=False, draft_override=None):
    if not website or (website["status"] != "published" and not preview):
        abort(404)
    school = connection.execute(
        """SELECT name,description,city,county,region,country_code,
                  contact_email,contact_phone
           FROM schools
           WHERE id=? AND status='active' AND lifecycle_status='active'""",
        (website["school_id"],),
    ).fetchone()
    if not school:
        abort(404)
    if preview:
        page = connection.execute(
            """SELECT slug,title,content,layout_json,status FROM school_website_pages
               WHERE website_id=? AND school_id=? AND slug=? AND status IN ('published','draft')""",
            (website["id"], website["school_id"], page_slug),
        ).fetchone()
    else:
        page = connection.execute(
            """SELECT COALESCE(published_slug,slug) AS slug,
                      COALESCE(published_title,title) AS title,
                      COALESCE(published_content,content) AS content,
                      COALESCE(published_layout_json,layout_json) AS layout_json,
                      status
               FROM school_website_pages
               WHERE website_id=? AND school_id=?
                 AND COALESCE(published_slug,slug)=? AND status='published'""",
            (website["id"], website["school_id"], page_slug),
        ).fetchone()
    if not page or (page["status"] != "published" and not preview):
        abort(404)
    if preview and draft_override:
        page = dict(page)
        page.update(draft_override)
    nav = connection.execute(
        """SELECT COALESCE(published_slug,slug) AS slug,
                  COALESCE(published_title,title) AS title
           FROM school_website_pages
           WHERE website_id=? AND school_id=? AND status='published'
             AND show_in_navigation=1
           ORDER BY navigation_order,COALESCE(published_title,title) COLLATE NOCASE""",
        (website["id"], website["school_id"]),
    ).fetchall()
    theme = _clean_theme({}, website["theme_json"])
    layout = _clean_layout(page["layout_json"])
    sections_html = _render_builder_sections(layout, school)
    if not layout["sections"]:
        sections_html = Markup(render_template_string(
            "<section class='builder-section'><h2>{{ title }}</h2><p>{{ content }}</p></section>",
            title=page["title"], content=page["content"],
        ))
    font = FONT_CHOICES[theme.get("font_family", "system")]
    heading_font = FONT_CHOICES[theme.get("heading_font_family", "system")]
    return render_template_string(
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ page.title }} | {{ school.name }}</title>
<meta name="description" content="{{ school.description or theme.tagline }}">
<style>
:root{--primary:{{ theme.primary_color }};--secondary:{{ theme.secondary_color }};--accent:{{ theme.accent_color }};--background:{{ theme.background_color }};--ink:{{ theme.text_color }};--body-font:{{ font }};--heading-font:{{ heading_font }}}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;font:16px/1.65 var(--body-font);color:var(--ink);background:var(--background)}
a{color:var(--primary);text-underline-offset:3px}a:focus-visible,button:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
header{background:var(--primary);color:white;padding:1.4rem max(5vw,1rem)}
header img{max-height:64px;max-width:180px;object-fit:contain}header h1,h2,h3{font-family:var(--heading-font);line-height:1.2}
header h1{margin:.4rem 0}
nav{display:flex;flex-wrap:wrap;gap:1rem;padding:1rem max(5vw,1rem);background:white}
nav a{color:var(--primary);font-weight:600;text-decoration:none}
main{max-width:1120px;margin:2rem auto;padding:clamp(1rem,4vw,2rem);background:white;border-radius:12px;overflow-wrap:anywhere}
.builder-section{padding:clamp(1rem,3vw,2.5rem);margin:0 0 1.25rem;border-radius:12px}
.builder-section:last-child{margin-bottom:0}.variant-soft{background:#f1f5f9}.variant-accent{background:color-mix(in srgb,var(--accent) 16%,white)}.variant-dark{background:#172b45;color:white}
.section-hero{text-align:center;background:var(--primary);color:white}.section-hero a{color:white}
.eyebrow,.date{font-size:.9rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase}
.section-body{max-width:72ch}.section-hero .section-body{margin-inline:auto}
.content-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:1rem;margin-top:1.2rem}
.content-card{padding:1rem;border:1px solid #dbe2ea;border-radius:10px;background:white;color:#243247}
.content-card img,figure img,.hero-image{width:100%;height:auto;max-height:420px;object-fit:cover;border-radius:8px}
figure{margin:1rem 0}figcaption,.muted{color:#64748b}
.action-button{display:inline-block;padding:.75rem 1.1rem;background:var(--secondary);color:#172b45;text-decoration:none;border-radius:8px;font-weight:700}
footer{text-align:center;padding:2rem;color:#667085;border-top:3px solid var(--secondary)}
@media(max-width:600px){nav{gap:.65rem}nav a{padding:.25rem 0}main{margin:0;border-radius:0}.builder-section{padding:1rem}.content-grid{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
</style></head><body>
<header>{% if theme.logo_url %}<img src="{{ theme.logo_url }}" alt="{{ school.name }} logo">{% endif %}
<h1>{{ school.name }}</h1>{% if theme.tagline %}<p>{{ theme.tagline }}</p>{% endif %}</header>
<nav aria-label="Main navigation">{% for item in nav %}<a href="{{ url_for('school_websites.public_site_page', website_slug=website.slug, page_slug=item.slug) }}">{{ item.title }}</a>{% endfor %}</nav>
<main>{{ sections_html }}</main>
<footer>{{ theme.footer_text or school.name }}{% if school.city or school.country_code %} · {{ school.city or '' }} {{ school.country_code or '' }}{% endif %}
{% if school.contact_email %} · <a href="mailto:{{ school.contact_email }}">{{ school.contact_email }}</a>{% endif %}
{% if preview %}<p><strong>Preview only — not publicly published</strong></p>{% endif %}</footer>
</body></html>""",
        website=website, school=school, page=page, nav=nav, theme=theme,
        sections_html=sections_html, font=font, heading_font=heading_font, preview=preview,
    )


def create_school_website_blueprint(connection_factory, require_school_context, is_platform_owner):
    bp = Blueprint("school_websites", __name__)

    @bp.get("/school-websites/manage")
    @login_required
    def website_management_workspace():
        school_id = _tenant_id(require_school_context)
        _permission("school.manage_websites", connection_factory, school_id)
        return render_template_string(
            """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>School Website Management</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;background:#f4f6f9;color:#243247;margin:0}
main{max-width:1000px;margin:2rem auto;padding:1rem}
section{background:white;border:1px solid #dce2ea;border-radius:12px;padding:1.2rem;margin:1rem 0}
input,textarea,button,select{font:inherit;padding:.65rem;margin:.25rem;border:1px solid #cbd5e1;border-radius:7px}
button{background:#174a7e;color:white;border:0;cursor:pointer}
small,.muted{color:#64748b}.site{border-top:1px solid #e2e8f0;padding:.8rem 0}
</style></head><body><main><h1>School Website Management</h1>
<p><a href="/school-websites/builder">Open visual website builder</a></p>
<p class="muted">Manage your school's independent public websites and pages. Only published content appears publicly.</p>
<section><h2>Create a website</h2><form id="createSite">
<input name="name" placeholder="Website name" required maxlength="120">
<input name="slug" placeholder="Public URL slug (e.g. admissions)" pattern="[a-z0-9]+(-[a-z0-9]+)*">
<button>Create website</button></form></section>
<section><h2>Your websites</h2><div id="sites">Loading…</div></section>
<section><h2>Add a page</h2><form id="createPage">
<select id="siteChoice" required><option value="">Choose a website</option></select>
<input name="title" placeholder="Page title" required maxlength="160">
<input name="slug" placeholder="Page URL slug">
<textarea name="content" placeholder="Public page text" rows="5" maxlength="30000" style="display:block;width:min(95%,700px)"></textarea>
<label><input type="checkbox" name="navigation" checked> Show in navigation</label>
<button>Add draft page</button></form><p class="muted">Pages start as drafts. Publish the home page before publishing the website.</p></section>
<p id="message" role="status" aria-live="polite"></p></main>
<script>
const csrfToken={{ csrf|tojson }};
const headers={"Content-Type":"application/json","X-CSRFToken":csrfToken};
const msg=document.getElementById("message");
async function api(url,options={}){const r=await fetch(url,{...options,headers:{...headers,...(options.headers||{})}});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.description||d.error||"Request failed ("+r.status+")");return d}
async function loadSites(){try{const d=await api("/school-websites");const box=document.getElementById("sites"),sel=document.getElementById("siteChoice");box.innerHTML="";sel.innerHTML='<option value="">Choose a website</option>';for(const w of d.websites){const o=document.createElement("option");o.value=w.id;o.textContent=w.name+" ("+w.status+")";sel.append(o);const div=document.createElement("div");div.className="site";const title=document.createElement("strong");title.textContent=w.name+" — "+w.status;const detail=document.createElement("p");detail.textContent="/school-sites/"+w.slug+" · "+w.page_count+" page(s)";const pub=document.createElement("button");pub.textContent=w.status==="published"?"Unpublish website":"Publish website";pub.onclick=async()=>{try{await api("/api/school-websites/"+w.id+"/"+(w.status==="published"?"unpublish":"publish"),{method:"POST",body:"{}"});await loadSites();msg.textContent="Website status updated."}catch(e){msg.textContent=e.message}};div.append(title,detail,pub);const pageList=document.createElement("div");pageList.className="muted";const websiteDetail=await api("/api/school-websites/"+w.id);for(const pg of websiteDetail.pages){const line=document.createElement("div");line.textContent=pg.title+" ("+pg.status+") ";const pageButton=document.createElement("button");pageButton.textContent=pg.status==="published"?"Unpublish page":"Publish page";pageButton.onclick=async()=>{try{await api("/api/school-websites/"+w.id+"/pages/"+pg.id,{method:"PATCH",body:JSON.stringify(pg.status==="published"?{status:"draft",unpublish:true}:{status:"published"})});await loadSites();msg.textContent="Page status updated."}catch(e){msg.textContent=e.message}};line.append(pageButton);pageList.append(line)}div.append(pageList);box.append(div)}if(!d.websites.length)box.textContent="No websites created yet."}catch(e){msg.textContent=e.message}}
document.getElementById("createSite").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api("/api/school-websites",{method:"POST",body:JSON.stringify({name:f.get("name"),slug:f.get("slug")})});e.target.reset();await loadSites();msg.textContent="Website created as a draft."}catch(x){msg.textContent=x.message}};
document.getElementById("createPage").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target),id=document.getElementById("siteChoice").value;if(!id){msg.textContent="Choose a website first.";return}try{await api("/api/school-websites/"+id+"/pages",{method:"POST",body:JSON.stringify({title:f.get("title"),slug:f.get("slug"),content:f.get("content"),show_in_navigation:f.has("navigation")})});e.target.reset();await loadSites();msg.textContent="Draft page created."}catch(x){msg.textContent=x.message}};
loadSites();
</script></body></html>""",
            csrf=generate_csrf(),
        )

    @bp.get("/school-websites/builder")
    @login_required
    def visual_builder_workspace():
        school_id = _tenant_id(require_school_context)
        _permission("school.manage_websites", connection_factory, school_id)
        return render_template_string(
            """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Visual School Website Builder</title>
<style>
:root{font:16px/1.45 system-ui,sans-serif;color:#172b45;background:#f2f5f9}
*{box-sizing:border-box}body{margin:0}header{background:#173f68;color:white;padding:1rem 1.5rem}
main{max-width:1500px;margin:auto;padding:1rem}.toolbar,.panel{background:white;border:1px solid #dce3ec;border-radius:12px;padding:1rem;margin-bottom:1rem}
.workspace{display:grid;grid-template-columns:minmax(300px,430px) minmax(0,1fr);gap:1rem}
label{display:block;font-weight:650;margin:.7rem 0 .25rem}input,select,textarea,button{font:inherit;padding:.65rem;border:1px solid #bdc9d8;border-radius:7px;max-width:100%}
input,select,textarea{width:100%}button{cursor:pointer;background:#174a7e;color:white;border:0;margin:.2rem}button.secondary{background:#e8edf4;color:#172b45}button.danger{background:#9b2c2c}
.actions{display:flex;gap:.4rem;flex-wrap:wrap}.section-card{padding:.75rem;border:1px solid #dce3ec;border-radius:8px;margin:.5rem 0}
.section-card button{font-size:.9rem}.preview-tools{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center}
.preview-shell{background:#dce3ec;padding:1rem;border-radius:10px;overflow:auto;min-height:600px}
#previewFrame{display:block;width:100%;height:720px;border:0;background:white;margin:auto;box-shadow:0 2px 10px #0002;transition:width .15s}
small,.muted{color:#64748b}.status{min-height:1.5rem;color:#174a7e}
@media(max-width:900px){.workspace{grid-template-columns:1fr}#previewFrame{height:640px}}
</style></head><body><header><h1>School Website Builder</h1><p>Build pages using safe, reusable sections. No coding required.</p></header>
<main><section class="toolbar"><div class="workspace" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr))">
<div><label for="websiteSelect">Website</label><select id="websiteSelect"></select></div>
<div><label for="pageSelect">Page</label><select id="pageSelect"></select></div>
<div><label for="pageTitle">Page title</label><input id="pageTitle" maxlength="160"></div>
<div><label for="pageSlug">Page URL</label><input id="pageSlug" maxlength="80"><label><input type="checkbox" id="showInNavigation" checked style="width:auto"> Show in navigation</label><label for="navigationOrder">Navigation order</label><input type="number" id="navigationOrder" min="0" max="10000" value="0"></div>
</div>
<div class="actions"><button id="saveDraft">Save draft</button><button id="publishPage">Publish page</button><button class="secondary" id="rollback">Restore previous version</button></div>
<div class="status" id="status" role="status" aria-live="polite"></div></section>
<div class="workspace">
<section class="panel"><h2>Page content</h2>
<div><label for="pageTemplate">Add a page</label><div class="actions"><select id="pageTemplate">
<option value="about">About</option><option value="admissions">Admissions</option><option value="academics">Academics</option><option value="staff">Staff directory</option><option value="news">News</option><option value="events">Events</option><option value="contact">Contact</option><option value="text">Blank page</option></select><button id="addPage">Create page</button></div></div>
<hr><h3>Design theme</h3>
<label for="primaryColor">Primary color</label><input type="color" id="primaryColor" value="#174a7e">
<label for="secondaryColor">Secondary color</label><input type="color" id="secondaryColor" value="#e8a838">
<label for="accentColor">Accent color</label><input type="color" id="accentColor" value="#e8a838">
<label for="fontFamily">Body typography</label><select id="fontFamily"><option value="system">Modern system</option><option value="serif">Classic serif</option><option value="rounded">Friendly rounded</option><option value="humanist">Humanist</option></select><label for="headingFontFamily">Heading typography</label><select id="headingFontFamily"><option value="system">Modern system</option><option value="serif">Classic serif</option><option value="rounded">Friendly rounded</option><option value="humanist">Humanist</option></select><label for="logoUrl">School logo URL (HTTPS)</label><input id="logoUrl" type="url" placeholder="https://example.org/logo.png"><label for="tagline">Website tagline</label><input id="tagline" maxlength="240">
<button id="saveTheme" class="secondary">Save theme</button>
<hr><h3>Reusable sections</h3>
<label for="sectionType">Choose a section</label><select id="sectionType">
<option value="hero">Hero banner</option><option value="text">Text / introduction</option><option value="feature_grid">Feature cards</option><option value="image">Image</option><option value="cta">Call to action</option><option value="staff_directory">Staff directory</option><option value="news_list">News list</option><option value="events_list">Events list</option><option value="admissions_steps">Admissions steps</option><option value="academics_grid">Academic programmes</option><option value="contact_card">Contact information</option></select>
<button id="addSection">Add section</button><div id="sections"></div>
<div id="sectionEditor" class="section-card" hidden><h3>Edit selected section</h3><div id="fields"></div><label for="itemLines">Cards / list items (one per line: Title | Description)</label><textarea id="itemLines" rows="5" placeholder="Early learning | Explore our early years programme"></textarea>
<div class="actions"><button id="applySection">Apply changes</button><button id="cancelSection" class="secondary">Cancel</button></div></div>
</section>
<section class="panel"><h2>Live preview</h2><div class="preview-tools">
<button class="secondary" data-width="1280">Desktop</button><button class="secondary" data-width="768">Tablet</button><button class="secondary" data-width="375">Mobile</button>
<span class="muted" id="previewLabel">Desktop preview</span></div>
<div class="preview-shell"><iframe id="previewFrame" title="Responsive preview of the school website page" sandbox="allow-same-origin"></iframe></div>
<p class="muted">Preview is private to authorized school administrators. Publishing makes only approved pages public.</p>
<h3>Version history</h3><select id="revisionSelect"></select><button id="restoreVersion" class="secondary">Restore selected version</button></section>
</div></main>
<script>
const csrf={{ csrf|tojson }};
const headers={"Content-Type":"application/json","X-CSRFToken":csrf};
const $=id=>document.getElementById(id);
let website=null,page=null,layout={sections:[]},selected=-1,revisions=[];
const specs={
hero:["eyebrow","heading","body","button_label","button_url","image_url"],
text:["heading","body"],feature_grid:["heading","body"],image:["image_url","alt","caption"],
cta:["heading","body","button_label","button_url"],staff_directory:["heading","body"],
news_list:["heading","body"],events_list:["heading","body"],admissions_steps:["heading","body"],
academics_grid:["heading","body"],contact_card:["heading","body"]
};
async function api(url,options={}){const r=await fetch(url,{...options,headers:{...headers,...(options.headers||{})}});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.description||d.error||"Request failed ("+r.status+")");return d}
function say(s){$("status").textContent=s}
async function loadWebsites(){const d=await api("/school-websites");$("websiteSelect").innerHTML="";for(const w of d.websites){const o=document.createElement("option");o.value=w.id;o.textContent=w.name+" ("+w.status+")";$("websiteSelect").append(o)}if(d.websites.length){website=Number(d.websites[0].id);await loadWebsite()}else say("Create a website in the Website Management area first.")}
async function loadWebsite(){const d=await api("/api/school-websites/"+website);$("pageSelect").innerHTML="";for(const p of d.pages){const o=document.createElement("option");o.value=p.id;o.textContent=p.title+" ("+p.status+")";$("pageSelect").append(o)}$("primaryColor").value=(d.theme.primary_color||"#174a7e").toLowerCase();$("secondaryColor").value=(d.theme.secondary_color||"#e8a838").toLowerCase();$("accentColor").value=(d.theme.accent_color||d.theme.secondary_color||"#e8a838").toLowerCase();$("fontFamily").value=d.theme.font_family||"system";$("headingFontFamily").value=d.theme.heading_font_family||"system";$("logoUrl").value=d.theme.logo_url||"";$("tagline").value=d.theme.tagline||"";if(d.pages.length){await loadPage(Number(d.pages[0].id))}else say("Create your first page.")}
async function loadPage(id){const d=await api("/api/school-websites/"+website+"/pages/"+id+"/builder");page=d.page;$("pageSelect").value=page.id;$("pageTitle").value=page.title;$("pageSlug").value=page.slug;$("showInNavigation").checked=page.show_in_navigation;$("navigationOrder").value=page.navigation_order||0;layout=page.layout||{sections:[]};revisions=d.revisions||[];renderSections();renderRevisions();refreshPreview()}
function renderSections(){const root=$("sections");root.innerHTML="";layout.sections.forEach((s,i)=>{const box=document.createElement("div");box.className="section-card";const title=document.createElement("strong");title.textContent=(i+1)+". "+s.type.replaceAll("_"," ");const detail=document.createElement("p");detail.textContent=s.heading||s.caption||"No heading yet";const edit=document.createElement("button");edit.textContent="Edit";edit.className="secondary";edit.onclick=()=>editSection(i);const up=document.createElement("button");up.textContent="↑";up.className="secondary";up.onclick=()=>moveSection(i,-1);const down=document.createElement("button");down.textContent="↓";down.className="secondary";down.onclick=()=>moveSection(i,1);const remove=document.createElement("button");remove.textContent="Remove";remove.className="danger";remove.onclick=()=>{layout.sections.splice(i,1);renderSections();refreshPreview()};box.append(title,detail,edit,up,down,remove);root.append(box)})}
function moveSection(i,delta){const j=i+delta;if(j<0||j>=layout.sections.length)return;[layout.sections[i],layout.sections[j]]=[layout.sections[j],layout.sections[i]];renderSections();refreshPreview()}
function addSection(){const type=$("sectionType").value;const s={type,heading:type.replaceAll("_"," ").replace(/\b\w/g,x=>x.toUpperCase()),body:""};if(["feature_grid","staff_directory","news_list","events_list","admissions_steps","academics_grid"].includes(type))s.items=[];layout.sections.push(s);renderSections();editSection(layout.sections.length-1)}
function editSection(i){selected=i;const s=layout.sections[i];$("fields").innerHTML="";for(const field of specs[s.type]||[]){const label=document.createElement("label");label.textContent=field.replaceAll("_"," ");const input=field==="body"||field==="caption"?document.createElement("textarea"):document.createElement("input");input.id="field_"+field;input.value=s[field]||"";if(field==="body"||field==="caption")input.rows=3;label.append(input);$("fields").append(label)}$("itemLines").value=(s.items||[]).map(x=>(x.title||x.name||"")+" | "+(x.body||x.role||"")).join("\n");$("sectionEditor").hidden=false}
function applySection(){const s=layout.sections[selected];for(const field of specs[s.type]||[])s[field]=$("field_"+field)?.value||"";if($("itemLines").value.trim()){s.items=$("itemLines").value.split("\n").filter(Boolean).slice(0,12).map(line=>{const p=line.split("|");return {title:(p[0]||"").trim(),body:(p.slice(1).join("|")||"").trim()}})}else if("items" in s)s.items=[];$("sectionEditor").hidden=true;renderSections();refreshPreview()}
function renderRevisions(){$("revisionSelect").innerHTML="";for(const r of revisions){const o=document.createElement("option");o.value=r.id;o.textContent="Version "+r.version_number+" — "+r.label+" — "+r.created_at;$("revisionSelect").append(o)}}
async function refreshPreview(){if(!website||!page)return;try{const r=await fetch("/api/school-websites/"+website+"/pages/"+page.id+"/preview",{method:"POST",headers,body:JSON.stringify({title:$("pageTitle").value,content:"",layout})});if(!r.ok)throw new Error("Preview could not be refreshed.");$("previewFrame").srcdoc=await r.text()}catch(e){say(e.message)}}
async function savePage(status="draft"){if(!website||!page)return;const d=await api("/api/school-websites/"+website+"/pages/"+page.id,{method:"PATCH",body:JSON.stringify({title:$("pageTitle").value,slug:$("pageSlug").value,layout,status,show_in_navigation:$("showInNavigation").checked,navigation_order:Number($("navigationOrder").value||0)})});say(status==="published"?"Page published.":"Draft saved. Version "+d.version);await loadPage(page.id)}
async function saveTheme(){const d=await api("/api/school-websites/"+website,{method:"PATCH",body:JSON.stringify({theme:{primary_color:$("primaryColor").value,secondary_color:$("secondaryColor").value,accent_color:$("accentColor").value,font_family:$("fontFamily").value,heading_font_family:$("headingFontFamily").value,logo_url:$("logoUrl").value,tagline:$("tagline").value}})});say("Theme saved.");refreshPreview()}
async function restore(id){if(!id)return;if(!confirm("Restore this version as a new draft? The current version will remain in history."))return;const d=await api("/api/school-websites/"+website+"/pages/"+page.id+"/revisions/"+id+"/restore",{method:"POST",body:"{}"});say("Version restored as draft. New version "+d.version);await loadPage(page.id)}
$("websiteSelect").onchange=async()=>{website=Number($("websiteSelect").value);await loadWebsite()};
$("pageSelect").onchange=()=>loadPage(Number($("pageSelect").value));
$("addSection").onclick=addSection;$("applySection").onclick=applySection;$("cancelSection").onclick=()=>$("sectionEditor").hidden=true;
$("saveDraft").onclick=()=>savePage("draft");$("publishPage").onclick=()=>savePage("published");$("saveTheme").onclick=saveTheme;
$("addPage").onclick=async()=>{const type=$("pageTemplate").value,title=type[0].toUpperCase()+type.slice(1).replaceAll("_"," ");const slug=type+"-"+Math.floor(Date.now()/1000);const d=await api("/api/school-websites/"+website+"/pages",{method:"POST",body:JSON.stringify({title,slug,page_type:type})});await loadWebsite();await loadPage(d.id);say("New "+title+" page created as a draft.")};
$("restoreVersion").onclick=()=>restore($("revisionSelect").value);$("rollback").onclick=()=>restore($("revisionSelect").value);
document.querySelectorAll("[data-width]").forEach(b=>b.onclick=()=>{$("previewFrame").style.width=b.dataset.width+"px";$("previewLabel").textContent=b.textContent+" preview"});
loadWebsites().catch(e=>say(e.message));
</script></body></html>""",
            csrf=generate_csrf(),
        )

    @bp.get("/api/school-websites/<int:website_id>/pages/<int:page_id>/builder")
    @login_required
    def get_page_builder(website_id, page_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            page = connection.execute(
                "SELECT * FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?",
                (page_id, website_id, school_id),
            ).fetchone()
            if not page:
                abort(404)
            revisions = connection.execute(
                """SELECT id,version_number,label,created_at FROM school_website_page_revisions
                   WHERE page_id=? AND website_id=? AND school_id=? ORDER BY version_number DESC LIMIT 30""",
                (page_id, website_id, school_id),
            ).fetchall()
            return jsonify({"page": _page_payload(page), "revisions": [dict(row) for row in revisions]})
        finally:
            connection.close()

    @bp.route("/api/school-websites/<int:website_id>/pages/<int:page_id>/preview", methods=["GET", "POST"])
    @login_required
    def preview_page(website_id, page_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            page = connection.execute(
                "SELECT slug FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?",
                (page_id, website_id, school_id),
            ).fetchone()
            if not page:
                abort(404)
            override = None
            if request.method == "POST":
                data = request.get_json(silent=True) or {}
                override = {
                    "title": str(data.get("title", ""))[:160],
                    "content": str(data.get("content", ""))[:30000],
                    "layout_json": json.dumps(_clean_layout(data.get("layout", {}))),
                    "status": "draft",
                }
            return _public_response(connection, website, page["slug"], preview=True,
                                    draft_override=override)
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/pages/<int:page_id>/revisions/<int:revision_id>/restore")
    @login_required
    def restore_page_revision(website_id, page_id, revision_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            revision = connection.execute(
                """SELECT snapshot_json FROM school_website_page_revisions
                   WHERE id=? AND page_id=? AND website_id=? AND school_id=?""",
                (revision_id, page_id, website_id, school_id),
            ).fetchone()
            if not revision:
                abort(404)
            snapshot = _json_object(revision["snapshot_json"])
            layout = _clean_layout(snapshot.get("layout", {}))
            title = str(snapshot.get("title", "Restored page"))[:160]
            slug = str(snapshot.get("slug", "restored-page"))[:80]
            if not SLUG_RE.fullmatch(slug):
                abort(400, description="The saved page URL is invalid.")
            existing_page = connection.execute(
                "SELECT status FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?",
                (page_id, website_id, school_id),
            ).fetchone()
            connection.execute(
                """UPDATE school_website_pages SET title=?,slug=?,content=?,layout_json=?,
                   status=?,show_in_navigation=?,navigation_order=?,updated_by=?,
                   updated_at=CURRENT_TIMESTAMP WHERE id=? AND website_id=? AND school_id=?""",
                (title, slug, str(snapshot.get("content", ""))[:30000], json.dumps(layout),
                 existing_page["status"],
                 int(bool(snapshot.get("show_in_navigation", True))),
                 int(snapshot.get("navigation_order", 0)), current_user.id,
                 page_id, website_id, school_id),
            )
            updated = connection.execute(
                "SELECT * FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?",
                (page_id, website_id, school_id),
            ).fetchone()
            version = _record_page_revision(connection, school_id, website_id, page_id,
                                            _page_snapshot(updated), "Restored as draft")
            _audit(connection, school_id, website_id, "page.revision_restored",
                   {"page_id": page_id, "revision_id": revision_id, "new_version": version})
            connection.commit()
            return jsonify({"id": page_id, "status": "draft", "version": version})
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/school-websites")
    @login_required
    def website_manager():
        school_id = _tenant_id(require_school_context)
        _permission("school.manage_websites", connection_factory, school_id)
        connection = connection_factory()
        try:
            rows = connection.execute(
                """SELECT w.id,w.name,w.slug,w.status,w.owner_user_id,w.updated_at,
                          COUNT(p.id) AS page_count
                   FROM school_websites w LEFT JOIN school_website_pages p
                     ON p.website_id=w.id AND p.school_id=w.school_id
                   WHERE w.school_id=? GROUP BY w.id ORDER BY w.created_at DESC""",
                (school_id,),
            ).fetchall()
            return jsonify({"websites": [dict(row) for row in rows]})
        finally:
            connection.close()

    @bp.post("/api/school-websites")
    @login_required
    def create_website():
        school_id = _tenant_id(require_school_context)
        _permission("school.manage_websites", connection_factory, school_id)
        data = request.get_json(silent=True) or request.form
        name = str(data.get("name", "")).strip()[:120]
        slug = str(data.get("slug", "")).strip().lower()
        if not name:
            abort(400, description="Website name is required.")
        if not slug:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if not SLUG_RE.fullmatch(slug) or slug in {"admin", "api", "login", "logout", "static", "school-websites"}:
            abort(400, description="Choose a valid, non-reserved website slug.")
        theme = _clean_theme(data.get("theme", {}))
        connection = connection_factory()
        try:
            cursor = connection.execute(
                """INSERT INTO school_websites
                   (school_id,name,slug,owner_user_id,theme_json,created_by,updated_by)
                   VALUES(?,?,?,?,?,?,?)""",
                (school_id, name, slug, current_user.id, json.dumps(theme),
                 current_user.id, current_user.id),
            )
            website_id = cursor.lastrowid
            page_cursor = connection.execute(
                """INSERT INTO school_website_pages
                   (website_id,school_id,slug,title,layout_json,status,is_home,show_in_navigation,
                    created_by,updated_by)
                   VALUES(?,?, 'home', ?, ?, 'draft',1,1,?,?)""",
                (website_id, school_id, name, json.dumps(_starter_layout("home", name)),
                 current_user.id, current_user.id),
            )
            home_snapshot = {"title": name, "slug": "home", "content": "", "status": "draft",
                             "is_home": 1, "show_in_navigation": 1, "navigation_order": 0,
                             "layout": _starter_layout("home", name)}
            _record_page_revision(connection, school_id, website_id, page_cursor.lastrowid,
                                  home_snapshot, "Home page created")
            _audit(connection, school_id, website_id, "website.created", {"slug": slug})
            connection.commit()
            return jsonify({"id": website_id, "name": name, "slug": slug, "status": "draft"}), 201
        except Exception as exc:
            connection.rollback()
            if "UNIQUE" in str(exc).upper():
                abort(409, description="That website slug is already in use by this school.")
            raise
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>")
    @login_required
    def get_website(website_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            pages = connection.execute(
                """SELECT * FROM school_website_pages
                   WHERE website_id=? AND school_id=? ORDER BY navigation_order,id""",
                (website_id, school_id),
            ).fetchall()
            domains = connection.execute(
                """SELECT id,hostname,status,verified_at FROM school_website_domains
                   WHERE website_id=? AND school_id=? ORDER BY id""",
                (website_id, school_id),
            ).fetchall()
            result = dict(website)
            result["theme"] = _json_object(result.pop("theme_json"))
            result["pages"] = [_page_payload(row) for row in pages]
            result["domains"] = [dict(row) for row in domains]
            return jsonify(result)
        finally:
            connection.close()

    @bp.patch("/api/school-websites/<int:website_id>")
    @login_required
    def update_website(website_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            data = request.get_json(silent=True) or {}
            name = str(data.get("name", website["name"])).strip()[:120]
            if not name:
                abort(400, description="Website name is required.")
            theme = _clean_theme(data.get("theme", {}), website["theme_json"])
            owner_id = website["owner_user_id"]
            if "owner_user_id" in data:
                owner = connection.execute(
                    """SELECT u.id FROM users u WHERE u.id=? AND u.status='active'
                       AND (u.school_id=? OR EXISTS (
                           SELECT 1 FROM school_memberships m WHERE m.user_id=u.id
                             AND m.school_id=? AND m.status='active'))""",
                    (data["owner_user_id"], school_id, school_id),
                ).fetchone()
                if not owner:
                    abort(400, description="Website owner must be an active member of this school.")
                owner_id = owner["id"]
            connection.execute(
                """UPDATE school_websites SET name=?,theme_json=?,owner_user_id=?,
                   updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND school_id=?""",
                (name, json.dumps(theme), owner_id, current_user.id, website_id, school_id),
            )
            _audit(connection, school_id, website_id, "website.updated", {"owner_user_id": owner_id})
            connection.commit()
            return jsonify({"id": website_id, "name": name, "owner_user_id": owner_id, "theme": theme})
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/pages")
    @login_required
    def create_page(website_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            data = request.get_json(silent=True) or {}
            title = str(data.get("title", "")).strip()[:160]
            slug = str(data.get("slug", "")).strip().lower()
            if not title:
                abort(400, description="Page title is required.")
            if not slug:
                slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            if not SLUG_RE.fullmatch(slug) or slug in {"api", "static", "school-websites"}:
                abort(400, description="Choose a valid page slug.")
            content = str(data.get("content", ""))[:30000]
            page_type = str(data.get("page_type", "text"))
            if page_type not in {"home","about","admissions","academics","staff","news","events","contact","text"}:
                abort(400, description="Choose a supported page template.")
            layout = _clean_layout(data.get("layout", _starter_layout(page_type, title)))
            show = bool(data.get("show_in_navigation", True))
            order = max(0, min(int(data.get("navigation_order", 0)), 10000))
            cursor = connection.execute(
                """INSERT INTO school_website_pages
                   (website_id,school_id,slug,title,content,layout_json,status,is_home,
                    show_in_navigation,navigation_order,created_by,updated_by)
                   VALUES(?,?,?,?,?,?,'draft',0,?,?,?,?)""",
                (website_id, school_id, slug, title, content, json.dumps(layout),
                 int(show), order, current_user.id, current_user.id),
            )
            page_id = cursor.lastrowid
            snapshot = {"title": title, "slug": slug, "content": content, "status": "draft",
                        "is_home": 0, "show_in_navigation": int(show), "navigation_order": order,
                        "layout": layout}
            _record_page_revision(connection, school_id, website_id, page_id, snapshot, "Page created")
            _audit(connection, school_id, website_id, "page.created", {"slug": slug, "page_type": page_type})
            connection.commit()
            return jsonify({"id": page_id, "slug": slug, "status": "draft"}), 201
        except Exception as exc:
            connection.rollback()
            if "UNIQUE" in str(exc).upper():
                abort(409, description="A page with that slug already exists.")
            raise
        finally:
            connection.close()

    @bp.patch("/api/school-websites/<int:website_id>/pages/<int:page_id>")
    @login_required
    def update_page(website_id, page_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            page = connection.execute(
                """SELECT * FROM school_website_pages
                   WHERE id=? AND website_id=? AND school_id=?""",
                (page_id, website_id, school_id),
            ).fetchone()
            if not page:
                abort(404)
            data = request.get_json(silent=True) or {}
            status = str(data.get("status", page["status"]))
            if status not in PAGE_STATES:
                abort(400, description="Invalid page publication status.")
            unpublish = bool(data.get("unpublish", False))
            if unpublish and bool(page["is_home"]) and website["status"] == "published":
                abort(409, description="Unpublish the website before unpublishing its home page.")
            if status == "published" or unpublish:
                _permission("school.publish_websites", connection_factory, school_id)
            title = str(data.get("title", page["title"])).strip()[:160]
            slug = str(data.get("slug", page["slug"])).strip().lower()
            if not title or not SLUG_RE.fullmatch(slug):
                abort(400, description="Page title and slug are required.")
            content = str(data.get("content", page["content"]))[:30000]
            layout = _clean_layout(data.get("layout", page["layout_json"] if "layout_json" in page.keys() else {}))
            show = int(bool(data.get("show_in_navigation", page["show_in_navigation"])))
            order = max(0, min(int(data.get("navigation_order", page["navigation_order"])), 10000))
            live_status = "draft" if unpublish else (
                "published" if status == "published" else page["status"]
            )
            if status == "published":
                connection.execute(
                    """UPDATE school_website_pages SET title=?,slug=?,content=?,layout_json=?,status=?,
                       published_slug=?,published_title=?,published_content=?,published_layout_json=?,
                       show_in_navigation=?,navigation_order=?,updated_by=?,updated_at=CURRENT_TIMESTAMP
                       WHERE id=? AND website_id=? AND school_id=?""",
                    (title, slug, content, json.dumps(layout), live_status, slug, title, content,
                     json.dumps(layout), show, order, current_user.id, page_id, website_id, school_id),
                )
            elif unpublish:
                connection.execute(
                    """UPDATE school_website_pages SET title=?,slug=?,content=?,layout_json=?,status='draft',
                       published_slug=NULL,published_title=NULL,published_content=NULL,published_layout_json=NULL,
                       show_in_navigation=?,navigation_order=?,updated_by=?,updated_at=CURRENT_TIMESTAMP
                       WHERE id=? AND website_id=? AND school_id=?""",
                    (title, slug, content, json.dumps(layout), show, order, current_user.id,
                     page_id, website_id, school_id),
                )
            else:
                connection.execute(
                    """UPDATE school_website_pages SET title=?,slug=?,content=?,layout_json=?,status=?,
                       show_in_navigation=?,navigation_order=?,updated_by=?,updated_at=CURRENT_TIMESTAMP
                       WHERE id=? AND website_id=? AND school_id=?""",
                    (title, slug, content, json.dumps(layout), live_status, show, order,
                     current_user.id, page_id, website_id, school_id),
                )
            updated = connection.execute(
                "SELECT * FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?",
                (page_id, website_id, school_id),
            ).fetchone()
            snapshot = _page_snapshot(updated)
            version = _record_page_revision(
                connection, school_id, website_id, page_id, snapshot,
                "Published" if status == "published" else "Draft saved",
            )
            _audit(connection, school_id, website_id, "page.updated",
                   {"page_id": page_id, "status": status, "version": version})
            connection.commit()
            return jsonify({"id": page_id, "slug": slug, "status": status, "version": version})
        except Exception as exc:
            connection.rollback()
            if "UNIQUE" in str(exc).upper():
                abort(409, description="A page with that slug already exists.")
            raise
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/publish")
    @login_required
    def publish_website(website_id):
        school_id = _tenant_id(require_school_context)
        _permission("school.publish_websites", connection_factory, school_id)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            home = connection.execute(
                """SELECT id FROM school_website_pages
                   WHERE website_id=? AND school_id=? AND is_home=1
                     AND status='published'""",
                (website_id, school_id),
            ).fetchone()
            if not home:
                abort(409, description="Publish the home page before publishing this website.")
            connection.execute(
                """UPDATE school_websites SET status='published',published_at=CURRENT_TIMESTAMP,
                   updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND school_id=?""",
                (current_user.id, website_id, school_id),
            )
            _audit(connection, school_id, website_id, "website.published")
            connection.commit()
            return jsonify({"id": website_id, "status": "published"})
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/unpublish")
    @login_required
    def unpublish_website(website_id):
        school_id = _tenant_id(require_school_context)
        _permission("school.publish_websites", connection_factory, school_id)
        connection = connection_factory()
        try:
            _website_row(connection, school_id, website_id)
            connection.execute(
                """UPDATE school_websites SET status='draft',updated_by=?,
                   updated_at=CURRENT_TIMESTAMP WHERE id=? AND school_id=?""",
                (current_user.id, website_id, school_id),
            )
            _audit(connection, school_id, website_id, "website.unpublished")
            connection.commit()
            return jsonify({"id": website_id, "status": "draft"})
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/domains")
    @login_required
    def add_domain(website_id):
        school_id = _tenant_id(require_school_context)
        connection = connection_factory()
        try:
            website = _website_row(connection, school_id, website_id)
            _authorize_website(connection_factory, website, school_id)
            data = request.get_json(silent=True) or {}
            hostname = str(data.get("hostname", "")).strip().lower().rstrip(".")
            if not HOST_RE.fullmatch(hostname):
                abort(400, description="Enter a valid fully qualified domain name.")
            token = "school-site-verification=" + secrets.token_urlsafe(24)
            try:
                cursor = connection.execute(
                    """INSERT INTO school_website_domains
                       (website_id,school_id,hostname,verification_token)
                       VALUES(?,?,?,?)""",
                    (website_id, school_id, hostname, token),
                )
            except Exception as exc:
                if "UNIQUE" in str(exc).upper():
                    abort(409, description="That domain is already registered.")
                raise
            _audit(connection, school_id, website_id, "domain.added", {"hostname": hostname})
            connection.commit()
            return jsonify({"id": cursor.lastrowid, "hostname": hostname,
                            "status": "pending", "dns_txt_value": token}), 201
        finally:
            connection.close()

    @bp.post("/api/school-websites/domains/<int:domain_id>/verify")
    @login_required
    def verify_domain(domain_id):
        if not is_platform_owner():
            abort(403)
        connection = connection_factory()
        try:
            domain = connection.execute(
                "SELECT * FROM school_website_domains WHERE id=?", (domain_id,)
            ).fetchone()
            if not domain:
                abort(404)
            connection.execute(
                """UPDATE school_website_domains SET status='verified',
                   verified_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending'""",
                (domain_id,),
            )
            _audit(connection, domain["school_id"], domain["website_id"],
                   "domain.verified", {"hostname": domain["hostname"]})
            connection.commit()
            return jsonify({"id": domain_id, "status": "verified"})
        finally:
            connection.close()

    @bp.get("/school-sites/<website_slug>/")
    @bp.get("/school-sites/<website_slug>")
    @bp.get("/school-sites/<website_slug>/<page_slug>")
    def public_site_page(website_slug, page_slug="home"):
        connection = connection_factory()
        try:
            website = connection.execute(
                """SELECT * FROM school_websites
                   WHERE slug=? AND status='published'""",
                (website_slug,),
            ).fetchone()
            return _public_response(connection, website, page_slug)
        finally:
            connection.close()

    @bp.before_app_request
    def resolve_verified_custom_domain():
        """Resolve verified custom hosts before ordinary app routes, fail closed."""
        host = (request.host or "").split(":", 1)[0].lower().rstrip(".")
        if not host or host in {"localhost", "127.0.0.1", "testserver"}:
            return None
        connection = connection_factory()
        try:
            domain = connection.execute(
                """SELECT d.website_id,d.school_id,w.slug
                   FROM school_website_domains d
                   JOIN school_websites w ON w.id=d.website_id AND w.school_id=d.school_id
                   JOIN schools s ON s.id=d.school_id
                   WHERE d.hostname=? AND d.status='verified'
                     AND w.status='published' AND s.status='active'
                     AND s.lifecycle_status='active'""",
                (host,),
            ).fetchone()
            if not domain:
                return None
            path = request.path.strip("/")
            page_slug = path or "home"
            website = connection.execute(
                """SELECT * FROM school_websites
                   WHERE id=? AND school_id=? AND status='published'""",
                (domain["website_id"], domain["school_id"]),
            ).fetchone()
            return _public_response(connection, website, page_slug)
        finally:
            connection.close()

    from school_website_cms import create_school_website_cms_blueprint
    bp.register_blueprint(create_school_website_cms_blueprint(
        connection_factory, require_school_context,
        Path(__file__).resolve().parent / "instance",
    ))
    return bp
