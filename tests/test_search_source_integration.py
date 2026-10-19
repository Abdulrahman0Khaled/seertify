"""Exercise the real Bun CLI against a local API fixture, without a live portal."""

import tests  # Isolate telemetry before importing monitored application code.
import json
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import search_sources
import web_app


@unittest.skipUnless(shutil.which("bun"), "Bun is required for the portal contract test")
class InstalledSourceContractTests(unittest.TestCase):
    def test_large_json_output_drains_before_freehire_process_exits(self):
        description = "Full job requirements. " * 30000
        fixture = {"public_slug": "large-acme-1", "title": "Engineer", "description": description,
                   "company": "ACME", "enrichment": {}}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"data": [fixture] * 20, "meta": {"total": 20}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict("os.environ", {"FREEHIRE_API_URL": f"http://127.0.0.1:{server.server_port}"}):
                commands = search_sources.build_commands(web_app.ROOT, "freehire", ["Large fixture"],
                    ["Riyadh"], "", "", 20, 1, web_app.parse_search_location, web_app.ISO_TO_COUNTRY_NAME)
                results, errors, _ = search_sources.run_searches(web_app.ROOT, commands)
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 20)
            self.assertTrue(all(result["description"] == description for result in results))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
            with search_sources._CACHE_LOCK:
                search_sources._CACHE.clear()

    def test_real_freehire_cli_transmits_roles_filters_and_fetches_full_detail(self):
        calls = []
        fixture = {"public_slug": "python-acme-1", "title": "Python Engineer", "company": "ACME",
                   "location": "Riyadh, Saudi Arabia", "url": "https://example.com/jobs/1",
                   "description": "Python APIs. English required.", "skills": ["python"], "regions": [],
                   "countries": ["SA"], "cities": ["Riyadh"], "posted_at": "2026-10-14",
                   "enrichment": {}, "work_mode": "onsite"}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = urlsplit(self.path)
                calls.append((path.path, parse_qs(path.query)))
                data = [fixture] if path.path.endswith("/search") else fixture
                body = json.dumps({"data": data, "meta": {"total": 1}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict("os.environ", {"FREEHIRE_API_URL": f"http://127.0.0.1:{server.server_port}"}):
                with search_sources._CACHE_LOCK:
                    search_sources._CACHE.clear()
                commands = search_sources.build_commands(web_app.ROOT, "freehire", ["Python Engineer", "DevOps Engineer"],
                    ["Riyadh"], "onsite", "senior", 10, 2, web_app.parse_search_location, web_app.ISO_TO_COUNTRY_NAME)
                results, errors, hits = search_sources.run_searches(web_app.ROOT, commands)
                self.assertEqual(errors, [])
                self.assertEqual(len(results), 2)
                self.assertEqual(hits, 0)
                queries = [parameters for path, parameters in calls if path.endswith("/search")]
                self.assertEqual({q["q"][0] for q in queries}, {"Python Engineer", "DevOps Engineer"})
                for query in queries:
                    self.assertEqual(query["cities"], ["Riyadh"])
                    self.assertEqual(query["countries"], ["SA"])
                    self.assertEqual(query["offset"], ["10"])
                    self.assertEqual(query["seniority"], ["senior"])
                    self.assertEqual(query["work_mode"], ["onsite"])
                _, _, hits = search_sources.run_searches(web_app.ROOT, commands)
                self.assertEqual(hits, 2)
                detail = search_sources.run_detail(web_app.ROOT, "freehire", "python-acme-1")
                self.assertIn("English required", detail["description"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
            with search_sources._CACHE_LOCK:
                search_sources._CACHE.clear()

    def test_detail_rejects_arbitrary_url_and_option_prefix(self):
        for identity in ("https://127.0.0.1/admin", "../private", "--help"):
            with self.assertRaises(ValueError):
                search_sources.run_detail(web_app.ROOT, "freehire", identity)


if __name__ == "__main__":
    unittest.main()
