"""Regression drills for the October 19 source and sweep incidents."""
import tests  # Isolate telemetry before importing application code.
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from market_status import last_success_timestamp
from observability import Monitor
from operational_events import source_warning
from source_worker import search_source
from system_watchdog import Watchdog
from portal_http import PortalFailure


class SourceRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.monitor = Monitor(self.root / "events.sqlite3")
        self.addCleanup(lambda: self.monitor._file_handler.close() if self.monitor._file_handler else None)
        self.key_patch = patch.dict("os.environ", {"PORTAL_PROXY_ENABLED": "false"})
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)

    def process(self, warnings):
        process = Mock(pid=424242, returncode=0)
        process.communicate.return_value = (json.dumps({"results": [], "warnings": warnings}).encode(), None)
        process.poll.return_value = 0
        return process

    def test_site_refusal_survives_restart_but_does_not_block_other_portals(self):
        with patch("source_worker.get_monitor", return_value=self.monitor), \
             patch("source_worker.subprocess.Popen", return_value=self.process([{"status": 403}])) as spawn:
            _, warnings, _ = search_source("bayt", ["Engineer"])
            self.assertEqual(warnings[0]["code"], "SOURCE_FORBIDDEN")
            restarted = Monitor(self.monitor.path)
            with patch("source_worker.get_monitor", return_value=restarted):
                _, warnings, _ = search_source("bayt", ["Engineer"])
            self.assertTrue(warnings[0]["circuit_open"])
            self.assertEqual(warnings[0]["status"], 403)
            self.assertGreater(warnings[0]["retry_after"], 0)
            self.assertEqual(spawn.call_count, 1)
            spawn.return_value = self.process([])
            for portal in ("tanqeeb", "jadarat"):
                self.assertEqual(search_source(portal, ["Engineer"]), ([], [], 0))
            self.assertEqual(spawn.call_count, 3)

    def test_successful_probe_clears_the_circuit_and_route_change_is_independent(self):
        with patch("source_worker.get_monitor", return_value=self.monitor), \
             patch("source_worker.subprocess.Popen", return_value=self.process([{"status": 403}])):
            search_source("tanqeeb", ["Engineer"])
        with self.monitor.connection() as con:
            con.execute("UPDATE circuits SET open_until=?", (time.time() - 1,))
        with patch("source_worker.get_monitor", return_value=self.monitor), \
             patch("source_worker.subprocess.Popen", return_value=self.process([])):
            self.assertEqual(search_source("tanqeeb", ["Engineer"]), ([], [], 0))
        with self.monitor.connection() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM circuits").fetchone()[0], 0)
        with patch("source_worker.get_monitor", return_value=self.monitor), \
             patch("source_worker.subprocess.Popen", return_value=self.process([{"status": 403}])):
            search_source("tanqeeb", ["Engineer"])
        with patch.dict("os.environ", {"PORTAL_PROXY_ENABLED": "true", "PORTAL_PROXY_URL": "http://127.0.0.1:40000"}), \
             patch("source_worker.get_monitor", return_value=self.monitor), \
             patch("source_worker.subprocess.Popen", return_value=self.process([])) as spawn:
            self.assertEqual(search_source("tanqeeb", ["Engineer"]), ([], [], 0))
            spawn.assert_called_once()

    def test_direct_adapters_report_site_refusal_without_a_brave_request(self):
        import importlib
        for name in ("tanqeeb", "bayt", "jadarat"):
            with self.subTest(adapter=name):
                module = importlib.import_module(name + "_direct")
                with patch.object(module, "PortalHTTP", side_effect=PortalFailure("SOURCE_FORBIDDEN", 403)) as get:
                    results, warnings, _ = module.search(["accountant", "engineer"])
                self.assertEqual(results, [])
                self.assertEqual(len(warnings), 1)
                self.assertEqual(warnings[0]["provider"], name)
                self.assertEqual(warnings[0]["code"], "SOURCE_FORBIDDEN")
                get.assert_called_once()

    def test_proxy_warning_has_an_actionable_cause_but_public_message_is_generic(self):
        diagnostic = source_warning({"code": "SOURCE_PROXY_UNAVAILABLE", "status": 503,
                                     "provider": "warp_proxy"}, "bayt")
        self.assertEqual(diagnostic["provider"], "warp_proxy")
        self.assertIn("warp-svc", diagnostic["action"])
        public = source_warning(diagnostic, "bayt", public=True)
        self.assertNotIn("action", public)
        self.assertNotIn("Brave", public["message"])

    def run_sweep(self, portals, queries, source_result, cli_result):
        from ops import market_sweep as sweep
        archive = Mock()
        archive.record.side_effect = lambda jobs, **kwargs: len(jobs)
        archive.stats.return_value = {"total_jobs": 10, "requirements": 20}
        with patch.object(sweep, "ROOT", self.root), patch.object(sweep, "get_monitor", return_value=self.monitor), \
             patch.object(sweep, "JobArchive", return_value=archive), patch.object(sweep, "MarketCorpus"), \
             patch.object(sweep, "dynamic_queries", return_value=[]), patch.dict(sweep.FIELDS, {"ai": queries}, clear=True), \
             patch.object(sweep, "search_source", **({"side_effect": source_result} if callable(source_result) else {"return_value": source_result})) as direct, \
             patch.object(sweep.bayt_search, "search_index", side_effect=lambda *args, **kwargs:
                 direct("bayt", *args, **kwargs)), \
             patch.object(sweep.ss, "build_commands", return_value=[]), \
             patch.object(sweep.ss, "run_searches", return_value=cli_result), \
             patch("sys.argv", ["market_sweep", "--fields", "ai", "--portals", portals, "--sleep", "0"]), \
             patch("builtins.print"), patch.object(self.monitor, "heartbeat", wraps=self.monitor.heartbeat) as beat:
            code = sweep.main()
        return code, direct.call_count, beat.call_args_list

    def test_sweep_pauses_only_the_blocked_portal_and_keeps_other_sources(self):
        def direct(portal, *args, **kwargs):
            return ([], [{"status": 403}], 0) if portal == "bayt" else ([{"id": portal, "title": "Engineer"}], [], 0)
        code, calls, _ = self.run_sweep("tanqeeb,bayt,jadarat,freehire,linkedin", ["A", "B"],
            direct, ([{"id": "fixture", "title": "Engineer"}], [], 0))
        report = json.loads((self.root / "runtime/market_sweep_last.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual(calls, 5)
        self.assertEqual(report["state"], "degraded")
        self.assertEqual(report["attempted"], 9)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["failures"], 1)
        self.assertEqual(report["successful"], 8)
        self.assertEqual(report["sources"]["bayt"]["skipped"], 1)
        self.assertEqual(report["sources"]["tanqeeb"]["skipped"], 0)
        self.assertEqual(report["sources"]["jadarat"]["skipped"], 0)
        self.assertEqual(report["sources"]["freehire"]["found"], 2)
        provider = [row for row in self.monitor.incidents()["incidents"] if row["source"] == "bayt"]
        self.assertEqual(len(provider), 1)
        self.assertEqual(provider[0]["status"], 403)

    def test_source_exception_is_silent_for_bayt_and_does_not_stop_sweep(self):
        def direct(portal, *args, **kwargs):
            if portal == "bayt":
                raise RuntimeError("unavailable index")
            return ([{"id": "healthy", "title": "Engineer"}], [], 0)
        code, _, beats = self.run_sweep("bayt,tanqeeb", ["A"], direct, ([], [], 0))
        report = json.loads((self.root / "runtime/market_sweep_last.json").read_text())
        self.assertEqual(code, 0)
        self.assertEqual(report["written"], 1)
        self.assertEqual(report["sources"]["bayt"]["state"], "failed")
        self.assertEqual(report["sources"]["bayt"]["reason"], "RuntimeError")
        self.assertEqual(report["sources"]["tanqeeb"]["state"], "ok")
        self.assertEqual(report["sources"]["tanqeeb"]["found"], 1)
        self.assertEqual(beats[-1].args[1]["sources"], report["sources"])

    def test_sweep_preserves_previous_verified_success_in_first_heartbeat(self):
        report = self.root / "runtime/market_sweep_last.json"
        report.parent.mkdir()
        report.write_text(json.dumps({"state": "degraded", "successful": 1,
            "storage_failures": 0, "ran_at": "2026-10-18T02:00:00+00:00"}))
        previous = last_success_timestamp(json.loads(report.read_text()))
        code, _, beats = self.run_sweep("freehire", ["A"], ([], [], 0),
                                       ([], [{"code": "SOURCE_TIMEOUT"}], 0))
        self.assertEqual(code, 1)
        self.assertEqual(beats[0].args[1]["last_success"], previous)
        self.assertEqual(json.loads(report.read_text())["last_success"], previous)
        incidents = self.monitor.incidents()["incidents"]
        self.assertTrue(any(row["code"] == "SWEEP_FAILED" for row in incidents))
        self.assertFalse(any(row["code"] == "SWEEP_EMPTY" for row in incidents))

    def test_valid_empty_search_does_not_raise_a_sweep_outage(self):
        code, _, _ = self.run_sweep("freehire", ["A"], ([], [], 0), ([], [], 0))
        self.assertEqual(code, 0)
        self.assertEqual(self.monitor.incidents()["incidents"], [])

    def test_watchdog_uses_saved_success_during_first_running_heartbeat(self):
        now = time.time()
        report = self.root / "runtime/market_sweep_last.json"
        report.parent.mkdir()
        report.write_text(json.dumps({"state": "ok", "last_success": now - 3600}))
        self.monitor.heartbeat("market_sweep", {"state": "running", "last_success": 0})
        watchdog = Watchdog(self.monitor, self.root / "status.json", clock=lambda: now, direct_send=Mock())
        with patch("system_watchdog.ROOT", self.root):
            watchdog.check_storage_and_work()
        self.assertTrue(watchdog.state["checks"]["market:freshness"]["healthy"])
        self.assertEqual(watchdog.state["checks"]["market:freshness"]["data"]["last_success"], now - 3600)

    def test_failed_or_corrupt_reports_never_establish_freshness(self):
        for report in (None, [], {"state": "failed", "ran_at": "2026-10-19T02:00:00+00:00"},
                       {"state": "running", "ran_at": "2026-10-19T02:00:00+00:00"},
                       {"state": "ok", "storage_failures": 1, "ran_at": "2026-10-19T02:00:00+00:00"},
                       {"state": "ok", "ran_at": "bad-date"}, {"last_success": "invalid"}):
            with self.subTest(report=report):
                self.assertEqual(last_success_timestamp(report), 0)


if __name__ == "__main__":
    unittest.main()
