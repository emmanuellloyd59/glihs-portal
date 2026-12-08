"""Tenant isolation and acceptance tests for school website SEO."""
import json
import unittest
from test_school_websites import SchoolWebsiteTests


class SchoolWebsiteSeoTests(SchoolWebsiteTests):
    def setUp(self):
        super().setUp()
        import app as portal
        self.portal = portal
        from school_website_seo import initialize_school_website_seo_schema
        initialize_school_website_seo_schema(portal.get_db_connection)

    def test_sitemaps_are_tenant_isolated_and_published_only(self):
        a = self.client.get("/school-sites/school-a-site/sitemap.xml")
        b = self.client.get("/school-sites/school-b-site/sitemap.xml")
        self.assertEqual(a.status_code, 200)
        self.assertEqual(b.status_code, 200)
        self.assertIn(b"school-a-site", a.data)
        self.assertNotIn(b"school-b-site", a.data)
        self.assertNotIn(b"school-a-site", b.data)
        self.assertEqual(self.client.get("/school-sites/unpublished-site/sitemap.xml").status_code, 404)

    def test_robots_policy_is_tenant_specific_and_allows_noindex_crawling(self):
        response = self.client.get("/school-sites/school-a-site/robots.txt")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Allow: /", response.data)
        self.assertIn(b"school-a-site/sitemap.xml", response.data)

    def test_noindex_excludes_pages_from_sitemap(self):
        db = self.portal.get_db_connection()
        try:
            db.execute("UPDATE school_websites SET seo_json=? WHERE id=?",
                       (json.dumps({"robots":"noindex,follow"}), self.site_a))
            db.commit()
        finally:
            db.close()
        self.assertNotIn(b"<url>", self.client.get("/school-sites/school-a-site/sitemap.xml").data)

    def test_public_html_has_canonical_structured_data_and_accessibility_landmarks(self):
        response = self.client.get("/school-sites/school-a-site")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'rel="canonical"', response.data)
        self.assertIn(b'application/ld+json', response.data)
        self.assertIn(b'Skip to main content', response.data)
        self.assertIn(b'id="main-content"', response.data)
        self.assertIn(b'aria-label="Main navigation"', response.data)
        self.assertIn("max-age=60", response.headers.get("Cache-Control", ""))

    def test_public_performance_beacon_validates_and_records_metrics(self):
        response = self.client.post("/school-sites/school-a-site/performance?path=/about",
                                    json={"lcp_ms":1800,"cls":0.04,"inp_ms":120})
        self.assertEqual(response.status_code, 202)
        invalid = self.client.post("/school-sites/school-a-site/performance",
                                   json={"lcp_ms":-2})
        self.assertEqual(invalid.status_code, 400)
        db = self.portal.get_db_connection()
        try:
            row = db.execute("SELECT * FROM school_website_performance WHERE school_id=1 AND website_id=?",
                             (self.site_a,)).fetchone()
            self.assertEqual(row["lcp_ms"], 1800)
        finally:
            db.close()

    def test_seo_validator_rejects_insecure_canonical_urls(self):
        from school_website_seo import _clean
        with self.assertRaises(Exception):
            _clean({"canonical_url":"http://insecure.example/"})

    def test_page_metadata_is_stored_separately_from_another_school(self):
        db = self.portal.get_db_connection()
        try:
            db.execute("UPDATE school_websites SET seo_json=? WHERE id=?",
                       (json.dumps({"title":"Only School A"}), self.site_a))
            db.commit()
        finally:
            db.close()
        page_a = self.client.get("/school-sites/school-a-site")
        page_b = self.client.get("/school-sites/school-b-site")
        self.assertIn(b"Only School A", page_a.data)
        self.assertNotIn(b"Only School A", page_b.data)


if __name__ == "__main__":
    unittest.main()
