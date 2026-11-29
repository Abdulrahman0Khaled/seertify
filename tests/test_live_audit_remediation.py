"""Regressions reproduced by the November 4 live user audit."""
import tests
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from career_roadmap import CareerIntelligenceStore
from operational_events import search_recovery
from search_sources import cli_failure


class LiveAuditRemediationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.user = {"id": "audit-regression", "name": "Audit Example", "email": "audit@example.test"}
        for guard in (
            patch.object(web_app, "USER_SPACES", self.root / "users"),
            patch.object(web_app, "get_current_user", return_value=self.user),
            patch.object(web_app, "_job_archive", **{"return_value.search_flags.return_value": {}}),
        ):
            guard.start()
            self.addCleanup(guard.stop)
        self.client = web_app.app.test_client()

    def test_completeness_without_roles_does_not_wait_for_market_archive(self):
        text = "Audit Example\nSoftware Engineer\nExperience\nBuilt Python APIs at Example from 2022 to 2026.\nSkills\nPython, SQL\nEducation\nBSc Computer Science\naudit@example.test"
        cv = web_app._cv_library(self.user).add(blob=text.encode(), extension=".txt", text=text,
            parsed={"title": "Software Engineer", "skills": ["python", "sql"]}, filename="audit.txt")
        with patch.object(web_app, "_market_corpus", side_effect=AssertionError("Must not scan market")) as market:
            response = self.client.post("/api/cv/assess", json={"cv_id": cv["id"],
                "job": {"title": "Python Engineer", "description": "Python and Docker required"}})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        self.assertEqual(len(response.json["data"]["dimensions"]), 6)
        self.assertEqual(response.json["data"]["keyword_coverage"]["source"], "target_posting")
        market.assert_not_called()

    def test_no_gap_roadmap_has_persistent_review_step_without_invented_readiness(self):
        store = CareerIntelligenceStore(self.root / "career.sqlite3")
        roadmap = store.generate_and_save_roadmap(self.user["id"], "Engineer", 98, {"gaps": []})
        self.assertEqual(len(roadmap["milestones"]), 1)
        step = roadmap["milestones"][0]
        self.assertEqual(step["category"], "profile_review")
        self.assertEqual(step["readiness_impact"], 0)
        self.assertEqual(step["closes_gap"], "")
        self.assertEqual(roadmap["target_readiness"], 98)
        self.assertEqual(store.get_active_roadmap(self.user["id"])["milestones"][0]["id"], step["id"])
        self.assertTrue(store.update_milestone_status(self.user["id"], step["id"], "completed"))
        self.assertEqual(store.get_active_roadmap(self.user["id"])["milestones"][0]["status"], "completed")
        self.assertTrue(store.update_milestone_status(self.user["id"], step["id"], "todo"))
        self.assertFalse(store.update_milestone_status("other-user", step["id"], "completed"))

    def test_legacy_empty_roadmap_is_replaced_with_a_visible_step(self):
        store = CareerIntelligenceStore(self.root / "career.sqlite3")
        old = store.generate_and_save_roadmap(self.user["id"], "Software Engineer", 20, {"gaps": []})
        with store._connect() as conn:
            conn.execute("DELETE FROM roadmap_milestones WHERE roadmap_id=?", (old["id"],))
        with patch.object(web_app, "_career_store", return_value=store), \
             patch.object(web_app, "_market_corpus", return_value=None):
            response = self.client.get("/api/career/roadmap")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["roadmap"]["milestones"])
        self.assertNotEqual(response.json["roadmap"]["id"], old["id"])

    def test_g3_only_roadmap_addresses_outcome_evidence(self):
        store = CareerIntelligenceStore(self.root / "career.sqlite3")
        roadmap = store.generate_and_save_roadmap(self.user["id"], "Engineer", 50,
            {"gaps": [{"category": "G3", "name": "Python"}]})
        self.assertTrue(roadmap["milestones"])
        self.assertIn("Python", roadmap["milestones"][0]["title_en"])
        self.assertEqual(roadmap["milestones"][0]["closes_gap"], "")

    def test_failed_source_returns_recovery_links_without_fake_results(self):
        for portal in ("bayt", "jobbank"):
            with self.subTest(portal=portal), patch.object(web_app, "_search_portal",
                return_value=([], [{"portal": portal, "code": "SOURCE_FORBIDDEN", "status": 403}], 0, 1)):
                response = self.client.post("/api/search", json={"portal": portal,
                    "queries": ["Software Engineer"], "locations": ["Riyadh"], "use_ai": False})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json["results"], [])
                self.assertEqual(response.json["meta"]["recovery"][0]["portal"], portal)
                self.assertTrue(response.json["meta"]["recovery"][0]["url"].startswith("https://"))

    def test_recovery_links_cannot_be_controlled_by_source_errors(self):
        links = search_recovery([{"portal": "jobbank", "url": "javascript:alert(1)"},
            {"portal": "evil", "url": "https://evil.test"}], ["a&redirect=https://evil.test"])
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0]["url"].startswith("https://jobbank.dk/job/?key="))
        self.assertNotIn("&redirect=", links[0]["url"])

    def test_jobbank_bot_refusal_keeps_403_diagnosis(self):
        failure = cli_failure('{"error":"Jobbank is blocking automated requests with Cloudflare bot protection. Skip this portal or use the WebSearch fallback.","code":"API_ERROR"}')
        self.assertEqual(failure.status, 403)
        self.assertEqual(failure.code, "SOURCE_FORBIDDEN")
        self.assertEqual(cli_failure('{"error":"Request failed: 502"}').status, 502)


if __name__ == "__main__":
    unittest.main()
