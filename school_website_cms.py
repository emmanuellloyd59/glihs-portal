"""Tenant-isolated CMS for school-owned public websites.

Public content is deliberately independent from confidential ERP records.
Media is private by default and exposed publicly only through an explicit flag.
"""
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, request, send_file
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

CONTENT_TYPES = {"page", "article", "announcement", "event", "gallery", "document"}
CONTENT_STATES = {"draft", "review", "scheduled", "published", "archived"}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_MEDIA_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {
    ".jpg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ".png": ("image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    ".webp": ("image/webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
    ".pdf": ("application/pdf", lambda b: b.startswith(b"%PDF-")),
}


def initialize_school_website_cms_schema(connection_factory):
    connection = connection_factory()
    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS school_website_cms_content (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL REFERENCES schools(id),
            website_id INTEGER NOT NULL,
            content_type TEXT NOT NULL CHECK(content_type IN
                ('page','article','announcement','event','gallery','document')),
            title TEXT NOT NULL,
            slug TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN
                ('draft','review','scheduled','published','archived')),
            owner_user_id INTEGER REFERENCES users(id),
            created_by INTEGER REFERENCES users(id),
            updated_by INTEGER REFERENCES users(id),
            scheduled_at TEXT,
            published_at TEXT,
            archived_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(website_id,content_type,slug)
        );
        CREATE INDEX IF NOT EXISTS idx_website_cms_public
            ON school_website_cms_content(website_id,content_type,state,slug);
        CREATE INDEX IF NOT EXISTS idx_website_cms_tenant
            ON school_website_cms_content(school_id,website_id,updated_at);
        CREATE TABLE IF NOT EXISTS school_website_cms_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            content_id INTEGER NOT NULL,
            version_number INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            created_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            FOREIGN KEY(content_id) REFERENCES school_website_cms_content(id) ON DELETE CASCADE,
            UNIQUE(content_id,version_number)
        );
        CREATE TABLE IF NOT EXISTS school_website_cms_approvals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            content_id INTEGER NOT NULL,
            submitted_by INTEGER REFERENCES users(id),
            reviewer_user_id INTEGER REFERENCES users(id),
            decision TEXT NOT NULL CHECK(decision IN ('pending','approved','rejected')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            decided_at TEXT,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            FOREIGN KEY(content_id) REFERENCES school_website_cms_content(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_website_cms_approval_queue
            ON school_website_cms_approvals(school_id,decision,created_at);
        CREATE TABLE IF NOT EXISTS school_website_cms_editors (
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id),
            can_edit INTEGER NOT NULL DEFAULT 1 CHECK(can_edit IN (0,1)),
            can_review INTEGER NOT NULL DEFAULT 0 CHECK(can_review IN (0,1)),
            created_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(website_id,user_id),
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS school_website_cms_menus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT 'main',
            created_by INTEGER REFERENCES users(id),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(website_id,location,name)
        );
        CREATE TABLE IF NOT EXISTS school_website_cms_menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            menu_id INTEGER NOT NULL REFERENCES school_website_cms_menus(id) ON DELETE CASCADE,
            label TEXT NOT NULL,
            url TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            visible INTEGER NOT NULL DEFAULT 1 CHECK(visible IN (0,1)),
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS school_website_cms_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            block_type TEXT NOT NULL,
            content_json TEXT NOT NULL DEFAULT '{}',
            created_by INTEGER REFERENCES users(id),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(website_id,name)
        );
        CREATE TABLE IF NOT EXISTS school_website_cms_media (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id INTEGER NOT NULL,
            website_id INTEGER NOT NULL,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            byte_size INTEGER NOT NULL,
            alt_text TEXT NOT NULL DEFAULT '',
            is_public INTEGER NOT NULL DEFAULT 0 CHECK(is_public IN (0,1)),
            uploaded_by INTEGER REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(school_id,website_id)
                REFERENCES school_websites(school_id,id) ON DELETE CASCADE,
            UNIQUE(website_id,stored_name)
        );
        """)
    finally:
        connection.close()


def _tenant(require_school_context):
    if not current_user.is_authenticated:
        abort(401)
    school_id = require_school_context()
    if not school_id:
        abort(403)
    return int(school_id)


def _cms_access(connection, website, school_id, mode="edit"):
    if int(website["school_id"]) != int(school_id):
        abort(404)
    from authorization import has_permission
    permission = "school.publish_websites" if mode == "publish" else "school.manage_websites"
    if has_permission(connection, permission, school_id, None, None, None):
        return
    editor = connection.execute(
        "SELECT can_edit,can_review FROM school_website_cms_editors "
        "WHERE school_id=? AND website_id=? AND user_id=?",
        (school_id, website["id"], current_user.id),
    ).fetchone()
    if editor and ((mode == "edit" and editor["can_edit"]) or
                   (mode == "review" and editor["can_review"])):
        return
    abort(403)


def _website(connection, school_id, website_id):
    row = connection.execute(
        "SELECT * FROM school_websites WHERE id=? AND school_id=?",
        (website_id, school_id),
    ).fetchone()
    if row is None:
        abort(404)
    return row


def _content_snapshot(row):
    return {key: row[key] for key in (
        "content_type", "title", "slug", "summary", "body", "metadata_json",
        "state", "owner_user_id", "scheduled_at", "published_at", "archived_at"
    )}


def _revision(connection, content, label=""):
    latest = connection.execute(
        "SELECT COALESCE(MAX(version_number),0) AS n FROM school_website_cms_revisions "
        "WHERE content_id=? AND school_id=?",
        (content["id"], content["school_id"]),
    ).fetchone()["n"]
    connection.execute(
        """INSERT INTO school_website_cms_revisions
           (school_id,website_id,content_id,version_number,snapshot_json,label,created_by)
           VALUES(?,?,?,?,?,?,?)""",
        (content["school_id"], content["website_id"], content["id"], int(latest)+1,
         json.dumps(_content_snapshot(content), sort_keys=True), str(label)[:160],
         current_user.id),
    )


def _payload(row):
    result = dict(row)
    try:
        result["metadata"] = json.loads(result.pop("metadata_json") or "{}")
    except (TypeError, ValueError):
        result["metadata"] = {}
    return result


def create_school_website_cms_blueprint(connection_factory, require_school_context, instance_dir):
    bp = Blueprint("school_website_cms", __name__)
    media_root = Path(instance_dir) / "school_website_media"

    @bp.get("/api/school-websites/<int:website_id>/cms/content")
    @login_required
    def list_content(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            rows = connection.execute(
                """SELECT * FROM school_website_cms_content
                   WHERE school_id=? AND website_id=?
                   ORDER BY updated_at DESC,id DESC""", (school_id, website_id)
            ).fetchall()
            return jsonify(contents=[_payload(row) for row in rows])
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/content")
    @login_required
    def create_content(website_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        content_type = str(data.get("content_type", "page"))
        title = str(data.get("title", "")).strip()[:180]
        slug = str(data.get("slug", "")).strip().lower()
        if content_type not in CONTENT_TYPES or not title or not SLUG_RE.fullmatch(slug):
            abort(400, description="Choose a supported content type and provide a valid title and URL slug.")
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            cursor = connection.execute(
                """INSERT INTO school_website_cms_content
                   (school_id,website_id,content_type,title,slug,summary,body,metadata_json,
                    owner_user_id,created_by,updated_by)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (school_id, website_id, content_type, title, slug,
                 str(data.get("summary", ""))[:1000], str(data.get("body", ""))[:50000],
                 json.dumps(data.get("metadata", {}) if isinstance(data.get("metadata", {}), dict) else {}),
                 current_user.id, current_user.id, current_user.id),
            )
            connection.commit()
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=?", (cursor.lastrowid,)
            ).fetchone()
            return jsonify(content=_payload(row)), 201
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.patch("/api/school-websites/<int:website_id>/cms/content/<int:content_id>")
    @login_required
    def update_content(website_id, content_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            if row is None:
                abort(404)
            if row["owner_user_id"] != current_user.id:
                _cms_access(connection, website, school_id, "edit")
            title = str(data.get("title", row["title"])).strip()[:180]
            slug = str(data.get("slug", row["slug"])).strip().lower()
            if not title or not SLUG_RE.fullmatch(slug):
                abort(400, description="A valid title and URL slug are required.")
            _revision(connection, row, "Before edit")
            connection.execute(
                """UPDATE school_website_cms_content SET title=?,slug=?,summary=?,body=?,
                   metadata_json=?,updated_by=?,updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND school_id=? AND website_id=?""",
                (title, slug, str(data.get("summary", row["summary"]))[:1000],
                 str(data.get("body", row["body"]))[:50000],
                 json.dumps(data.get("metadata", json.loads(row["metadata_json"] or "{}"))
                            if isinstance(data.get("metadata", {}), dict) else {}),
                 current_user.id, content_id, school_id, website_id),
            )
            connection.commit()
            updated = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=?", (content_id,)
            ).fetchone()
            return jsonify(content=_payload(updated))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/submit")
    @login_required
    def submit_for_review(website_id, content_id):
        return _set_workflow_state(website_id, content_id, "review")

    @bp.post("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/approve")
    @login_required
    def approve_content(website_id, content_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id, "review")
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            if row is None or row["state"] != "review":
                abort(409, description="Only content awaiting review can be approved.")
            decision = str(data.get("decision", "approved"))
            if decision not in {"approved", "rejected"}:
                abort(400)
            connection.execute(
                """UPDATE school_website_cms_approvals SET decision=?,reviewer_user_id=?,
                   note=?,decided_at=CURRENT_TIMESTAMP WHERE id=(SELECT MAX(id)
                   FROM school_website_cms_approvals WHERE content_id=? AND decision='pending')""",
                (decision, current_user.id, str(data.get("note", ""))[:1000], content_id),
            )
            next_state = "draft" if decision == "rejected" else "draft"
            connection.execute(
                "UPDATE school_website_cms_content SET state=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (next_state, current_user.id, content_id),
            )
            connection.commit()
            return jsonify(state=next_state, decision=decision)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _set_workflow_state(website_id, content_id, target):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            if row is None or row["state"] not in {"draft", "archived"}:
                abort(409, description="Only draft or archived content can be submitted for review.")
            connection.execute(
                "UPDATE school_website_cms_content SET state='review',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (current_user.id, content_id),
            )
            connection.execute(
                """INSERT INTO school_website_cms_approvals
                   (school_id,website_id,content_id,submitted_by,decision)
                   VALUES(?,?,?,?, 'pending')""",
                (school_id, website_id, content_id, current_user.id),
            )
            connection.commit()
            return jsonify(state="review")
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/publish")
    @login_required
    def publish_content(website_id, content_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id, "publish")
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            if row is None:
                abort(404)
            if row["state"] != "draft":
                abort(409, description="Content must be approved and returned to draft before publishing.")
            scheduled_at = str(data.get("scheduled_at", "")).strip()
            if scheduled_at:
                try:
                    scheduled = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
                except ValueError:
                    abort(400, description="Provide a valid ISO 8601 publication time.")
                if scheduled.tzinfo is None:
                    abort(400, description="Scheduled publication time must include a timezone.")
                if scheduled.astimezone(timezone.utc) > datetime.now(timezone.utc):
                    connection.execute(
                        "UPDATE school_website_cms_content SET state='scheduled',scheduled_at=?,updated_by=? WHERE id=?",
                        (scheduled.isoformat(), current_user.id, content_id),
                    )
                    connection.commit()
                    return jsonify(state="scheduled", scheduled_at=scheduled.isoformat())
            _revision(connection, row, "Before publish")
            connection.execute(
                """UPDATE school_website_cms_content SET state='published',published_at=CURRENT_TIMESTAMP,
                   scheduled_at=NULL,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (current_user.id, content_id),
            )
            connection.commit()
            return jsonify(state="published")
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/archive")
    @login_required
    def archive_content(website_id, content_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id, "edit")
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            if row is None:
                abort(404)
            _revision(connection, row, "Before archive")
            connection.execute(
                "UPDATE school_website_cms_content SET state='archived',archived_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?",
                (current_user.id, content_id),
            )
            connection.commit()
            return jsonify(state="archived")
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/revisions")
    @login_required
    def list_revisions(website_id, content_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            rows = connection.execute(
                """SELECT id,version_number,label,created_by,created_at
                   FROM school_website_cms_revisions
                   WHERE content_id=? AND website_id=? AND school_id=?
                   ORDER BY version_number DESC""", (content_id, website_id, school_id)
            ).fetchall()
            return jsonify(revisions=[dict(row) for row in rows])
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/content/<int:content_id>/restore/<int:revision_id>")
    @login_required
    def restore_revision(website_id, content_id, revision_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            row = connection.execute(
                "SELECT * FROM school_website_cms_content WHERE id=? AND website_id=? AND school_id=?",
                (content_id, website_id, school_id),
            ).fetchone()
            revision = connection.execute(
                """SELECT * FROM school_website_cms_revisions
                   WHERE id=? AND content_id=? AND website_id=? AND school_id=?""",
                (revision_id, content_id, website_id, school_id),
            ).fetchone()
            if row is None or revision is None:
                abort(404)
            _revision(connection, row, "Before revision restoration")
            snapshot = json.loads(revision["snapshot_json"])
            connection.execute(
                """UPDATE school_website_cms_content SET content_type=?,title=?,slug=?,summary=?,
                   body=?,metadata_json=?,state='draft',scheduled_at=NULL,published_at=NULL,
                   archived_at=NULL,updated_by=?,updated_at=CURRENT_TIMESTAMP
                   WHERE id=? AND school_id=? AND website_id=?""",
                (snapshot["content_type"], snapshot["title"], snapshot["slug"],
                 snapshot["summary"], snapshot["body"], snapshot["metadata_json"],
                 current_user.id, content_id, school_id, website_id),
            )
            connection.commit()
            return jsonify(state="draft", restored_revision=revision_id)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/media")
    @login_required
    def upload_media(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        saved_path = None
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            upload = request.files.get("file")
            if upload is None or not upload.filename:
                abort(400, description="Choose a media file to upload.")
            original = secure_filename(upload.filename)[:180]
            suffix = Path(original).suffix.lower()
            rule = MEDIA_TYPES.get(suffix)
            if not rule:
                abort(400, description="Allowed media: JPEG, PNG, WebP images and PDF documents.")
            payload = upload.stream.read(MAX_MEDIA_BYTES + 1)
            if not payload or len(payload) > MAX_MEDIA_BYTES:
                abort(413, description="Media files must be 5 MB or smaller.")
            mime, signature_check = rule
            if not signature_check(payload):
                abort(400, description="File content does not match its allowed file type.")
            is_public = str(request.form.get("is_public", "")).lower() in {"1", "true", "yes"}
            if is_public:
                _cms_access(connection, website, school_id, "publish")
            alt_text = str(request.form.get("alt_text", "")).strip()[:300]
            if mime.startswith("image/") and not alt_text:
                abort(400, description="Provide descriptive alternative text for images.")
            stored = uuid.uuid4().hex + suffix
            target_dir = media_root / str(school_id) / str(website_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            saved_path = target_dir / stored
            with saved_path.open("xb") as handle:
                handle.write(payload)
            cursor = connection.execute(
                """INSERT INTO school_website_cms_media
                   (school_id,website_id,original_name,stored_name,mime_type,byte_size,
                    alt_text,is_public,uploaded_by)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (school_id, website_id, original, stored, mime, len(payload),
                 alt_text, int(is_public), current_user.id),
            )
            connection.commit()
            return jsonify(media_id=cursor.lastrowid, filename=original, mime_type=mime,
                           byte_size=len(payload), is_public=is_public), 201
        except Exception:
            connection.rollback()
            if saved_path and saved_path.exists():
                saved_path.unlink()
            raise
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/cms/media")
    @login_required
    def list_media(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            rows = connection.execute(
                """SELECT id,original_name,mime_type,byte_size,alt_text,is_public,created_at
                   FROM school_website_cms_media WHERE school_id=? AND website_id=?
                   ORDER BY created_at DESC""", (school_id, website_id)
            ).fetchall()
            return jsonify(media=[dict(row) for row in rows])
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/cms/media/<int:media_id>")
    @login_required
    def download_private_media(website_id, media_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            row = connection.execute(
                """SELECT * FROM school_website_cms_media
                   WHERE id=? AND school_id=? AND website_id=?""",
                (media_id, school_id, website_id),
            ).fetchone()
            if row is None:
                abort(404)
            path = media_root / str(school_id) / str(website_id) / row["stored_name"]
            if not path.is_file():
                abort(404)
            return send_file(path, mimetype=row["mime_type"], as_attachment=True,
                             download_name=row["original_name"], conditional=True)
        finally:
            connection.close()

    @bp.get("/school-sites/<website_slug>/media/<int:media_id>")
    def public_media(website_slug, media_id):
        connection = connection_factory()
        try:
            row = connection.execute(
                """SELECT m.*,w.status AS website_status FROM school_website_cms_media m
                   JOIN school_websites w ON w.id=m.website_id AND w.school_id=m.school_id
                   JOIN schools s ON s.id=m.school_id
                   WHERE w.slug=? AND m.id=? AND m.is_public=1 AND w.status='published'
                     AND s.status='active' AND s.lifecycle_status='active'""",
                (website_slug, media_id),
            ).fetchone()
            if row is None:
                abort(404)
            path = media_root / str(row["school_id"]) / str(row["website_id"]) / row["stored_name"]
            if not path.is_file():
                abort(404)
            return send_file(path, mimetype=row["mime_type"], as_attachment=False,
                             download_name=row["original_name"], conditional=True)
        finally:
            connection.close()

    @bp.get("/school-sites/<website_slug>/content/<content_type>/<slug>")
    def public_content(website_slug, content_type, slug):
        if content_type not in CONTENT_TYPES:
            abort(404)
        connection = connection_factory()
        try:
            row = connection.execute(
                """SELECT c.* FROM school_website_cms_content c
                   JOIN school_websites w ON w.id=c.website_id AND w.school_id=c.school_id
                   JOIN schools s ON s.id=c.school_id
                   WHERE w.slug=? AND c.content_type=? AND c.slug=? AND c.state='published'
                     AND w.status='published' AND s.status='active'
                     AND s.lifecycle_status='active'""",
                (website_slug, content_type, slug),
            ).fetchone()
            if row is None:
                abort(404)
            content = _payload(row)
            public_fields = ("id", "content_type", "title", "slug", "summary", "body",
                             "metadata", "published_at")
            return jsonify(content={key: content[key] for key in public_fields})
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/cms/menus")
    @login_required
    def list_menus(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            menus = connection.execute(
                "SELECT * FROM school_website_cms_menus WHERE school_id=? AND website_id=? ORDER BY id",
                (school_id, website_id),
            ).fetchall()
            result = []
            for menu in menus:
                items = connection.execute(
                    """SELECT id,label,url,position,visible FROM school_website_cms_menu_items
                       WHERE menu_id=? AND school_id=? AND website_id=? ORDER BY position,id""",
                    (menu["id"], school_id, website_id),
                ).fetchall()
                result.append({"menu": dict(menu), "items": [dict(item) for item in items]})
            return jsonify(menus=result)
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/menus")
    @login_required
    def save_menu(website_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()[:100]
        location = str(data.get("location", "main")).strip()[:40]
        items = data.get("items", [])
        if not name or not isinstance(items, list) or len(items) > 40:
            abort(400, description="A menu name and at most 40 menu items are required.")
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            cursor = connection.execute(
                """INSERT INTO school_website_cms_menus
                   (school_id,website_id,name,location,created_by) VALUES(?,?,?,?,?)
                   ON CONFLICT(website_id,location,name) DO UPDATE SET updated_at=CURRENT_TIMESTAMP""",
                (school_id, website_id, name, location, current_user.id),
            )
            menu = connection.execute(
                "SELECT * FROM school_website_cms_menus WHERE website_id=? AND location=? AND name=?",
                (website_id, location, name),
            ).fetchone()
            connection.execute(
                "DELETE FROM school_website_cms_menu_items WHERE menu_id=? AND school_id=? AND website_id=?",
                (menu["id"], school_id, website_id),
            )
            for position, item in enumerate(items):
                if not isinstance(item, dict):
                    abort(400)
                label = str(item.get("label", "")).strip()[:120]
                url = str(item.get("url", "")).strip()[:500]
                if not label or not (url.startswith("/") and not url.startswith("//") or url.startswith("https://")):
                    abort(400, description="Menu links must be safe site-relative or HTTPS URLs.")
                connection.execute(
                    """INSERT INTO school_website_cms_menu_items
                       (school_id,website_id,menu_id,label,url,position,visible)
                       VALUES(?,?,?,?,?,?,?)""",
                    (school_id, website_id, menu["id"], label, url, position,
                     int(bool(item.get("visible", True)))),
                )
            connection.commit()
            return jsonify(menu_id=menu["id"], item_count=len(items))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/api/school-websites/<int:website_id>/cms/blocks")
    @login_required
    def list_blocks(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            rows = connection.execute(
                "SELECT * FROM school_website_cms_blocks WHERE school_id=? AND website_id=? ORDER BY name",
                (school_id, website_id),
            ).fetchall()
            return jsonify(blocks=[dict(row) for row in rows])
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/blocks")
    @login_required
    def save_block(website_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()[:100]
        block_type = str(data.get("block_type", "text")).strip()[:40]
        content = data.get("content", {})
        if not name or not isinstance(content, dict):
            abort(400, description="Provide a block name and structured JSON content.")
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id)
            connection.execute(
                """INSERT INTO school_website_cms_blocks
                   (school_id,website_id,name,block_type,content_json,created_by)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(website_id,name) DO UPDATE SET
                   block_type=excluded.block_type,content_json=excluded.content_json,
                   updated_at=CURRENT_TIMESTAMP""",
                (school_id, website_id, name, block_type, json.dumps(content), current_user.id),
            )
            connection.commit()
            return jsonify(saved=True)
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/editors")
    @login_required
    def grant_editor(website_id):
        school_id = _tenant(require_school_context)
        data = request.get_json(silent=True) or {}
        user_id = data.get("user_id")
        if not isinstance(user_id, int) or user_id <= 0:
            abort(400, description="A valid school user ID is required.")
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            from authorization import require_permission
            require_permission("school.manage_websites", connection_factory, school_id=school_id)
            membership = connection.execute(
                "SELECT 1 FROM school_memberships WHERE school_id=? AND user_id=? AND status='active'",
                (school_id, user_id),
            ).fetchone()
            if not membership:
                abort(404, description="The editor must have an active membership in this school.")
            connection.execute(
                """INSERT INTO school_website_cms_editors
                   (school_id,website_id,user_id,can_edit,can_review,created_by)
                   VALUES(?,?,?,?,?,?) ON CONFLICT(website_id,user_id) DO UPDATE SET
                   can_edit=excluded.can_edit,can_review=excluded.can_review""",
                (school_id, website_id, user_id, int(bool(data.get("can_edit", True))),
                 int(bool(data.get("can_review", False))), current_user.id),
            )
            connection.commit()
            return jsonify(saved=True)
        finally:
            connection.close()

    @bp.post("/api/school-websites/<int:website_id>/cms/publish-due")
    @login_required
    def publish_due(website_id):
        school_id = _tenant(require_school_context)
        connection = connection_factory()
        try:
            website = _website(connection, school_id, website_id)
            _cms_access(connection, website, school_id, "publish")
            due = connection.execute(
                """SELECT id FROM school_website_cms_content
                   WHERE school_id=? AND website_id=? AND state='scheduled'
                     AND scheduled_at IS NOT NULL AND datetime(scheduled_at)<=CURRENT_TIMESTAMP
                   ORDER BY scheduled_at,id""",
                (school_id, website_id),
            ).fetchall()
            ids = [int(row["id"]) for row in due]
            if ids:
                placeholders = ",".join("?" for _ in ids)
                connection.execute(
                    f"""UPDATE school_website_cms_content SET state='published',
                        published_at=CURRENT_TIMESTAMP,scheduled_at=NULL,
                        updated_at=CURRENT_TIMESTAMP
                        WHERE school_id=? AND website_id=? AND id IN ({placeholders})
                          AND state='scheduled'""",
                    [school_id, website_id, *ids],
                )
            connection.commit()
            return jsonify(published_ids=ids, count=len(ids))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @bp.get("/school-sites/<website_slug>/navigation/<location>")
    def public_navigation(website_slug, location):
        connection = connection_factory()
        try:
            menu = connection.execute(
                """SELECT m.id FROM school_website_cms_menus m
                   JOIN school_websites w ON w.id=m.website_id AND w.school_id=m.school_id
                   JOIN schools s ON s.id=m.school_id
                   WHERE w.slug=? AND m.location=? AND w.status='published'
                     AND s.status='active' AND s.lifecycle_status='active'
                   ORDER BY m.id LIMIT 1""",
                (website_slug, location),
            ).fetchone()
            if menu is None:
                abort(404)
            items = connection.execute(
                """SELECT label,url,position FROM school_website_cms_menu_items
                   WHERE menu_id=? AND visible=1 ORDER BY position,id""",
                (menu["id"],),
            ).fetchall()
            return jsonify(items=[dict(item) for item in items])
        finally:
            connection.close()

    return bp
