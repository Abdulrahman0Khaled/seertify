"""Failure drills use isolated storage and mock dependencies, never the live host."""

import tests  # Isolate telemetry before importing monitored application code.
import ast
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import web_app
from cv_extraction_guard import CVExtractionLimit, extract_text
from monitoring_catalog import feature_for
from observability import Monitor
from operational_events import source_warning
from source_worker import search_source
from system_watchdog import ROOT, SERVICES, Watchdog, database_probe, save_private_json
from telegram_alerts import TelegramDeliveryError
import resource_guard
from search_sources import cli_failure


class MonitoringCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.monitor = Monitor(self.root / "monitor/events.sqlite3")
        self.addCleanup(lambda: self.monitor._file_handler.close() if self.monitor._file_handler else None)
        self.now = time.time()
        self.direct = Mock()
        self.watchdog = Watchdog(self.monitor, self.root / "watchdog/status.json", clock=lambda: self.now, direct_send=self.direct)

    def check(self, healthy):
        return self.watchdog.check("test:service", healthy, impact="اختبار محلي", action="راجع الخدمة")

    def services(self):
        return {name: {"ActiveState": "active", "Result": "success", "NRestarts": "0", "MainPID": "1"}
                for name in (*SERVICES, "market-sweep.timer", "market-sweep.service")}


