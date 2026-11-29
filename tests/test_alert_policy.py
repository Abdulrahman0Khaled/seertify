"""Notification volume, priority, recovery and test-isolation regressions."""
import tests  # Isolate telemetry before importing monitored application code.

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from alert_delivery import deliver_pending
from observability import Monitor
from system_watchdog import Watchdog
from tests.test_telegram_alerts import FakeResponse


class AlertPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.monitor = Monitor(self.root / "monitor/events.sqlite3")
        self.addCleanup(lambda: self.monitor._file_handler.close() if self.monitor._file_handler else None)
        self.now = 1_800_000_000
        for item in (patch("time.time", side_effect=lambda: self.now), patch.dict(os.environ, {
            "OWNER_ALERT_CHANNEL": "telegram", "TELEGRAM_BOT_TOKEN": "123456789:FAKE_TEST_CREDENTIAL_abcdefghijklmnopqrstuvwxyz",
            "TELEGRAM_OWNER_CHAT_ID": "123456", "OWNER_ALERT_ERROR_DELAY_SECONDS": "60",
            "OWNER_ALERT_WARNING_DELAY_SECONDS": "3600", "OWNER_ALERT_RECOVERY_DELAY_SECONDS": "60",
            "OWNER_ALERT_DIGEST_MIN_SECONDS": "900", "OWNER_ALERT_URGENT_MIN_SECONDS": "60"})):
            item.start()
            self.addCleanup(item.stop)
        self.sender = Mock(return_value=FakeResponse())

    def event(self, code="FAILURE", *, severity="error", source="service", status=None, operation="work"):
        return self.monitor.event("failure", source=source, code=code, status=status, level=severity,
                                  problem=True, data={"operation": operation})

    def deliver(self, monitor=None):
        return deliver_pending(monitor or self.monitor, send=self.sender)

    def rows(self):
        with self.monitor.connection() as con:
            return [dict(row) for row in con.execute("SELECT * FROM alert_outbox ORDER BY id")]

    def test_expected_user_rejections_stay_in_inbox_without_chat_messages(self):
        for status in (400, 401, 403, 404, 405, 409, 413, 415, 422):
            self.event(source="http", status=status)
        for code in ("budget", "busy", "invalid_input", "input_limit"):
            self.event(code, source="ai_service")
        self.assertEqual(len(self.monitor.incidents()["incidents"]), 13)
        self.assertEqual(self.rows(), [])
        self.deliver()
        self.sender.assert_not_called()

    def test_repeated_errors_from_several_features_become_one_message(self):
        for index in range(30):
            self.event("not_configured", source="ai_service", operation="review" if index % 2 else "search")
        self.assertEqual(len(self.rows()), 2)
        self.deliver()
        self.sender.assert_not_called()
        self.now += 61
        self.assertEqual(self.deliver()["sent"], 1)
        self.sender.assert_called_once()
        message = self.sender.call_args.kwargs["json"]["text"]
        self.assertIn("ملخص", message)
        self.assertIn("1 مجموعات", message)
        self.assertEqual([r["state"] for r in self.rows()], ["sent", "sent"])
        self.event("not_configured", source="ai_service", operation="interview")
        self.assertEqual(len(self.rows()), 2, "A shared cause must not notify again for each feature")

    def test_single_warning_waits_for_hourly_summary(self):
        self.event(severity="warning")
        self.now += 3599
        self.deliver()
        self.sender.assert_not_called()
        self.now += 2
        self.assertEqual(self.deliver()["sent"], 1)

    def test_warning_summaries_are_not_sent_every_digest_interval(self):
        self.event("first_warning", severity="warning")
        self.now += 3601
        self.deliver()
        self.event("second_warning", severity="warning")
        with self.monitor.connection() as con:
            con.execute("UPDATE alert_outbox SET next_attempt=? WHERE state='pending'", (self.now,))
        self.now += 901
        self.deliver()
        self.assertEqual(self.sender.call_count, 1)
        self.now += 2700
        self.deliver()
        self.assertEqual(self.sender.call_count, 2)

    def test_undelivered_emergency_does_not_emit_an_orphan_recovery(self):
        from telegram_alerts import TelegramDeliveryError
        transport = Mock(side_effect=TelegramDeliveryError(503))
        watchdog = Watchdog(self.monitor, self.root / "watchdog/status.json", clock=lambda: self.now, direct_send=transport)
        params = {"impact": "الخدمة", "action": "راجع الخدمة", "direct": True}
        watchdog.check("emergency", False, **params)
        watchdog.check("emergency", True, **params)
        watchdog.check("emergency", True, **params)
        self.now += 100
        watchdog.flush_emergencies()
        self.assertEqual(transport.call_count, 1)
        self.assertEqual(watchdog.state["emergency_pending"], {})

    def test_critical_fault_bypasses_digest_limit(self):
        self.event("ordinary")
        self.now += 61
        self.deliver()
        self.event("second")
        self.now += 61
        self.deliver()
        self.assertEqual(self.sender.call_count, 1)
        self.event("server_down", severity="critical")
        self.assertEqual(self.deliver()["sent"], 1)
        self.assertEqual(self.sender.call_count, 2)
        self.assertIn("server_down", self.sender.call_args.kwargs["json"]["text"])

    def test_urgent_volume_limit_survives_worker_restart(self):
        self.event("first", severity="critical")
        self.deliver()
        self.event("second", severity="critical")
        restarted = Monitor(self.monitor.path)
        self.addCleanup(lambda: restarted._file_handler.close() if restarted._file_handler else None)
        self.deliver(restarted)
        self.assertEqual(self.sender.call_count, 1)
        self.now += 61
        self.deliver(restarted)
        self.assertEqual(self.sender.call_count, 2)

    def test_batch_respects_retry_after_for_every_incident(self):
        self.event("one", severity="critical")
        self.event("two", severity="critical")
        self.sender.return_value = FakeResponse(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 180}})
        self.deliver()
        self.assertTrue(all(row["next_attempt"] >= self.now + 180 for row in self.rows()))
        self.now += 100
        self.deliver(Monitor(self.monitor.path))
        self.assertEqual(self.sender.call_count, 1)
        self.now += 81
        self.sender.return_value = FakeResponse()
        self.deliver()
        self.assertTrue(all(row["state"] == "sent" for row in self.rows()))

    def test_acknowledging_pauses_reminders_but_allows_escalation(self):
        incident = self.event()
        self.now += 61
        self.deliver()
        self.monitor.set_state(incident, "acknowledged")
        self.now += 21601
        self.event()
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.monitor.incidents()["incidents"][0]["state"], "acknowledged")
        self.event(severity="warning")
        self.assertEqual(self.monitor.incidents()["incidents"][0]["state"], "acknowledged")
        self.event(severity="critical")
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(self.monitor.incidents()["incidents"][0]["state"], "open")

    def test_escalation_replaces_unsent_warning_with_urgent_payload(self):
        self.event(severity="warning")
        self.event(severity="critical")
        row, = self.rows()
        self.assertEqual(json.loads(row["payload"])["severity"], "critical")
        self.assertLessEqual(row["next_attempt"], self.now)
        self.assertEqual(self.deliver()["sent"], 1)

    def test_quick_recovery_cancels_failure_and_does_not_send_recovery_alone(self):
        incident = self.event()
        self.monitor.recover(incident, source="service", operation="work")
        self.now += 4000
        self.deliver()
        self.sender.assert_not_called()
        self.assertEqual(self.rows()[0]["state"], "superseded")

    def test_recovery_requires_two_good_samples_and_one_prior_delivery(self):
        watchdog = Watchdog(self.monitor, self.root / "watchdog/status.json", clock=lambda: self.now)
        params = {"impact": "الخدمة", "action": "راجع الخدمة", "severity": "critical"}
        watchdog.check("service", False, **params)
        self.deliver()
        watchdog.check("service", True, **params)
        self.assertFalse(watchdog.state["checks"]["service"]["healthy"])
        self.assertEqual(len(self.rows()), 1)
        watchdog.check("service", True, **params)
        watchdog.check("service", True, **params)
        self.assertEqual(len(self.rows()), 2)
        self.now += 61
        self.deliver()
        self.assertIn("عادت الخدمة", self.sender.call_args.kwargs["json"]["text"])

    def test_scheduled_summary_does_not_trigger_delivery_backlog_alarm(self):
        self.event(severity="warning")
        self.now += 601
        self.monitor.heartbeat("owner_alerts")
        self.monitor.heartbeat("market_sweep", {"state": "ok", "last_success": self.now})
        watchdog = Watchdog(self.monitor, self.root / "watchdog/status.json", clock=lambda: self.now)
        watchdog.check_storage_and_work()
        self.assertTrue(watchdog.state["checks"]["delivery:backlog"]["healthy"])


