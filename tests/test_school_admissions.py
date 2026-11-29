"""End-to-end admissions and engagement lifecycle regression tests."""
import io
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from werkzeug.security import generate_password_hash

from test_app import PortalTestSupport
import app as portal


class SchoolAdmissionsLifecycleTests(PortalTestSupport, unittest.TestCase):
    def setUp(self):
        super().setUp()
        connection = portal.get_db_connection()
        try:
            connection.execute(
                "UPDATE schools SET status='active',lifecycle_status='active' WHERE id=1"
            )
            self.admissions_user = connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,
                   is_super_admin,school_id)
                   VALUES('admissions_demo','Admissions Officer','admissions@example.test',
                   ?,'admissions_officer','active',0,1)""",
                (generate_password_hash("test-admissions-password"),),
            ).lastrowid
            connection.execute(
                """INSERT INTO school_memberships(user_id,school_id,role,status,is_primary)
                   VALUES(?,1,'admissions_officer','active',1)""",
                (self.admissions_user,),
            )
            self.school_b = connection.execute(
                """INSERT INTO schools(name,slug,status,lifecycle_status)
                   VALUES('Second School','second-school','active','active')"""
            ).lastrowid
            self.other_user = connection.execute(
                """INSERT INTO users(username,full_name,email,password_hash,role,status,
                   is_super_admin,school_id)
                   VALUES('second_registrar','Second Registrar','second@example.test',
                   ?,'registrar','active',0,?)""",
                (generate_password_hash("test-second-password"), self.school_b),
            ).lastrowid
            connection.execute(
                """INSERT INTO school_memberships(user_id,school_id,role,status,is_primary)
                   VALUES(?,?,'registrar','active',1)""",
                (self.other_user, self.school_b),
            )
            self.website_a = connection.execute(
                """INSERT INTO school_websites(school_id,name,slug,status,owner_user_id)
                   VALUES(1,'Admissions School','admissions-school','published',?)""",
                (self.admissions_user,),
            ).lastrowid
            self.website_b = connection.execute(
                """INSERT INTO school_websites(school_id,name,slug,status,owner_user_id)
                   VALUES(?,'Second School Website','second-school-site','published',?)""",
                (self.school_b, self.other_user),
            ).lastrowid
            connection.commit()
        finally:
            connection.close()

    def tearDown(self):
        connection = portal.get_db_connection()
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            for table in (
                "school_admissions_documents", "school_admissions_applications",
                "school_admissions_engagement", "school_admissions_config",
                "school_admissions_rate_events", "school_admissions_audit",
            ):
                connection.execute("DELETE FROM " + table)
            connection.execute(
                "DELETE FROM school_website_cms_content WHERE website_id IN (?,?)",
                (self.website_a, self.website_b),
            )
            connection.execute(
                "DELETE FROM school_website_pages WHERE website_id IN (?,?)",
                (self.website_a, self.website_b),
            )
            connection.execute(
                "DELETE FROM school_website_domains WHERE website_id IN (?,?)",
                (self.website_a, self.website_b),
            )
            connection.execute(
                "DELETE FROM school_websites WHERE id IN (?,?)",
                (self.website_a, self.website_b),
            )
            connection.execute("DELETE FROM schools WHERE id=?", (self.school_b,))
            connection.commit()
            for school_id, website_id in ((1, self.website_a), (self.school_b, self.website_b)):
                shutil.rmtree(
                    portal.INSTANCE_DIR / "private_admissions_documents"
                    / str(school_id) / str(website_id),
                    ignore_errors=True,
                )
        finally:
            connection.close()

    @staticmethod
    def period():
        now = datetime.now(timezone.utc)
        return {
            "enabled": True,
            "opens_at": (now - timedelta(days=1)).isoformat(),
            "closes_at": (now + timedelta(days=30)).isoformat(),
            "fields": [
                {"key": "full_name", "label": "Applicant name", "type": "text", "required": True},
                {"key": "email", "label": "Email", "type": "email", "required": True},
                {"key": "phone", "label": "Phone", "type": "tel", "required": False},
                {"key": "grade_applying", "label": "Grade", "type": "text", "required": True},
                {"key": "academic_year", "label": "Academic year", "type": "text", "required": True},
                {"key": "guardian_name", "label": "Guardian", "type": "text", "required": True},
            ],
            "consent_text": "I agree to the school's applicant data processing notice.",
            "retention_days": 365,
        }

    def login_admissions(self):
        self.login_as("admissions_demo", "test-admissions-password")

    def configure(self, website_id=None, config=None):
        self.login_admissions()
        response = self.client.put(
            f"/api/school-websites/{website_id or self.website_a}/admissions/config",
            json=config or self.period(),
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.client.post("/logout")

    def submit_payload(self, email="applicant@example.test"):
        return {
            "consent": True,
            "answers": {
                "full_name": "Jane Applicant",
                "email": email,
                "phone": "+231770000000",
                "grade_applying": "Grade 7",
                "academic_year": "2027-2028",
                "guardian_name": "Alex Guardian",
            },
        }

    def test_complete_application_lifecycle_with_private_document_and_decision(self):
        self.configure()
        public_page = self.client.get(
            "/school-sites/admissions-school/admissions/apply"
        )
        self.assertEqual(public_page.status_code, 200)
        self.assertIn(b"Applicant name", public_page.data)
        self.assertIn(b"Submit application", public_page.data)
        public_config = self.client.get(
            "/school-sites/admissions-school/admissions/config"
        )
        self.assertEqual(public_config.status_code, 200)
        self.assertTrue(public_config.get_json()["open"])
        self.assertEqual(
            public_config.get_json()["fields"][-1]["key"], "guardian_name"
        )

        submitted = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload(),
        )
        self.assertEqual(submitted.status_code, 201, submitted.get_data(as_text=True))
        receipt = submitted.get_json()
        self.assertTrue(receipt["reference"].startswith("ADM-"))
        self.assertTrue(receipt["tracking_token"])

        uploaded = self.client.post(
            f"/school-sites/admissions-school/admissions/applications/{receipt['reference']}/documents",
            data={
                "tracking_token": receipt["tracking_token"],
                "file": (io.BytesIO(b"%PDF-1.7\\nprivate transcript"), "transcript.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.get_data(as_text=True))

        tracked = self.client.post(
            "/school-sites/admissions-school/admissions/track",
            json={"reference": receipt["reference"],
                  "tracking_token": receipt["tracking_token"]},
        )
        self.assertEqual(tracked.status_code, 200)
        self.assertEqual(tracked.get_json()["state"], "submitted")
        self.assertEqual(tracked.get_json()["documents_received"], 1)
        self.assertNotIn("email", tracked.get_json())
        self.assertNotIn("applicant_name", tracked.get_json())

        self.login_admissions()
        listed = self.client.get(
            f"/api/school-websites/{self.website_a}/admissions/applications"
        )
        self.assertEqual(listed.status_code, 200)
        application = listed.get_json()["applications"][0]
        self.assertEqual(application["email"], "applicant@example.test")
        self.assertEqual(application["assigned_to"], self.admissions_user)

        detail = self.client.get(
            f"/api/school-websites/{self.website_a}/admissions/applications/{application['id']}"
        )
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["application"]["answers"]["guardian_name"], "Alex Guardian")
        self.assertNotIn("tracking_token_hash", detail.get_json()["application"])
        document_id = detail.get_json()["application"]["documents"][0]["id"]

        downloaded = self.client.get(
            f"/api/school-websites/{self.website_a}/admissions/applications/{application['id']}/documents/{document_id}"
        )
        self.assertEqual(downloaded.status_code, 200)
        self.assertIn(b"private transcript", downloaded.data)
        downloaded.close()

        decision = self.client.patch(
            f"/api/school-websites/{self.website_a}/admissions/applications/{application['id']}/decision",
            json={"state": "accepted", "reason": "Admission approved."},
        )
        self.assertEqual(decision.status_code, 200)
        final_decision_change = self.client.patch(
            f"/api/school-websites/{self.website_a}/admissions/applications/{application['id']}/decision",
            json={"state": "rejected", "reason": "Attempted conflicting final decision."},
        )
        self.assertEqual(final_decision_change.status_code, 409)
        self.client.post("/logout")

        final_tracking = self.client.post(
            "/school-sites/admissions-school/admissions/track",
            json={"reference": receipt["reference"],
                  "tracking_token": receipt["tracking_token"]},
        )
        self.assertEqual(final_tracking.get_json()["state"], "accepted")
        self.assertEqual(final_tracking.get_json()["decision_reason"], "Admission approved.")

        connection = portal.get_db_connection()
        try:
            document = connection.execute(
                "SELECT stored_name FROM school_admissions_documents WHERE application_id=?",
                (application["id"],),
            ).fetchone()
            document_path = (
                portal.INSTANCE_DIR / "private_admissions_documents" / "1"
                / str(self.website_a) / document["stored_name"]
            )
            connection.execute(
                "UPDATE school_admissions_applications SET retention_expires_at=? WHERE id=?",
                ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), application["id"]),
            )
            connection.commit()
        finally:
            connection.close()
        self.login_admissions()
        purged = self.client.post(
            f"/api/school-websites/{self.website_a}/admissions/retention/purge"
        )
        self.assertEqual(purged.status_code, 200)
        self.assertEqual(purged.get_json()["applications_removed"], 1)
        self.assertFalse(document_path.exists())

    def test_applicant_can_withdraw_using_private_tracking_token(self):
        self.configure()
        submitted = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload("withdraw@example.test"),
        ).get_json()
        response = self.client.post(
            "/school-sites/admissions-school/admissions/withdraw",
            json={"reference": submitted["reference"],
                  "tracking_token": submitted["tracking_token"]},
        )
        self.assertEqual(response.status_code, 200)
        tracked = self.client.post(
            "/school-sites/admissions-school/admissions/track",
            json={"reference": submitted["reference"],
                  "tracking_token": submitted["tracking_token"]},
        )
        self.assertEqual(tracked.get_json()["state"], "withdrawn")

    def test_school_tenant_isolation_for_application_records_and_admin_access(self):
        self.configure()
        submitted = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload("private@applicant.test"),
        )
        self.assertEqual(submitted.status_code, 201)
        self.login_as("second_registrar", "test-second-password")
        denied = self.client.get(
            f"/api/school-websites/{self.website_a}/admissions/applications"
        )
        self.assertEqual(denied.status_code, 404)
        other_site = self.client.get(
            f"/api/school-websites/{self.website_b}/admissions/applications"
        )
        self.assertEqual(other_site.status_code, 200)
        self.assertEqual(other_site.get_json()["applications"], [])
        self.assertEqual(
            self.client.get(
                f"/api/school-websites/{self.website_b}/admissions/config"
            ).status_code, 200
        )
        connection = portal.get_db_connection()
        try:
            row = connection.execute(
                "SELECT school_id,website_id FROM school_admissions_applications WHERE reference=?",
                (submitted.get_json()["reference"],),
            ).fetchone()
            self.assertEqual(row["school_id"], 1)
            self.assertEqual(row["website_id"], self.website_a)
        finally:
            connection.close()

    def test_school_can_configure_multiple_academic_year_periods(self):
        config = self.period()
        now = datetime.now(timezone.utc)
        config["periods"] = [
            {
                "label": "Previous intake", "academic_year": "2026-2027",
                "opens_at": (now - timedelta(days=90)).isoformat(),
                "closes_at": (now - timedelta(days=60)).isoformat(),
                "enabled": True,
            },
            {
                "label": "Next academic year", "academic_year": "2027-2028",
                "opens_at": (now - timedelta(days=1)).isoformat(),
                "closes_at": (now + timedelta(days=30)).isoformat(),
                "enabled": True,
            },
        ]
        self.configure(config=config)
        public = self.client.get(
            "/school-sites/admissions-school/admissions/config"
        ).get_json()
        self.assertTrue(public["open"])
        self.assertEqual(len(public["periods"]), 2)

        wrong_year = self.submit_payload("wrong-year@example.test")
        wrong_year["answers"]["academic_year"] = "2026-2027"
        rejected = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=wrong_year,
        )
        self.assertEqual(rejected.status_code, 400)

        correct_year = self.submit_payload("correct-year@example.test")
        accepted = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=correct_year,
        )
        self.assertEqual(accepted.status_code, 201)

    def test_period_validation_consent_and_spam_controls(self):
        self.configure()
        no_consent = self.submit_payload()
        no_consent["consent"] = False
        response = self.client.post(
            "/school-sites/admissions-school/admissions/applications", json=no_consent
        )
        self.assertEqual(response.status_code, 400)

        for index in range(5):
            response = self.client.post(
                "/school-sites/admissions-school/admissions/applications",
                json=self.submit_payload(f"applicant{index}@example.test"),
            )
            self.assertEqual(response.status_code, 201)
        limited = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload("sixth@example.test"),
        )
        self.assertEqual(limited.status_code, 429)

        closed = self.period()
        closed["opens_at"] = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        closed["closes_at"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        self.configure(config=closed)
        response = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload("closed@example.test"),
        )
        self.assertEqual(response.status_code, 403)

    def test_honeypot_inquiry_contact_and_event_registration(self):
        self.configure()
        fake = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json={**self.submit_payload(), "website_url": "spam.example"},
        )
        self.assertEqual(fake.status_code, 202)

        inquiry = self.client.post(
            "/school-sites/admissions-school/inquiries",
            json={"name": "Parent", "email": "parent@example.test",
                  "message": "Please tell me about your school.", "consent": True},
        )
        self.assertEqual(inquiry.status_code, 202)
        contact = self.client.post(
            "/school-sites/admissions-school/contact-requests",
            json={"name": "Visitor", "email": "visitor@example.test",
                  "message": "Please call me.", "consent": True},
        )
        self.assertEqual(contact.status_code, 202)

        connection = portal.get_db_connection()
        try:
            connection.execute(
                """INSERT INTO school_website_cms_content
                   (school_id,website_id,content_type,title,slug,body,state,owner_user_id)
                   VALUES(1,?,'event','Open Day','open-day','Visit our school','published',?)""",
                (self.website_a, self.admissions_user),
            )
            connection.commit()
        finally:
            connection.close()
        event = self.client.post(
            "/school-sites/admissions-school/events/open-day/register",
            json={"name": "Event Guest", "email": "guest@example.test",
                  "phone": "+231770000001", "consent": True},
        )
        self.assertEqual(event.status_code, 201)

        self.login_admissions()
        records = self.client.get(
            f"/api/school-websites/{self.website_a}/admissions/engagement"
        )
        self.assertEqual(records.status_code, 200)
        kinds = {row["kind"] for row in records.get_json()["requests"]}
        self.assertEqual(kinds, {"inquiry", "contact_request", "event_registration"})

    def test_invalid_document_signature_is_rejected(self):
        self.configure()
        submitted = self.client.post(
            "/school-sites/admissions-school/admissions/applications",
            json=self.submit_payload(),
        ).get_json()
        response = self.client.post(
            f"/school-sites/admissions-school/admissions/applications/{submitted['reference']}/documents",
            data={
                "tracking_token": submitted["tracking_token"],
                "file": (io.BytesIO(b"not really a pdf"), "fake.pdf"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
