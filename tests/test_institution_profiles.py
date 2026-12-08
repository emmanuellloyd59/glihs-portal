"""Regression tests for additive institutional profile management."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SECRET_KEY", "institution-profile-tests-only-secret")
os.environ.setdefault("SESSION_COOKIE_SECURE", "false")

from werkzeug.security import generate_password_hash  # noqa: E402
import app as portal  # noqa: E402
from school_network import initialize_school_network_schema  # noqa: E402
from school_onboarding import initialize_onboarding_schema  # noqa: E402
from identity_memberships import initialize_membership_schema  # noqa: E402
from authorization import initialize_authorization_schema  # noqa: E402
from institution_profiles import initialize_institution_profile_schema  # noqa: E402


class InstitutionProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_database = portal.DATABASE
        portal.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, SESSION_COOKIE_SECURE=False)

    @classmethod
    def tearDownClass(cls):
        portal.DATABASE = cls.original_database

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        portal.DATABASE = Path(self.temp_dir.name) / "institution_profiles.sqlite3"
        portal.initialize_database()
        initialize_school_network_schema(portal.get_db_connection)
        initialize_membership_schema(portal.get_db_connection)
        initialize_authorization_schema(portal.get_db_connection)
        initialize_onboarding_schema(portal.get_db_connection)
        initialize_institution_profile_schema(portal.get_db_connection)
        self.client = portal.app.test_client()
        connection = portal.get_db_connection()
        try:
            connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,is_super_admin,school_id)
                   VALUES ('platform-owner','Platform Owner','owner@example.test',?,'super_admin','active',1,NULL)""",
                (generate_password_hash("platform-owner-test-password"),),
            )
            self.school_a = connection.execute(
                """INSERT INTO schools(name,slug,status,lifecycle_status,country_code,registration_number)
                   VALUES ('Institution A','institution-a','active','active','LR','LR-A-001')"""
            ).lastrowid
            self.school_b = connection.execute(
                """INSERT INTO schools(name,slug,status,lifecycle_status,country_code)
                   VALUES ('Institution B','institution-b','active','active','GH')"""
            ).lastrowid
            admin_id = connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,is_super_admin,school_id)
                   VALUES ('school-admin-a','School Admin A','admin-a@example.test',?,'school_admin','active',0,?)""",
                (generate_password_hash("school-admin-test-password"), self.school_a),
            ).lastrowid
            connection.execute(
                """INSERT INTO school_memberships(user_id,school_id,role,status,is_primary,accepted_at)
                   VALUES (?,?,'school_admin','active',1,CURRENT_TIMESTAMP)""",
                (admin_id, self.school_a),
            )
            connection.commit()
        finally:
            connection.close()

    def tearDown(self):
        portal.DATABASE = self.original_database
        self.temp_dir.cleanup()

    def login_school_admin(self):
        return self.client.post("/login", data={
            "username": "school-admin-a", "password": "school-admin-test-password"
        })

    def login_platform_owner(self):
        with self.client.session_transaction() as session:
            session.clear()
        return self.client.post("/login", data={
            "username": "platform-owner", "password": "platform-owner-test-password"
        })

    def test_profile_administration_page_is_scoped_to_institution_managers(self):
        self.login_school_admin()
        own = self.client.get(f"/school-network/institutions/{self.school_a}/profile")
        self.assertEqual(own.status_code, 200)
        self.assertIn(b"Education profile", own.data)
        self.assertIn(b"Education system", own.data)
        self.assertIn(b"Sensitive identity and ownership edits", own.data)
        self.assertIn(b"pending platform review", own.data)
        foreign = self.client.get(f"/school-network/institutions/{self.school_b}/profile")
        self.assertEqual(foreign.status_code, 404)

    def test_profile_extensions_are_additive_and_versioned(self):
        self.login_school_admin()
        response = self.client.patch(
            f"/api/v1/schools/{self.school_a}/institution-profile",
            json={
                "display_name": "Institution A Public Name",
                "educational_levels": ["Early years", "Primary"],
                "instruction_languages": ["English", "Kpelle"],
                "public_visibility": True,
                "public_fields": ["display_name", "educational_levels", "instruction_languages"],
            },
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json()["data"]["version"], 2)
        public = self.client.get("/api/v1/public/institutions/institution-a")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(public.get_json()["data"]["display_name"], "Institution A Public Name")
        self.assertEqual(public.get_json()["data"]["educational_levels"], ["Early years", "Primary"])
        self.assertNotIn("contact_email", public.get_json()["data"])
        versions = self.client.get(f"/api/v1/schools/{self.school_a}/profile-versions")
        self.assertEqual(versions.status_code, 200)
        self.assertEqual([row["version"] for row in versions.get_json()["data"]], [2, 1])

    def test_legacy_platform_profile_updates_are_versioned(self):
        self.login_platform_owner()
        response = self.client.patch(
            f"/api/v1/schools/{self.school_a}",
            json={"description": "Updated institutional description"},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        versions = self.client.get(f"/api/v1/schools/{self.school_a}/profile-versions")
        self.assertEqual(versions.status_code, 200)
        self.assertEqual([row["version"] for row in versions.get_json()["data"]], [2, 1])

    def test_sensitive_identity_change_requires_platform_review(self):
        self.login_school_admin()
        response = self.client.patch(
            f"/api/v1/schools/{self.school_a}/institution-profile",
            json={"registration_number": "LR-A-UPDATED"},
        )
        self.assertEqual(response.status_code, 202, response.get_data(as_text=True))
        request_id = response.get_json()["data"]["pending_change_request_id"]
        connection = portal.get_db_connection()
        try:
            before = connection.execute(
                "SELECT registration_number FROM schools WHERE id=?", (self.school_a,)
            ).fetchone()["registration_number"]
            self.assertEqual(before, "LR-A-001")
        finally:
            connection.close()

        self.login_platform_owner()
        reviewed = self.client.post(
            f"/api/v1/platform/schools/{self.school_a}/profile-change-requests/{request_id}/review",
            json={"action": "approve", "note": "Verified against institutional records."},
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.get_data(as_text=True))
        connection = portal.get_db_connection()
        try:
            after = connection.execute(
                "SELECT registration_number FROM schools WHERE id=?", (self.school_a,)
            ).fetchone()["registration_number"]
            self.assertEqual(after, "LR-A-UPDATED")
        finally:
            connection.close()

    def test_legacy_school_patch_cannot_bypass_sensitive_change_review(self):
        self.login_school_admin()
        response = self.client.patch(
            f"/api/v1/schools/{self.school_a}",
            json={"registration_number": "BYPASS-ATTEMPT"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"]["code"], "sensitive_change_requires_review")

    def test_school_admin_cannot_read_another_institutions_profile(self):
        self.login_school_admin()
        response = self.client.get(
            f"/api/v1/schools/{self.school_b}/institution-profile"
        )
        self.assertEqual(response.status_code, 404)

    def test_public_profile_is_hidden_until_explicitly_enabled(self):
        response = self.client.get("/api/v1/public/institutions/institution-a")
        self.assertEqual(response.status_code, 404)

    def test_invalid_profile_values_are_rejected(self):
        self.login_school_admin()
        response = self.client.patch(
            f"/api/v1/schools/{self.school_a}/institution-profile",
            json={"public_visibility": "yes"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