class RootCauseRegressionTests(unittest.TestCase):
    def test_live_certification_aliases_use_the_catalog_patterns_without_fallback(self):
        import career_engine
        corpus = Mock()
        corpus.report.return_value = {"sample": {"jobs": 10}, "skill_demand": [], "certification_demand": [
            {"certification": "Project Management Professional (PMP)", "jobs": 4, "percent": 40},
            {"certification": "Unmapped certification", "jobs": 1, "percent": 10}]}
        with patch.dict(career_engine._DEMAND_CACHE, {}, clear=True), patch("operational_events.degraded") as degraded:
            demand = career_engine._fetch_market_demand("Project Manager", market_corpus=corpus)
        self.assertEqual(demand["source"], "live_market_corpus")
        self.assertIn("project management professional (pmp)", demand["cert_demand"])
        degraded.assert_not_called()

    def test_plain_unittest_discovery_does_not_touch_inherited_live_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = Path(tmp) / "must-not-be-created.sqlite3"
            env = {**os.environ, "OBSERVABILITY_DB": str(sentinel), "TELEGRAM_BOT_TOKEN": "inherited-secret"}
            process = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_ai_service.py", "-q"],
                cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True, timeout=45)
            self.assertEqual(process.returncode, 0, process.stderr[-3000:])
            self.assertFalse(sentinel.exists(), "Test discovery must replace inherited telemetry settings")