class WatchdogTests(MonitoringCase):
    def test_warp_is_monitored_only_when_the_portal_proxy_is_enabled(self):
        services = self.services()
        services["warp-svc.service"] = {"ActiveState": "inactive"}
        self.watchdog.check_services(services)
        self.assertNotIn("service:warp-svc.service", self.watchdog.state["checks"])
        with patch.dict(os.environ, {"PORTAL_PROXY_ENABLED": "true"}):
            self.watchdog.check_services(services)
            self.watchdog.check_services(services)
            self.assertFalse(self.watchdog.state["checks"]["service:warp-svc.service"]["healthy"])
            services["warp-svc.service"]["ActiveState"] = "active"
            self.watchdog.check_services(services)
            self.watchdog.check_services(services)
            self.assertTrue(self.watchdog.state["checks"]["service:warp-svc.service"]["healthy"])

    def test_fault_is_notified_once_then_recovery_closes_and_notifies_once(self):
        self.check(False)
        self.now += 15
        self.check(False)
        self.assertEqual(self.monitor.incidents()["delivery"]["pending"], 1)
        with self.monitor.connection() as con:
            con.execute("UPDATE alert_outbox SET state='sent'")
        self.check(True)
        self.check(True)
        report = self.monitor.incidents()
        self.assertEqual(report["delivery"]["pending"], 1)
        self.assertEqual(report["delivery"]["sent"], 1)
        self.assertEqual(report["incidents"][0]["state"], "resolved")
        with self.monitor.connection() as con:
            payloads = [json.loads(row[0]) for row in con.execute("SELECT payload FROM alert_outbox ORDER BY id")]
        self.assertTrue(payloads[-1]["recovered"])

    def test_state_survives_restart_without_duplicate_alert(self):
        self.check(False)
        save_private_json(self.watchdog.path, self.watchdog.state)
        second = Watchdog(self.monitor, self.watchdog.path, clock=lambda: self.now + 15)
        second.check("test:service", False, impact="اختبار", action="راجع الخدمة")
        self.assertEqual(self.monitor.incidents()["delivery"]["pending"], 1)
        self.assertEqual(self.watchdog.path.stat().st_mode & 0o777, 0o600)

    def test_stopped_alert_worker_is_reported_directly(self):
        services = self.services()
        services["ai-job-search-alerts.service"]["ActiveState"] = "inactive"
        self.watchdog.check_services(services)
        self.direct.assert_called_once()
        self.assertEqual(self.direct.call_args.args[0]["code"], "service:ai-job-search-alerts.service")
        self.assertTrue(self.monitor.incidents()["incidents"])

    def test_unavailable_event_storage_uses_emergency_transport(self):
        with patch.object(self.monitor, "connection", side_effect=sqlite3.OperationalError("private error")), patch("sys.stderr.write"):
            self.watchdog.check_storage_and_work()
        self.direct.assert_called_once()
        self.assertEqual(self.direct.call_args.args[0]["code"], "storage:observability")
        self.assertNotIn("private error", str(self.direct.call_args))

    def test_emergency_delivery_retries_from_private_state_after_restart(self):
        self.direct.side_effect = TelegramDeliveryError(status=503)
        self.watchdog.check("emergency", False, direct=True, impact="التنبيهات", action="راجع القناة")
        self.assertIn("emergency", self.watchdog.state["emergency_pending"])
        save_private_json(self.watchdog.path, self.watchdog.state)
        retry = Mock()
        second = Watchdog(self.monitor, self.watchdog.path, clock=lambda: self.now, direct_send=retry)
        second.flush_emergencies()
        retry.assert_not_called()
        self.now += 61
        second.flush_emergencies()
        retry.assert_called_once()
        self.assertEqual(second.state["emergency_pending"], {})

    def test_unexpected_systemd_restart_is_detected_even_after_service_recovers(self):
        services = self.services()
        self.watchdog.check_services(services)
        services["ai-job-search.service"]["NRestarts"] = "1"
        self.watchdog.check_services(services)
        self.assertTrue(any(row["code"] == "SERVICE_RESTARTED" for row in self.monitor.incidents()["incidents"]))

    def test_pending_request_deadline_and_delivery_heartbeat_are_checked(self):
        self.monitor.operation_started("request-one", "search", "/api/search", 1)
        self.monitor.heartbeat("owner_alerts")
        self.monitor.heartbeat("market_sweep", {"state": "ok", "last_success": self.now})
        self.now += 130
        self.watchdog.check_storage_and_work()
        self.assertFalse(self.watchdog.state["checks"]["requests:stalled"]["healthy"])
        self.assertFalse(self.watchdog.state["checks"]["delivery:heartbeat"]["healthy"])
        self.assertTrue(self.direct.called)

    def test_short_resource_spike_does_not_immediately_become_an_outage(self):
        params = {"impact": "الذاكرة", "action": "راجع الاستهلاك", "after": 2}
        self.watchdog.check("memory", False, **params)
        self.assertEqual(self.monitor.incidents()["incidents"], [])
        self.watchdog.check("memory", False, **params)
        self.assertEqual(len(self.monitor.incidents()["incidents"]), 1)

    def test_severity_escalation_updates_incident_and_notifies_immediately(self):
        for severity in ("warning", "critical"):
            self.watchdog.check("disk", False, severity=severity, impact="الكتابة", action="افحص المساحة")
        report = self.monitor.incidents()
        self.assertEqual(report["incidents"][0]["severity"], "critical")
        self.assertEqual(report["delivery"]["pending"], 1)

    def test_health_cycle_catches_http_and_database_faults_and_keeps_other_checks(self):
        resources = {"disk_percent": 10, "disk_free_bytes": 5_000_000_000, "inode_percent": 1,
                     "memory_percent": 50, "load_per_core": .1}
        with patch("system_watchdog.ROOT", self.root), patch("system_watchdog.service_snapshot", return_value=self.services()), \
             patch("system_watchdog.http_probe", return_value=(False, {"status": 503})), \
             patch("system_watchdog.resource_snapshot", return_value=resources), \
             patch("system_watchdog.database_probe", return_value=(False, {"reason": "unreadable"})), \
             patch.object(self.watchdog, "check_storage_and_work"):
            self.watchdog.cycle()
            self.now += 15
            self.watchdog.cycle()
        checks = self.watchdog.state["checks"]
        self.assertFalse(checks["http:live"]["healthy"])
        self.assertFalse(checks["database:archive"]["healthy"])
        self.assertTrue(checks["resources:memory_percent"]["healthy"])
        self.assertTrue(self.watchdog.path.exists())

    def test_integrity_probe_is_read_only_and_detects_corruption(self):
        path = self.root / "sample.sqlite3"
        with sqlite3.connect(path) as con:
            con.execute("CREATE TABLE sample (value TEXT)")
            con.execute("INSERT INTO sample VALUES ('preserved')")
        before = path.read_bytes()
        self.assertTrue(database_probe(path)[0])
        self.assertEqual(path.read_bytes(), before)
        path.write_bytes(b"corrupt database")
        self.assertFalse(database_probe(path)[0])
        self.assertFalse(database_probe(self.root / "missing.sqlite3")[0])


