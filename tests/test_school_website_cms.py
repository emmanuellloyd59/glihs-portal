"""Tenant, permission and revision regression tests for the school website CMS."""
import io
import shutil
import unittest
from werkzeug.security import generate_password_hash

from test_app import PortalTestSupport
import app as portal


class SchoolWebsiteCMSTests(PortalTestSupport, unittest.TestCase):
    def setUp(self):
        super().setUp()
        connection = portal.get_db_connection()
        try:
            connection.execute("UPDATE schools SET status='active',lifecycle_status='active' WHERE id=1")
            self.admin_id = connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,
                   is_super_admin,school_id)
                   VALUES('cms_admin','CMS Administrator','cms-admin@example.test',
                   ?, 'school_admin','active',0,1)""", (generate_password_hash('cms-admin-password'),)
            ).lastrowid
            connection.execute(
                """INSERT INTO school_memberships(user_id,school_id,role,status,is_primary)
                   VALUES(?,1,'school_admin','active',1)""", (self.admin_id,)
            )
            self.school_b = connection.execute(
                "INSERT INTO schools(name,slug,status,lifecycle_status) VALUES('CMS School B','cms-school-b','active','active')"
            ).lastrowid
            self.other_admin_id = connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,
                   is_super_admin,school_id)
                   VALUES('cms_other','Other CMS Admin','cms-other@example.test',
                   ?, 'school_admin','active',0,?)""", (generate_password_hash('cms-other-password'), self.school_b)
            ).lastrowid
            connection.execute(
                """INSERT INTO school_memberships(user_id,school_id,role,status,is_primary)
                   VALUES(?,?,'school_admin','active',1)""", (self.other_admin_id, self.school_b)
            )
            self.website_a = connection.execute(
                """INSERT INTO school_websites(school_id,name,slug,status,owner_user_id)
                   VALUES(1,'CMS School A','cms-school-a','published',?)""",
                (self.admin_id,),
            ).lastrowid
            self.website_b = connection.execute(
                """INSERT INTO school_websites(school_id,name,slug,status,owner_user_id)
                   VALUES(?,'CMS School B','cms-school-b-site','published',?)""",
                (self.school_b, self.other_admin_id),
            ).lastrowid
            connection.commit()
        finally:
            connection.close()

    def tearDown(self):
        connection = portal.get_db_connection()
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            for table in ("school_website_cms_menu_items","school_website_cms_menus",
                          "school_website_cms_revisions","school_website_cms_approvals",
                          "school_website_cms_editors","school_website_cms_media",
                          "school_website_cms_blocks","school_website_cms_content"):
                connection.execute("DELETE FROM " + table)
            connection.execute("DELETE FROM school_website_pages WHERE website_id IN (?,?)",
                               (self.website_a, self.website_b))
            connection.execute("DELETE FROM school_website_domains WHERE website_id IN (?,?)",
                               (self.website_a, self.website_b))
            connection.execute("DELETE FROM school_websites WHERE id IN (?,?)",
                               (self.website_a, self.website_b))
            connection.execute("DELETE FROM schools WHERE id=?", (self.school_b,))
            connection.commit()
            for website_id in (self.website_a, self.website_b):
                shutil.rmtree(portal.INSTANCE_DIR / "school_website_media" / "1" / str(website_id),
                              ignore_errors=True)
                shutil.rmtree(portal.INSTANCE_DIR / "school_website_media" / str(self.school_b) / str(website_id),
                              ignore_errors=True)
        finally:
            connection.close()

    def login_admin(self):
        return self.login_as("cms_admin", "cms-admin-password")

    def test_teacher_cannot_publish_cms_content(self):
        self.login_as("teacher_demo", "test-teacher-password")
        response = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content/1/publish",
            json={},
        )
        self.assertEqual(response.status_code, 403)

    def test_other_school_cannot_list_another_tenant_content(self):
        self.login_as("cms_other", "cms-other-password")
        response = self.client.get(
            f"/api/school-websites/{self.website_a}/cms/content"
        )
        self.assertEqual(response.status_code, 404)

    def test_revision_restore_restores_content_as_draft(self):
        self.login_admin()
        created = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content",
            json={"content_type": "article", "title": "Original title",
                  "slug": "original-title", "body": "Original body"},
        )
        self.assertEqual(created.status_code, 201)
        content_id = created.get_json()["content"]["id"]
        updated = self.client.patch(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}",
            json={"title": "Changed title", "slug": "changed-title", "body": "Changed body"},
        )
        self.assertEqual(updated.status_code, 200)
        revisions = self.client.get(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}/revisions"
        )
        self.assertEqual(revisions.status_code, 200)
        revision_id = revisions.get_json()["revisions"][0]["id"]
        restored = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}/restore/{revision_id}"
        )
        self.assertEqual(restored.status_code, 200)
        listed = self.client.get(
            f"/api/school-websites/{self.website_a}/cms/content"
        ).get_json()["contents"]
        restored_item = next(item for item in listed if item["id"] == content_id)
        self.assertEqual(restored_item["title"], "Original title")
        self.assertEqual(restored_item["body"], "Original body")
        self.assertEqual(restored_item["state"], "draft")

    def test_review_then_publish_is_required_for_public_visibility(self):
        self.login_admin()
        created = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content",
            json={"content_type": "announcement", "title": "School notice",
                  "slug": "school-notice", "body": "Public notice body"},
        )
        content_id = created.get_json()["content"]["id"]
        submitted = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}/submit"
        )
        self.assertEqual(submitted.status_code, 200)
        public_before = self.client.get(
            "/school-sites/cms-school-a/content/announcement/school-notice"
        )
        self.assertEqual(public_before.status_code, 404)
        approved = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}/approve",
            json={"decision": "approved"},
        )
        self.assertEqual(approved.status_code, 200)
        published = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/content/{content_id}/publish",
            json={},
        )
        self.assertEqual(published.status_code, 200)
        public_after = self.client.get(
            "/school-sites/cms-school-a/content/announcement/school-notice"
        )
        self.assertEqual(public_after.status_code, 200)
        public_content = public_after.get_json()["content"]
        self.assertEqual(public_content["body"], "Public notice body")
        self.assertNotIn("school_id", public_content)
        self.assertNotIn("owner_user_id", public_content)

    def test_editor_cannot_expose_media_publicly_without_publish_permission(self):
        connection = portal.get_db_connection()
        try:
            teacher_id = connection.execute(
                "SELECT id FROM users WHERE username='teacher_demo'"
            ).fetchone()["id"]
            connection.execute(
                """INSERT INTO school_website_cms_editors
                   (school_id,website_id,user_id,can_edit,can_review)
                   VALUES(1,?,?,1,0)""", (self.website_a, teacher_id)
            )
            connection.commit()
        finally:
            connection.close()
        self.login_as("teacher_demo", "test-teacher-password")
        response = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/media",
            data={"file": (io.BytesIO(b"%PDF-1.4\\nprivate test"), "notice.pdf"),
                  "is_public": "true"},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 403)

    def test_private_media_requires_authenticated_tenant_download(self):
        self.login_admin()
        uploaded = self.client.post(
            f"/api/school-websites/{self.website_a}/cms/media",
            data={"file": (io.BytesIO(b"%PDF-1.4\\nprivate test"), "private-notice.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)
        media_id = uploaded.get_json()["media_id"]
        public_response = self.client.get(
            f"/school-sites/cms-school-a/media/{media_id}"
        )
        self.assertEqual(public_response.status_code, 404)
        private_response = self.client.get(
            f"/api/school-websites/{self.website_a}/cms/media/{media_id}"
        )
        self.assertEqual(private_response.status_code, 200)
        private_response.close()


if __name__ == "__main__":
    unittest.main()
