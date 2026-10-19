"""Public tracker contract and stale-browser protection with synthetic users."""

import tests  # Isolate telemetry before importing monitored application code.

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app


class TrackerEndpointTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.user = {"id": "tracker-test", "name": "Candidate", "email": "candidate@example.com"}
        for patcher in (patch.object(web_app, "USER_SPACES", self.root),
                        patch.object(web_app, "get_current_user", return_value=self.user)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = web_app.app.test_client()

    def add(self, role="Engineer"):
        response = self.client.post("/api/tracker", json={"company": "Example", "role": role})
        self.assertEqual(response.status_code, 200)

    def test_browser_conflict_rejects_shifted_index_and_then_accepts_fresh_revision(self):
        for role in ("A", "B", "C"):
            self.add(role)
        snapshot = self.client.get("/api/tracker")
        self.assertEqual(snapshot.headers["ETag"], '"' + snapshot.json["revision"] + '"')
        self.assertEqual(snapshot.headers["Cache-Control"], "no-store")
        headers = {"If-Match": snapshot.headers["ETag"]}
        self.assertEqual(self.client.delete("/api/tracker/0", headers=headers).status_code, 200)
        response = self.client.put("/api/tracker/1", headers=headers, json={"status": "hired"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["code"], "TRACKER_CHANGED")
        response = self.client.delete("/api/tracker/1", headers=headers)
        self.assertEqual(response.status_code, 409)
        fresh = self.client.get("/api/tracker")
        self.assertEqual([row["role"] for row in fresh.json["applications"]], ["B", "C"])
        response = self.client.put("/api/tracker/0", headers={"If-Match": fresh.headers["ETag"]},
                                   json={"status": "interview"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["application"]["role"], "B")

    def test_legacy_client_updates_remain_compatible(self):
        self.add()
        response = self.client.put("/api/tracker/0", json={"status": "interview"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["application"]["status"], "interview")
        self.assertEqual(self.client.delete("/api/tracker/0").status_code, 200)

    def test_bad_json_shapes_return_400_and_leave_tracker_unchanged(self):
        self.add()
        original = self.client.get("/api/tracker").json["revision"]
        for value in ([], "text", {"company": ["Example"], "role": "Engineer"}, {"status": []}):
            with self.subTest(value=value):
                self.assertEqual(self.client.post("/api/tracker", json=value).status_code, 400)
                self.assertEqual(self.client.put("/api/tracker/0", json=value).status_code, 400)
        self.assertEqual(self.client.get("/api/tracker").json["revision"], original)

    def test_corrupt_tracker_returns_actionable_error_without_overwriting(self):
        self.add()
        path = self.root / self.user["id"] / "job_search_tracker.csv"
        corrupt = b"company,role\nExample,Engineer,extra\n"
        path.write_bytes(corrupt)
        response = self.client.get("/api/tracker")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["code"], "TRACKER_UNAVAILABLE")
        self.assertEqual(self.client.post("/api/tracker", json={"company": "B", "role": "C"}).status_code, 500)
        self.assertEqual(path.read_bytes(), corrupt)


if __name__ == "__main__":
    unittest.main()
