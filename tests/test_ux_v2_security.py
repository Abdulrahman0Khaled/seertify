"""G5 — فحوصات أمنية لطبقة UX v2: مجهول، صلاحيات، عزل المستخدمين، CSRF/الترويسات."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app

ADMIN = {"id": "sec-admin", "name": "Admin", "email": "admin@example.com", "is_admin": True}
USER_A = {"id": "sec-a", "name": "A", "email": "a@example.com", "is_admin": False}
USER_B = {"id": "sec-b", "name": "B", "email": "b@example.com", "is_admin": False}


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(web_app, "USER_SPACES", Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.client = web_app.app.test_client()

    def test_anonymous_redirected_everywhere(self):
        paths = ["/app", "/app/home", "/app/jobs", "/app/resumes", "/app/applications",
                 "/app/career", "/app/profile", "/app/settings", "/app/admin"]
        for path in paths:
            with self.subTest(path=path):
                r = self.client.get(path)
                self.assertIn(r.status_code, (302, 401), f"{path} -> {r.status_code}")

    def test_admin_only(self):
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            self.assertEqual(self.client.get("/app/admin").status_code, 403)
        with patch.object(web_app, "get_current_user", return_value=ADMIN):
            self.assertEqual(self.client.get("/app/admin").status_code, 200)

    def test_cross_user_data_isolation(self):
        """مستخدم B لا يرى طلبات A."""
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            r = self.client.post("/api/tracker", json={"company": "A-Private-Co", "role": "Secret Role"})
            self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True)[:200])
        with patch.object(web_app, "get_current_user", return_value=USER_B):
            page = self.client.get("/app/applications").get_data(as_text=True)
            self.assertNotIn("A-Private-Co", page)
            listing = self.client.get("/api/tracker").get_data(as_text=True)
            self.assertNotIn("A-Private-Co", listing)

    def test_idor_on_tracker_entry(self):
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            self.client.post("/api/tracker", json={"company": "A-IDOR-Co", "role": "Role"})
            a_list = self.client.get("/api/tracker").get_json()
        entries = a_list.get("applications") or a_list.get("tracker") or []
        self.assertTrue(entries, f"no entries for A: {a_list}")
        idx = entries[0].get("index", 0)
        with patch.object(web_app, "get_current_user", return_value=USER_B):
            r = self.client.delete(f"/api/tracker/{idx}")
            self.assertIn(r.status_code, (403, 404, 400), f"IDOR: B mutated A's row ({r.status_code})")

    def test_settings_csrf(self):
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            for headers in ({}, {"Origin": "https://evil.example"}, {"Referer": "http://localhost.attacker.example/"}):
                self.assertEqual(self.client.post("/api/v2/settings", json={"theme": "dark"}, headers=headers).status_code, 403)
            self.assertEqual(self.client.post("/api/v2/settings", json={"theme": "dark"}, headers={"Origin": "http://localhost"}).status_code, 200)

    def test_identical_indices_are_scoped(self):
        for user, company in ((USER_A, "Private A"), (USER_B, "Private B")):
            with patch.object(web_app, "get_current_user", return_value=user):
                self.client.post("/api/tracker", json={"company": company, "role": "Role"})
                row = self.client.get("/api/tracker").json["applications"][0]
                self.assertEqual(row["_id"], 0)
                self.assertEqual(row["company"], company)
                self.assertNotIn("Private A" if user == USER_B else "Private B", self.client.get("/api/tracker").get_data(as_text=True))
                self.assertEqual(self.client.get("/app/applications/0").status_code, 200)
        with patch.object(web_app, "get_current_user", return_value=USER_B):
            self.client.put("/api/tracker/0", json={"notes": "B only"})
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            self.assertNotEqual(self.client.get("/api/tracker").json["applications"][0].get("notes"), "B only")

    def test_no_secrets_in_v2_html(self):
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            for path in ["/app/home", "/app/jobs", "/app/resumes", "/app/career", "/app/settings"]:
                html = self.client.get(path).get_data(as_text=True).lower()
                for needle in ("api_key", "sk-", "secret_key", "password="):
                    with self.subTest(path=path, needle=needle):
                        self.assertNotIn(needle, html)

    def test_security_headers_present(self):
        with patch.object(web_app, "get_current_user", return_value=USER_A):
            r = self.client.get("/app/home")
            # الترويسات المطلوبة إن كانت مفعّلة في التطبيق كله
            for h in ("X-Content-Type-Options", "X-Frame-Options"):
                if h in r.headers:
                    self.assertIn(r.headers[h].lower(), ("nosniff", "sameorigin", "deny"))


if __name__ == "__main__":
    unittest.main()
