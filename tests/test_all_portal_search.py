"""Search the default union through the endpoint without contacting job boards."""

import tests  # Isolate telemetry before importing monitored application code.
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app


class AllPortalSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.user = {"id": "all-sources", "email": "search@example.com", "name": "Search"}
        for mock in (
            patch.object(web_app, "USER_SPACES", Path(self.tmp.name)),
            patch.object(web_app, "MARKET_DB", Path(self.tmp.name) / "market.sqlite3"),
            patch.object(web_app, "get_current_user", return_value=self.user),
            patch.object(web_app, "_job_archive", **{"return_value.search_flags.return_value": {}}),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.client = web_app.app.test_client()
        self.options = {"queries": ["Python Engineer"], "locations": ["Riyadh"], "use_ai": False}

    def job(self, portal, **values):
        return {"id": "same-id", "title": "Python Engineer", "company": "Acme",
                "location": "Riyadh, Saudi Arabia", "portal": portal, **values}

    def test_default_search_starts_all_sources_concurrently_and_keeps_source_identity(self):
        barrier = threading.Barrier(len(web_app.SEARCH_PORTALS))

        def source(portal, queries, locations, remote, seniority, limit, page):
            self.assertEqual(queries, ["Python Engineer"])
            self.assertEqual(locations, ["Riyadh"])
            barrier.wait(timeout=5)
            return [self.job(portal)], [], 1, 1

        with patch.object(web_app, "_search_portal", side_effect=source):
            response = self.client.post("/api/search", json=self.options)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["portal"], "all")
        jobs = response.json["results"]
        self.assertEqual({job["portal"] for job in jobs}, set(web_app.SEARCH_PORTALS))
        self.assertEqual(len({job["bookmark_id"] for job in jobs}), len(web_app.SEARCH_PORTALS))
        self.assertEqual(response.json["meta"]["source_calls"], len(web_app.SEARCH_PORTALS))
        self.assertEqual(response.json["meta"]["source_cache_hits"], len(web_app.SEARCH_PORTALS))

    def test_all_deduplicates_shared_urls_and_preserves_location_filter(self):
        def source(portal, *args):
            return [self.job(portal, url="https://example.com/shared"),
                    self.job(portal, id="outside", url="https://example.com/outside", location="London, UK")], [], 0, 1

        with patch.object(web_app, "_search_portal", side_effect=source):
            response = self.client.post("/api/search", json={**self.options, "portal": "all"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["results"]), 1)
        self.assertEqual(response.json["results"][0]["portal"], "tanqeeb")
        self.assertEqual(response.json["meta"]["locations_used"], ["Riyadh"])

    def test_all_survives_source_failure_and_reports_total_failure(self):
        def source(portal, *args):
            if portal == "linkedin":
                return [self.job(portal)], [], 0, 1
            raise RuntimeError("private internal details")

        with patch.object(web_app, "_search_portal", side_effect=source):
            response = self.client.post("/api/search", json=self.options)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json["results"]), 1)
        warnings = response.json["meta"]["warnings"]
        self.assertEqual({warning["portal"] for warning in warnings}, set(web_app.SEARCH_PORTALS) - {"linkedin"})
        self.assertNotIn("private internal details", response.get_data(as_text=True))
        with patch.object(web_app, "_search_portal", side_effect=RuntimeError):
            response = self.client.post("/api/search", json=self.options)
        self.assertEqual(response.status_code, 503)

    def test_selecting_one_portal_only_calls_that_adapter(self):
        with patch.object(web_app, "build_commands", return_value=[("Python Engineer", ["fixture"])]) as build, \
             patch.object(web_app, "run_searches", return_value=([self.job("wrong")], [], 0)) as run, \
             patch.object(web_app, "_search_all_portals") as all_sources:
            response = self.client.post("/api/search", json={**self.options, "portal": "linkedin"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(build.call_args.args[1], "linkedin")
        run.assert_called_once()
        all_sources.assert_not_called()
        self.assertEqual(response.json["results"][0]["portal"], "linkedin")

    def test_saudi_alias_still_targets_one_source(self):
        with patch.object(web_app, "build_commands", return_value=[]) as build, \
             patch.object(web_app, "run_searches", return_value=([], [], 0)):
            response = self.client.post("/api/search", json={**self.options, "portal": "linkedin_sa"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(build.call_args.args[1], "linkedin")
        self.assertEqual(build.call_args.args[3], ["Riyadh"])


if __name__ == "__main__":
    unittest.main()