class UploadAndCoverageTests(MonitoringCase):
    def setUp(self):
        super().setUp()
        self.user = {"id": "upload-protection", "email": "candidate@example.test", "name": "Candidate"}
        for item in (patch.object(web_app, "USER_SPACES", self.root / "users"),
                     patch.object(web_app, "get_current_user", return_value=self.user),
                     patch.dict(os.environ, {"OBSERVABILITY_DB": str(self.monitor.path), "OPENROUTER_API_KEY": "", "GEMINI_API_KEY": ""})):
            item.start()
            self.addCleanup(item.stop)
        self.client = web_app.app.test_client()

    def test_large_file_is_rejected_without_parse_or_changes_and_app_stays_live(self):
        library = web_app._cv_library(self.user)
        cv = library.add(blob=b"Original CV", extension=".txt", text="Original CV", parsed={"skills": ["python"]}, filename="original.txt")
        before = library.listing()
        with patch.object(web_app, "extract_text") as parse, patch.object(web_app, "_ai_enrich_cv") as ai:
            response = self.client.post("/api/cv", data={"cv": (io.BytesIO(b"x" * (web_app.MAX_CV_BYTES + 1)), "large.txt")}, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 413)
        self.addCleanup(response.request.environ["wsgi.input"].close)
        self.assertEqual(response.json["max_file_bytes"], web_app.MAX_CV_BYTES)
        self.assertIn("مدير المنصة", response.json["error"])
        parse.assert_not_called()
        ai.assert_not_called()
        self.assertEqual(library.listing(), before)
        self.assertEqual(library.get()["id"], cv["id"])
        self.assertEqual(self.client.get("/health/live").json, {"status": "ok"})
        self.assertTrue(any(row["code"] == "PAYLOAD_TOO_LARGE" for row in self.monitor.incidents()["incidents"]))

    def test_upload_parse_timeout_keeps_old_original_and_removes_staging_file(self):
        library = web_app._cv_library(self.user)
        cv = library.add(blob=b"Original CV", extension=".txt", text="Original CV", parsed={"skills": []}, filename="original.txt")
        with patch.object(web_app, "extract_text", side_effect=CVExtractionLimit("CV_EXTRACTION_TIMEOUT", "private parser detail")):
            response = self.client.post("/api/cv", data={"cv": (io.BytesIO(b"new cv text"), "new.txt")}, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json["code"], "CV_EXTRACTION_TIMEOUT")
        self.assertNotIn("private parser detail", response.get_data(as_text=True))
        self.assertEqual(library.get()["id"], cv["id"])
        self.assertEqual(list(library.directory.glob(".upload-*")), [])
        self.assertEqual(self.client.get("/health/ready").status_code, 200)

    def test_cv_worker_timeout_kills_its_process_group(self):
        process = Mock(pid=424242, returncode=0)
        process.communicate.side_effect = [subprocess.TimeoutExpired("parser", 1), (b"", None)]
        process.poll.return_value = 0
        with patch("cv_extraction_guard.subprocess.Popen", return_value=process), patch("cv_extraction_guard.os.killpg") as kill:
            with self.assertRaises(CVExtractionLimit) as raised:
                extract_text(self.root / "file.pdf")
        self.assertEqual(raised.exception.code, "CV_EXTRACTION_TIMEOUT")
        kill.assert_called_once()

    def test_source_worker_timeout_kills_its_process_group(self):
        process = Mock(pid=424242, returncode=0)
        process.communicate.side_effect = [subprocess.TimeoutExpired("source", 1), (b"", None)]
        process.poll.return_value = 0
        with patch("source_worker.subprocess.Popen", return_value=process), patch("source_worker.os.killpg") as kill:
            results, warnings, hits = search_source("bayt", ["Engineer"])
        self.assertEqual(results, [])
        self.assertEqual(warnings[0]["status"], 504)
        kill.assert_called_once()

    def test_adapter_string_warning_does_not_crash_and_is_private_in_ui(self):
        with patch.object(web_app, "search_source", return_value=([], ["Brave رفض الطلب (429)"], 0)):
            results, warnings, _, _ = web_app._search_portal("bayt", ["Engineer"], [], "", "", 10, 1)
        self.assertEqual(results, [])
        self.assertEqual(warnings[0]["status"], 429)
        self.assertNotIn("Brave", warnings[0]["message"])
        self.assertIn("مدير المنصة", warnings[0]["message"])

    def test_every_installed_route_has_a_risk_category(self):
        uncovered = [rule.rule for rule in web_app.app.url_map.iter_rules() if feature_for(rule.rule) is None]
        self.assertEqual(uncovered, [])

    def test_client_diagnostics_accept_only_safe_fields(self):
        response = self.client.post("/api/client-error", json={"code": "CLIENT_SCRIPT_ERROR", "type": "TypeError",
            "asset": "/static/ui/example.js", "private_page_contents": "DO NOT RECORD THIS"})
        self.assertEqual(response.status_code, 202)
        events = [event for event in self.monitor.events() if event["kind"] == "client.error"]
        self.assertTrue(events)
        self.assertNotIn("DO NOT RECORD THIS", json.dumps(events))

    def test_detail_fallback_reports_failure_and_preserves_current_job(self):
        job = {"id": "job-one", "portal": "freehire", "title": "Engineer", "company": "Example"}
        with patch.object(web_app, "run_detail", side_effect=cli_failure("Request failed: 429 Too Many Requests")):
            response = self.client.post("/api/jobs/detail", json={"job": job})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["available"])
        self.assertEqual(response.json["job"]["title"], job["title"])
        self.assertIn("مدير المنصة", response.json["warning"])
        self.assertTrue(any(row["code"] == "JOB_DETAIL_UNAVAILABLE" and row["status"] == 429
                            for row in self.monitor.incidents()["incidents"]))

    def test_salary_tool_failure_is_not_an_empty_success(self):
        process = subprocess.CompletedProcess([], 1, "", "private filesystem error")
        with patch.object(web_app.subprocess, "run", return_value=process):
            response = self.client.get("/api/salary?company=Example")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private filesystem error", response.get_data(as_text=True))
        self.assertTrue(self.monitor.incidents()["incidents"])

    def test_salary_no_matching_company_is_a_valid_empty_result(self):
        process = subprocess.CompletedProcess([], 1, "No results found for 'Example'", "")
        with patch.object(web_app.subprocess, "run", return_value=process):
            response = self.client.get("/api/salary?company=Example")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"matches": []})


