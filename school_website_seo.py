"""Tenant-isolated SEO, accessibility and field-performance support."""
import json
import re
from urllib.parse import urlparse
from flask import Blueprint, abort, current_app, jsonify, make_response, request

SEO_KEYS = {"title", "description", "canonical_url", "robots", "og_image", "og_type", "locale", "twitter_card"}
ROBOTS = {"index,follow", "noindex,follow", "noindex,nofollow"}
METRICS = {"lcp_ms", "cls", "inp_ms"}


def _obj(raw):
    try:
        value = json.loads(raw or "{}") if not isinstance(raw, dict) else raw
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def initialize_school_website_seo_schema(factory):
    db = factory()
    try:
        for table in ("school_websites", "school_website_pages"):
            columns = {r["name"] for r in db.execute("PRAGMA table_info(" + table + ")")}
            if "seo_json" not in columns:
                db.execute("ALTER TABLE " + table + " ADD COLUMN seo_json TEXT NOT NULL DEFAULT '{}'")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS school_website_performance (
          id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER NOT NULL,
          website_id INTEGER NOT NULL, page_path TEXT NOT NULL,
          lcp_ms REAL, cls REAL, inp_ms REAL,
          recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(school_id,website_id) REFERENCES school_websites(school_id,id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_website_perf_tenant
          ON school_website_performance(school_id,website_id,recorded_at);
        """)
        db.commit()
    finally:
        db.close()


def _clean(data, previous=None):
    if not isinstance(data, dict):
        abort(400, description="SEO settings must be an object.")
    out = dict(_obj(previous))
    for key in SEO_KEYS:
        if key not in data:
            continue
        value = str(data[key] or "").strip()
        if key in ("title", "description"):
            out[key] = value[:160 if key == "title" else 320]
        elif key == "robots":
            if value not in ROBOTS:
                abort(400, description="Invalid robots policy.")
            out[key] = value
        elif key in ("canonical_url", "og_image"):
            if value:
                parsed = urlparse(value)
                if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                    abort(400, description="Canonical and social image URLs must be absolute HTTPS URLs.")
            out[key] = value
        elif key == "og_type":
            if value not in ("website", "article"):
                abort(400, description="Invalid social content type.")
            out[key] = value
        elif key == "locale":
            if value and not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", value):
                abort(400, description="Use a locale such as en or en-LR.")
            out[key] = value
        elif key == "twitter_card":
            if value not in ("summary", "summary_large_image"):
                abort(400, description="Invalid Twitter card type.")
            out[key] = value
    return out


def create_school_website_seo_blueprint(factory, require_school_context):
    bp = Blueprint("school_website_seo", __name__)

    def authorized(school_id):
        from authorization import require_permission
        require_permission("school.manage_websites", factory, school_id=school_id)

    @bp.get("/api/school-websites/<int:website_id>/seo")
    def get_site_seo(website_id):
        from flask_login import login_required
        from flask import g
        return _site_seo_read(website_id)

    def _site_seo_read(website_id):
        from flask_login import current_user
        from flask import abort, jsonify
        from flask_login import login_required
        from flask import request
        from flask_login import current_user
        if not current_user.is_authenticated:
            abort(401)
        sid = require_school_context()
        if not sid:
            abort(403)
        authorized(sid)
        db = factory()
        try:
            row = db.execute("SELECT seo_json FROM school_websites WHERE id=? AND school_id=?", (website_id, sid)).fetchone()
            if not row:
                abort(404)
            return jsonify({"seo": _obj(row["seo_json"])})
        finally:
            db.close()

    @bp.put("/api/school-websites/<int:website_id>/seo")
    def put_site_seo(website_id):
        from flask_login import current_user
        if not current_user.is_authenticated:
            abort(401)
        sid = require_school_context()
        if not sid:
            abort(403)
        authorized(sid)
        db = factory()
        try:
            row = db.execute("SELECT seo_json FROM school_websites WHERE id=? AND school_id=?", (website_id, sid)).fetchone()
            if not row:
                abort(404)
            updated = _clean(request.get_json(silent=True) or {}, row["seo_json"])
            db.execute("UPDATE school_websites SET seo_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND school_id=?", (json.dumps(updated, sort_keys=True), website_id, sid))
            db.commit()
            return jsonify({"seo": updated})
        finally:
            db.close()

    @bp.put("/api/school-websites/<int:website_id>/pages/<int:page_id>/seo")
    def put_page_seo(website_id, page_id):
        from flask_login import current_user
        if not current_user.is_authenticated:
            abort(401)
        sid = require_school_context()
        if not sid:
            abort(403)
        authorized(sid)
        db = factory()
        try:
            row = db.execute("SELECT seo_json FROM school_website_pages WHERE id=? AND website_id=? AND school_id=?", (page_id, website_id, sid)).fetchone()
            if not row:
                abort(404)
            updated = _clean(request.get_json(silent=True) or {}, row["seo_json"])
            db.execute("UPDATE school_website_pages SET seo_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND website_id=? AND school_id=?", (json.dumps(updated, sort_keys=True), page_id, website_id, sid))
            db.commit()
            return jsonify({"seo": updated})
        finally:
            db.close()

    @bp.get("/school-sites/<slug>/sitemap.xml")
    def sitemap(slug):
        db = factory()
        try:
            site = db.execute("""SELECT w.* FROM school_websites w JOIN schools s ON s.id=w.school_id
                WHERE w.slug=? AND w.status='published' AND s.status='active' AND s.lifecycle_status='active'""", (slug,)).fetchone()
            if not site:
                abort(404)
            pages = db.execute("""SELECT COALESCE(published_slug,slug) slug,updated_at,seo_json
                FROM school_website_pages WHERE website_id=? AND school_id=? AND status='published'
                ORDER BY is_home DESC,navigation_order,slug""", (site["id"], site["school_id"])).fetchall()
            base = request.url_root.rstrip("/")
            urls = []
            site_policy = _obj(site["seo_json"]).get("robots", "index,follow")
            for page in pages:
                meta = _obj(page["seo_json"])
                if meta.get("robots", site_policy).startswith("noindex"):
                    continue
                path = "" if page["slug"] == "home" else "/" + page["slug"]
                loc = meta.get("canonical_url") or base + "/school-sites/" + slug + path
                loc = loc.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                urls.append("<url><loc>" + loc + "</loc><lastmod>" + page["updated_at"][:10] + "</lastmod></url>")
            response = make_response('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(urls) + "</urlset>")
            response.headers["Content-Type"] = "application/xml; charset=utf-8"
            response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=600"
            return response
        finally:
            db.close()

    @bp.get("/school-sites/<slug>/robots.txt")
    def robots(slug):
        db = factory()
        try:
            site = db.execute("SELECT seo_json FROM school_websites WHERE slug=? AND status='published'", (slug,)).fetchone()
            if not site:
                abort(404)
            policy = _obj(site["seo_json"]).get("robots", "index,follow")
            rule = "Allow: /"  # Crawlers must fetch pages to observe the noindex meta directive.
            response = make_response("User-agent: *\n" + rule + "\nSitemap: " + request.url_root.rstrip("/") + "/school-sites/" + slug + "/sitemap.xml\n")
            response.headers["Content-Type"] = "text/plain; charset=utf-8"
            response.headers["Cache-Control"] = "public, max-age=300"
            return response
        finally:
            db.close()

    @bp.post("/school-sites/<slug>/performance")
    def performance_beacon(slug):
        values = request.get_json(silent=True) or {}
        if set(values) - METRICS:
            abort(400)
        cleaned = {}
        for key in METRICS:
            value = values.get(key)
            if value is None:
                cleaned[key] = None
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                abort(400)
            if value < 0 or value > (10 if key == "cls" else 60000):
                abort(400)
            cleaned[key] = value
        path = request.args.get("path", "/")[:240]
        if not path.startswith("/") or path.startswith("//"):
            abort(400)
        db = factory()
        try:
            site = db.execute("""SELECT w.id,w.school_id FROM school_websites w JOIN schools s ON s.id=w.school_id
                WHERE w.slug=? AND w.status='published' AND s.status='active' AND s.lifecycle_status='active'""", (slug,)).fetchone()
            if not site:
                abort(404)
            db.execute("INSERT INTO school_website_performance(school_id,website_id,page_path,lcp_ms,cls,inp_ms) VALUES(?,?,?,?,?,?)",
                       (site["school_id"], site["id"], path, cleaned["lcp_ms"], cleaned["cls"], cleaned["inp_ms"]))
            db.commit()
            response = jsonify({"recorded": True})
            response.headers["Cache-Control"] = "no-store"
            return response, 202
        finally:
            db.close()

    @bp.get("/api/school-websites/<int:website_id>/performance")
    def performance_report(website_id):
        from flask_login import current_user
        if not current_user.is_authenticated:
            abort(401)
        sid = require_school_context()
        if not sid:
            abort(403)
        authorized(sid)
        db = factory()
        try:
            site = db.execute("SELECT id FROM school_websites WHERE id=? AND school_id=?", (website_id, sid)).fetchone()
            if not site:
                abort(404)
            row = db.execute("""SELECT COUNT(*) samples,AVG(lcp_ms) avg_lcp_ms,AVG(cls) avg_cls,AVG(inp_ms) avg_inp_ms
                FROM school_website_performance WHERE website_id=? AND school_id=? AND recorded_at>=datetime('now','-30 days')""",
                (website_id, sid)).fetchone()
            return jsonify(dict(row))
        finally:
            db.close()

    @bp.after_app_request
    def enrich_public_html(response):
        if response.status_code != 200 or "text/html" not in response.headers.get("Content-Type", "") or request.method != "GET":
            return response
        slug = None
        page_slug = "home"
        if request.path.startswith("/school-sites/"):
            parts = request.path.strip("/").split("/")
            if len(parts) >= 2 and parts[1] not in ("sitemap.xml", "robots.txt", "performance"):
                slug = parts[1]
                page_slug = parts[2] if len(parts) > 2 else "home"
        if not slug:
            host = (request.host or "").split(":")[0].lower()
            db = factory()
            try:
                domain = db.execute("""SELECT w.slug FROM school_website_domains d JOIN school_websites w
                    ON w.id=d.website_id AND w.school_id=d.school_id
                    WHERE d.hostname=? AND d.status='verified' AND w.status='published'""", (host,)).fetchone()
                if domain:
                    slug = domain["slug"]
                    page_slug = request.path.strip("/") or "home"
            finally:
                db.close()
        if not slug:
            return response
        db = factory()
        try:
            row = db.execute("""SELECT w.id website_id,w.school_id,w.slug website_slug,w.seo_json website_seo_json,
                p.id page_id,COALESCE(p.published_slug,p.slug) page_slug,
                COALESCE(p.published_title,p.title) page_title,p.seo_json page_seo_json,
                s.name school_name,s.description school_description,s.city,s.country_code,
                s.contact_email,s.contact_phone
                FROM school_websites w JOIN school_website_pages p ON p.website_id=w.id AND p.school_id=w.school_id
                JOIN schools s ON s.id=w.school_id
                WHERE w.slug=? AND w.status='published' AND p.status='published'
                AND COALESCE(p.published_slug,p.slug)=? AND s.status='active' AND s.lifecycle_status='active'""",
                (slug, page_slug)).fetchone()
            if not row:
                return response
            site_meta = _obj(row["website_seo_json"])
            page_meta = _obj(row["page_seo_json"])
            meta = {**site_meta, **page_meta}
            canonical = meta.get("canonical_url") or request.base_url
            title = meta.get("title") or (row["page_title"] + " | " + row["school_name"])
            description = meta.get("description") or row["school_description"] or ""
            policy = meta.get("robots", "index,follow")
            structured = {"@context":"https://schema.org","@type":"School","name":row["school_name"],"url":canonical,"description":description}
            if row["contact_email"]: structured["email"] = row["contact_email"]
            if row["contact_phone"]: structured["telephone"] = row["contact_phone"]
            if row["city"] or row["country_code"]: structured["address"] = {"@type":"PostalAddress","addressLocality":row["city"] or "","addressCountry":row["country_code"] or ""}
            head = ('<link rel="canonical" href="' + canonical.replace("&","&amp;").replace('"',"&quot;") + '">' +
                    '<meta name="robots" content="' + policy + '">' +
                    '<meta property="og:type" content="' + meta.get("og_type","website") + '">' +
                    '<meta property="og:title" content="' + title.replace("&","&amp;").replace('"',"&quot;") + '">' +
                    '<meta property="og:description" content="' + description.replace("&","&amp;").replace('"',"&quot;") + '">' +
                    '<meta property="og:url" content="' + canonical.replace("&","&amp;").replace('"',"&quot;") + '">' +
                    '<meta property="og:locale" content="' + meta.get("locale","en") + '">' +
                    ('<meta property="og:image" content="' + meta["og_image"] + '">' if meta.get("og_image") else "") +
                    '<meta name="twitter:card" content="' + meta.get("twitter_card","summary_large_image") + '">' +
                    '<script type="application/ld+json">' + json.dumps(structured).replace("</","<\\/") + '</script>')
            import html as html_escape
            html = response.get_data(as_text=True)
            locale = meta.get("locale", "en")
            html = re.sub(r'<html lang="[^"]*"', '<html lang="' + locale + '"', html, count=1, flags=re.I)
            html = re.sub(r"<title>.*?</title>", "<title>" + html_escape.escape(title) + "</title>", html, count=1, flags=re.I|re.S)
            html = re.sub(r'<meta name="description" content="[^"]*">', '<meta name="description" content="' + html_escape.escape(description, quote=True) + '">', html, count=1, flags=re.I)
            html = html.replace("</head>", head + "</head>", 1)
            html = html.replace("</head>", '<style>.skip-link{position:absolute;left:-9999px;top:0;background:#fff;color:#172b45;padding:.75rem;z-index:999}.skip-link:focus{left:1rem;top:1rem}</style></head>', 1)
            html = html.replace("<main>", '<a class="skip-link" href="#main-content">Skip to main content</a><main id="main-content">', 1)
            html = html.replace("</body>", '<script>try{let lcp=0,cls=0,inp=0;new PerformanceObserver(x=>{for(const e of x.getEntries())if(!e.hadRecentInput)cls+=e.value}).observe({type:"layout-shift",buffered:true});new PerformanceObserver(x=>{for(const e of x.getEntries())lcp=e.startTime}).observe({type:"largest-contentful-paint",buffered:true});new PerformanceObserver(x=>{for(const e of x.getEntries())inp=Math.max(inp,e.duration)}).observe({type:"event",buffered:true,durationThreshold:40});addEventListener("pagehide",()=>navigator.sendBeacon("/school-sites/' + slug + '/performance?path="+encodeURIComponent(location.pathname),new Blob([JSON.stringify({lcp_ms:lcp,cls:cls,inp_ms:inp})],{type:"application/json"})));}catch(e){}</script></body>', 1)
            response.set_data(html)
            response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
            response.headers["Vary"] = "Host, Accept-Encoding"
            return response
        finally:
            db.close()

    @bp.record_once
    def exempt_public_beacon_from_csrf(state):
        # This endpoint accepts only bounded anonymous performance metrics and
        # contains no state-changing school/application data.
        csrf = state.app.extensions.get("csrf")
        if csrf:
            csrf.exempt(performance_beacon)

    return bp
