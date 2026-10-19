"""No-network checks for owner-only Telegram delivery and durable retries."""

import tests  # Isolate telemetry before importing monitored application code.
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from observability import Monitor, external_alert_settings, scrub
from owner_alerts import deliver_pending
from telegram_alerts import TelegramDeliveryError, bot_request, format_alert


class FakeResponse:
    def __init__(self, status=200, data=None, headers=None, blob=None):
        self.status_code = status
        self.headers = headers or {}
        self.blob = blob if blob is not None else json.dumps(data or {"ok": True, "result": {"message_id": 1}}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_content(self, chunk_size):
        yield self.blob


class TelegramAlertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.monitor = Monitor(Path(self.tmp.name) / "events.sqlite3")
        self.addCleanup(lambda: self.monitor._file_handler.close() if self.monitor._file_handler else None)
        env = patch.dict(os.environ, {
            "OWNER_ALERT_CHANNEL": "telegram", "TELEGRAM_BOT_TOKEN": "123456789:FAKE_TestCredential_abcdefghijklmnopqrstuvwxyz",
            "TELEGRAM_OWNER_CHAT_ID": "987654321", "OWNER_ALERT_WEBHOOK_URL": "",
            "OWNER_ALERTS_START_AT": "0", "OWNER_ALERT_TIMEZONE": "Etc/GMT-3",
            "OWNER_ALERT_ERROR_DELAY_SECONDS": "0", "OWNER_ALERT_WARNING_DELAY_SECONDS": "0"})
        env.start()
        self.addCleanup(env.stop)
        sleep = patch("owner_alerts.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def incident(self, operation="evaluate"):
        return self.monitor.event("llm.error", source="gemini", code="rate_limited", status=429,
            problem=True, data={"operation": operation})

    def test_delivery_targets_configured_owner_and_records_success(self):
        incident = self.incident()
        sender = Mock(return_value=FakeResponse())
        self.assertEqual(deliver_pending(self.monitor, send=sender)["sent"], 1)
        self.assertEqual(sender.call_count, 1)
        call = sender.call_args
        self.assertTrue(call.args[0].startswith("https://api.telegram.org/bot"))
        self.assertTrue(call.args[0].endswith("/sendMessage"))
        self.assertEqual(call.kwargs["json"]["chat_id"], "987654321")
        self.assertIn(incident, call.kwargs["json"]["text"])
        self.assertIn("الإجراء المقترح", call.kwargs["json"]["text"])
        self.assertNotIn("parse_mode", call.kwargs["json"])
        self.assertFalse(call.kwargs["allow_redirects"])
        self.assertTrue(call.kwargs["json"]["link_preview_options"]["is_disabled"])
        self.assertEqual(self.monitor.incidents()["delivery"]["sent"], 1)
        self.assertNotIn(os.environ["TELEGRAM_BOT_TOKEN"], json.dumps(self.monitor.events()))

    def test_json_retry_after_pauses_other_alerts_and_survives_worker_restart(self):
        self.incident("first")
        self.incident("second")
        sender = Mock(return_value=FakeResponse(status=429, data={"ok": False,
            "error_code": 429, "parameters": {"retry_after": 180}}))
        self.assertEqual(deliver_pending(self.monitor, send=sender)["failed"], 1)
        with self.monitor.connection() as con:
            rows = con.execute("SELECT * FROM alert_outbox ORDER BY id").fetchall()
        self.assertEqual([row["attempts"] for row in rows], [1, 1])
        self.assertGreaterEqual(rows[0]["next_attempt"], time.time() + 178)
        second_worker = Monitor(self.monitor.path)
        self.assertGreater(deliver_pending(second_worker, send=sender)["retry_after_seconds"], 0)
        self.assertEqual(sender.call_count, 1)

    def test_blocked_bot_is_permanent_and_does_not_flood_remaining_queue(self):
        self.incident("first")
        self.incident("second")
        sender = Mock(return_value=FakeResponse(status=403, data={"ok": False, "error_code": 403}))
        self.assertEqual(deliver_pending(self.monitor, send=sender)["failed"], 1)
        deliver_pending(self.monitor, send=sender)
        self.assertEqual(sender.call_count, 1)
        self.assertEqual(self.monitor.incidents()["delivery"]["failed"], 2)

    def test_partial_setup_keeps_alerts_pending_and_never_sends_to_unknown_user(self):
        self.incident()
        sender = Mock()
        with patch.dict(os.environ, {"TELEGRAM_OWNER_CHAT_ID": ""}):
            self.assertFalse(deliver_pending(self.monitor, send=sender)["configured"])
        sender.assert_not_called()
        self.assertEqual(self.monitor.incidents()["delivery"]["pending"], 1)

    def test_old_history_is_skipped_on_first_activation(self):
        self.incident("old")
        start = time.time()
        self.incident("new")
        sender = Mock(return_value=FakeResponse())
        with patch.dict(os.environ, {"OWNER_ALERTS_START_AT": str(start)}):
            result = deliver_pending(self.monitor, send=sender)
        self.assertEqual(result["sent"], 1)
        self.assertEqual(self.monitor.incidents()["delivery"]["skipped"], 1)
        self.assertEqual(len(self.monitor.incidents()["incidents"]), 2)

    def test_network_failure_keeps_token_out_of_exception_and_queue_logs(self):
        self.incident()
        secret = os.environ["TELEGRAM_BOT_TOKEN"]
        sender = Mock(side_effect=requests.Timeout("https://api.telegram.org/bot" + secret + "/sendMessage"))
        self.assertEqual(deliver_pending(self.monitor, send=sender)["failed"], 1)
        self.assertNotIn(secret, json.dumps(self.monitor.events()))
        with self.assertRaises(TelegramDeliveryError) as raised:
            bot_request("sendMessage", {}, send=sender)
        self.assertNotIn(secret, str(raised.exception))

    def test_malformed_error_and_large_response_are_not_treated_as_success(self):
        for response in (FakeResponse(blob=b"not json"), FakeResponse(blob=b"x" * 524289)):
            with self.subTest(response=response), self.assertRaises(TelegramDeliveryError):
                bot_request("sendMessage", {}, send=Mock(return_value=response))

    def test_http_200_error_envelope_is_rejected(self):
        response = FakeResponse(data={"ok": False, "error_code": 401, "description": "private diagnostic"})
        with self.assertRaises(TelegramDeliveryError) as raised:
            bot_request("sendMessage", {}, send=Mock(return_value=response))
        self.assertEqual(raised.exception.status, 401)
        self.assertNotIn("private diagnostic", str(raised.exception))

    def test_message_is_bounded_plain_text_and_contains_no_private_payload(self):
        payload = {"source": "<b>gemini</b>", "code": "rate_limited", "severity": "warning",
            "action": "👩‍💻" * 6000, "occurred_at": 0, "incident_id": "i", "request_id": "r",
            "input": "PRIVATE PROMPT", "output": "PRIVATE OUTPUT", "api_key": "SECRET"}
        text = format_alert(payload)
        self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 3900)
        for value in ("PRIVATE PROMPT", "PRIVATE OUTPUT", "SECRET"):
            self.assertNotIn(value, text)
        self.assertIn("<b>gemini</b>", text)
        self.assertIn("+03:00", text)

    def test_bot_credentials_are_scrubbed_even_without_environment_match(self):
        unknown = "123456789:AbCdEfGhIjKlMnOpQrStUvWxYz_1234567890"
        self.assertNotIn(unknown, scrub("Failed https://api.telegram.org/bot" + unknown + "/sendMessage"))

    def test_public_delivery_settings_never_include_token_or_owner_id(self):
        settings = external_alert_settings()
        self.assertEqual(settings, {"channel": "telegram", "configured": True})
        report = self.monitor.incidents()
        self.assertEqual(report["external_alert_channel"], "telegram")
        self.assertTrue(report["external_alerts_configured"])
        self.assertNotIn(os.environ["TELEGRAM_BOT_TOKEN"], json.dumps(report))
        self.assertNotIn("987654321", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