class SweepTests(MonitoringCase):
    def run_sweep(self, results, warnings):
        from ops import market_sweep as sweep
        archive = Mock()
        archive.record.return_value = len(results)
        archive.stats.return_value = {"total_jobs": len(results), "requirements": 0}
        with patch.object(sweep, "ROOT", self.root), patch.object(sweep, "get_monitor", return_value=self.monitor), \
             patch.object(sweep, "JobArchive", return_value=archive), patch.object(sweep, "MarketCorpus"), \
             patch.object(sweep, "dynamic_queries", return_value=[]), patch.dict(sweep.FIELDS, {"ai": ["Engineer"]}, clear=True), \
             patch.object(sweep.ss, "build_commands", return_value=[]), patch.object(sweep.ss, "run_searches", return_value=(results, warnings, 0)), \
             patch("sys.argv", ["market_sweep", "--fields", "ai", "--portals", "freehire", "--sleep", "0"]), patch("builtins.print"):
            return sweep.main()

    def test_all_failed_sources_fail_the_job_instead_of_reporting_success(self):
        self.assertEqual(self.run_sweep([], [{"code": "SOURCE_TIMEOUT"}]), 1)
        report = json.loads((self.root / "runtime/market_sweep_last.json").read_text())
        self.assertEqual(report["state"], "failed")
        self.assertEqual(report["failures"], 1)
        with self.monitor.connection() as con:
            heartbeat = json.loads(con.execute("SELECT data FROM heartbeats WHERE component='market_sweep'").fetchone()[0])
        self.assertEqual(heartbeat["state"], "failed")

    def test_valid_empty_result_is_not_claimed_to_be_a_source_outage(self):
        self.assertEqual(self.run_sweep([], []), 0)
        report = json.loads((self.root / "runtime/market_sweep_last.json").read_text())
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report["failures"], 0)
        self.assertEqual(report["found"], 0)


class ResourceAdmissionTests(unittest.TestCase):
    def test_cli_failure_preserves_status_without_private_text(self):
        for status in (400, 401, 403, 404, 408, 413, 429, 500, 503, 504):
            with self.subTest(status=status):
                error = cli_failure(f'{{"code":"API_ERROR","message":"Request failed: {status} secret-value"}}')
                self.assertEqual(error.status, status)
                self.assertNotIn("secret-value", str(error))

    def test_concurrent_reservations_preserve_memory_headroom(self):
        with patch.object(resource_guard, "_reserved_mb", 0), patch.object(resource_guard, "available_mb", return_value=800):
            with resource_guard.memory_budget(512):
                self.assertEqual(resource_guard._reserved_mb, 512)
                with self.assertRaises(resource_guard.CapacityError):
                    with resource_guard.memory_budget(256):
                        self.fail("A second worker must not start without capacity")
            self.assertEqual(resource_guard._reserved_mb, 0)

    def test_reservation_released_after_operation_fails(self):
        with patch.object(resource_guard, "_reserved_mb", 0), patch.object(resource_guard, "available_mb", return_value=2048):
            with self.assertRaises(ValueError):
                with resource_guard.memory_budget(128):
                    raise ValueError("worker failed")
            self.assertEqual(resource_guard._reserved_mb, 0)

    def test_low_memory_rejects_parser_before_process_start(self):
        with patch.object(resource_guard, "available_mb", return_value=128), patch("cv_extraction_guard.subprocess.Popen") as start:
            with self.assertRaises(CVExtractionLimit) as raised:
                extract_text(Path("unused.pdf"))
        self.assertEqual(raised.exception.code, "CV_EXTRACTION_BUSY")
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
