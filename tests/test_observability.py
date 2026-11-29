"""Fault injection for private tracing, bounded recovery and owner alert delivery."""

import tests  # Isolate telemetry before importing monitored application code.
import json
import logging
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import format_datetime
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from flask import Flask, Response, jsonify, request

from ai_service import AIConfig, AIError, AIService, provider_error
from observability import Monitor, get_monitor, policy, request_id_context, retry_after, scrub
from owner_alerts import deliver_pending
from web_observability import install, observe_user


SEARCH = {"positions": ["Python Developer"], "keywords": ["Python"], "rationale": "Existing Python experience."}
PROFILE = {"name": "Alice Example", "skills": ["python"], "email": "alice@example.com"}


def completion():
    return {"choices": [{"finish_reason": "stop", "message": {
        "content": json.dumps(SEARCH), "reasoning_details": [{"text": "DO NOT STORE REASONING"}]}}]}


class MonitorCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "monitor" / "events.sqlite3"
        env = patch.dict(os.environ, {"OBSERVABILITY_DB": str(self.path),
                         "OWNER_ALERT_WEBHOOK_URL": "", "OPENROUTER_API_KEY": "test-operational-secret",
                         "OWNER_ALERT_CHANNEL": "", "OWNER_ALERTS_START_AT": "0",
                         "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_OWNER_CHAT_ID": "",
                         "OWNER_ALERT_ERROR_DELAY_SECONDS": "0", "OWNER_ALERT_WARNING_DELAY_SECONDS": "0",
                         "OWNER_ALERT_RECOVERY_DELAY_SECONDS": "0"})
        env.start()
        self.addCleanup(env.stop)
        self.monitor = get_monitor()


class StorageTests(MonitorCase):
    def test_scrubs_nested_secrets_pii_and_reasoning_in_both_destinations(self):
        incident = self.monitor.event("failure", problem=True, status=401, data={
            "operation": "test", "input": {"password": "hidden-password", "api_key": "hidden-key",
                "nested": [{"text": "alice@example.com +966 55 123 4567 test-operational-secret"}]},
            "reasoning_details": "DO NOT STORE REASONING", "output": "Bearer opaque-credential",
            "url": "https://example.test/path?private=value", "usage": {"prompt_tokens": 200}})
        combined = json.dumps(self.monitor.events()) + (self.path.parent / "events.jsonl").read_text()
        for private in ("hidden-password", "hidden-key", "alice@example.com", "123 4567",
                        "test-operational-secret", "DO NOT STORE REASONING", "opaque-credential", "private=value"):
            self.assertNotIn(private, combined)
        self.assertIn('200', combined)
        self.assertIsNotNone(incident)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.path.parent / "events.jsonl").stat().st_mode & 0o777, 0o600)

    def test_concurrent_occurrences_group_atomically_and_reopen_resolved_incident(self):
        def record(_):
            return self.monitor.event("test", source="provider", status=503, code="outage",
                                      problem=True, data={"operation": "evaluate"})
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(record, range(20)))
        self.assertEqual(len(set(ids)), 1)
        report = self.monitor.incidents()
        self.assertEqual(report["incidents"][0]["occurrences"], 20)
        self.assertEqual(report["delivery"]["pending"], 1)
        self.assertTrue(self.monitor.set_state(ids[0], "resolved"))
        record(None)
        report = self.monitor.incidents()
        self.assertEqual(report["incidents"][0]["state"], "open")
        self.assertEqual(report["delivery"]["pending"], 1)
        self.assertEqual(len(self.monitor.events()), 21)

    def test_storage_failure_does_not_raise_or_disclose_exception(self):
        with patch.object(self.monitor, "connection", side_effect=sqlite3.OperationalError("private path")), patch("sys.stderr.write") as stderr:
            self.assertIsNone(self.monitor.event("test", problem=True))
            self.assertEqual(self.monitor.admit("provider"), 0)
        self.assertNotIn("private path", str(stderr.call_args_list))

    def test_retention_and_pagination(self):
        for index in range(5):
            self.monitor.event("test", request_id="trace", data={"index": index})
        first = self.monitor.events(trace_id="trace", limit=2)
        second = self.monitor.events(trace_id="trace", limit=2, before=first[-1]["id"])
        self.assertEqual([row["data"]["index"] for row in first + second], [4, 3, 2, 1])
        with self.monitor.connection() as con:
            con.execute("UPDATE events SET created=0")
        self.monitor._last_cleanup = 0
        self.monitor.event("fresh")
        self.assertEqual(len(self.monitor.events()), 1)

    def test_circuit_cooldown_and_single_probe_are_shared_across_instances(self):
        second = Monitor(self.path)
        with patch("observability.time.time", return_value=100):
            self.monitor.provider_failed("scope", 401)
            self.assertEqual(second.admit("scope"), 300)
        with patch("observability.time.time", return_value=401):
            self.assertEqual(second.admit("scope"), 0)
            self.assertGreater(self.monitor.admit("scope"), 0)
            second.provider_succeeded("scope")
            self.assertEqual(self.monitor.admit("scope"), 0)

    def test_request_rejection_does_not_pause_unrelated_provider_work(self):
        for status in (400, 413, 422):
            self.monitor.provider_failed("scope", status)
            self.assertEqual(self.monitor.admit("scope"), 0)
            with self.monitor.connection() as con:
                con.execute("INSERT OR REPLACE INTO circuits VALUES (?,?,?,?)",
                            ("scope", 1, time.time() + 300, status))
            self.assertEqual(self.monitor.admit("scope"), 0)
        self.monitor.provider_failed("scope", 401)
        self.assertGreater(self.monitor.admit("scope"), 0)

    def test_policy_covers_requested_codes_and_unknown_codes(self):
        for code in (400, 401, 403, 404, 408, 413, 429, 500, 503, 504, 402, 422, 599):
            self.assertTrue(policy(code)["action"])
            self.assertEqual(policy(code)["status"], code)

    def test_python_exception_logs_capture_location_and_hide_secrets(self):
        app = Flask("log-test")
        install(app, owner_email=lambda: "owner@example.com", login_required=lambda f: f)
        try:
            raise RuntimeError("exception-argument-must-not-be-stored")
        except RuntimeError:
            logging.getLogger("ai_job_search.test").exception("Operation failed with test-operational-secret")
        rows = self.monitor.events()
        event = next(row for row in rows if row["kind"] == "python.log")
        self.assertTrue(event["incident_id"])
        self.assertIn("frames", event["data"]["exception"])
        self.assertNotIn("test-operational-secret", json.dumps(rows))
        self.assertNotIn("exception-argument-must-not-be-stored", json.dumps(rows))


class RecoveryTests(MonitorCase):
    def setUp(self):
        super().setUp()
        self.config = AIConfig(api_key="test-operational-secret", daily_usd=1)
        self.service = AIService(Path(self.tmp.name) / "ai.sqlite3", config=self.config, monitor=self.monitor)

    def search(self, **kwargs):
        return self.service.search_plan("candidate", PROFILE, **kwargs)

    def test_429_retry_succeeds_with_distinct_budget_reservations_and_one_trace(self):
        with patch.object(self.service, "_post", side_effect=[provider_error(429, {"Retry-After": "1"}), completion()]) as post, patch("ai_service.time.sleep") as sleep:
            result = self.search()
        self.assertTrue(result["ok"], result)
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(1)
        self.assertEqual(self.service.status("candidate")["usage"]["calls"], 2)
        events = self.monitor.events()
        self.assertEqual(len({row["request_id"] for row in events}), 1)
        self.assertEqual(len([row for row in events if row["kind"] == "llm.request"]), 2)
        self.assertNotIn("DO NOT STORE REASONING", json.dumps(events))
        self.assertEqual(request_id_context.get(), "")

    def test_retry_cannot_exceed_daily_calls(self):
        self.service._config_override = replace(self.config, daily_calls=1)
        with patch.object(self.service, "_post", side_effect=provider_error(503)) as post, patch("ai_service.time.sleep") as sleep:
            result = self.search()
        self.assertEqual(result["code"], "budget")
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
        self.assertEqual(self.service.status("candidate")["usage"]["calls"], 1)

    def test_long_retry_after_returns_promptly_and_next_request_is_not_charged(self):
        with patch.object(self.service, "_post", side_effect=provider_error(429, {"Retry-After": "120"})) as post, patch("ai_service.time.sleep") as sleep:
            first = self.search()
            second = self.search()
        self.assertEqual(first["code"], "rate_limited")
        self.assertEqual(first["retry_after_seconds"], 120)
        self.assertEqual(second["code"], "circuit_open")
        self.assertFalse(second["usage"]["charged"])
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()

    def test_permanent_errors_and_ambiguous_timeouts_are_never_retried(self):
        for status in (400, 401, 402, 403, 404, 408, 413, 500, 502, 504):
            with self.subTest(status=status):
                self.monitor.provider_succeeded(self.service._scope(self.config))
                with patch.object(self.service, "_post", side_effect=provider_error(status)) as post:
                    result = self.search(positions=[str(status)])
                self.assertFalse(result["ok"])
                self.assertEqual(post.call_count, 1)
                self.assertTrue(result["incident_id"])
                self.assertIn("administrator", result["error"])
                self.assertNotIn("AI provider", result["error"])

    def test_cached_results_work_during_provider_circuit_pause(self):
        with patch.object(self.service, "_post", return_value=completion()):
            self.assertTrue(self.search()["ok"])
        self.monitor.provider_failed(self.service._scope(self.config), 401)
        with patch.object(self.service, "_post") as post:
            self.assertTrue(self.search()["cached"])
        post.assert_not_called()

    def test_rotating_key_changes_circuit_scope(self):
        self.monitor.provider_failed(self.service._scope(self.config), 401)
        self.service._config_override = replace(self.config, api_key="rotated-credential")
        with patch.object(self.service, "_post", return_value=completion()):
            self.assertTrue(self.search()["ok"])

    def test_retry_after_date_and_invalid_values(self):
        now = time.time()
        date = format_datetime(datetime.fromtimestamp(now + 120, timezone.utc), usegmt=True)
        self.assertAlmostEqual(retry_after(date, now), 120, delta=1)
        for value in (None, "nonsense", "nan", "inf"):
            self.assertIsNone(retry_after(value))

    def test_gemini_structured_status_and_secret_exception_text(self):
        class SDKError(Exception):
            code = 403
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.interactions.create.side_effect = SDKError("test-operational-secret raw remote diagnostic")
        factory = Mock(return_value=client)
        with patch.dict(sys.modules, {"google": SimpleNamespace(genai=SimpleNamespace(Client=factory))}):
            with self.assertRaises(AIError) as raised:
                self.service._call_gemini(replace(self.config, provider="gemini"), "system", "input", {}, 200)
        self.assertEqual(raised.exception.status, 403)
        self.assertEqual(raised.exception.code, "upstream_forbidden")
        self.assertNotIn("test-operational-secret", str(raised.exception))
        self.assertEqual(factory.call_args.kwargs["http_options"]["retry_options"]["attempts"], 1)
        self.assertIsNone(client.interactions.sdk_configuration.retry_config)
        self.assertEqual(factory.call_args.kwargs["http_options"]["timeout"], 35000)

    def test_gemini_generated_sdk_headers_and_symbolic_code(self):
        class SDKError(Exception):
            code = "RESOURCE_EXHAUSTED"
            status_code = 429
            headers = {"Retry-After": "120"}
            raw_response = SimpleNamespace(status_code=429, headers=headers)
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.interactions.create.side_effect = SDKError("never expose remote content")
        factory = Mock(return_value=client)
        with patch.dict(sys.modules, {"google": SimpleNamespace(genai=SimpleNamespace(Client=factory))}):
            with self.assertRaises(AIError) as raised:
                self.service._call_gemini(replace(self.config, provider="gemini"), "system", "input", {}, 200)
        self.assertEqual(raised.exception.code, "rate_limited")
        self.assertEqual(raised.exception.retry_seconds, 120)


class WebTests(MonitorCase):
    def setUp(self):
        super().setUp()
        self.user = {"id": "candidate", "email": "candidate@example.com", "is_admin": False}
        self.app = Flask("monitor-web-test")
        self.app.config.update(TESTING=True, MAX_CONTENT_LENGTH=1024)

        def authenticated(func):
            @wraps(func)
            def wrapped(*args, **kwargs):
                observe_user(self.user)
                return func(*args, user=self.user, **kwargs)
            return wrapped

        @self.app.get("/api/fault/<int:status>")
        @authenticated
        def fault(status, user):
            return jsonify({"error": "technical upstream 401 key=test-operational-secret",
                "code": "TEST_FAILURE", "details": "private traceback"}), status

        @self.app.get("/api/boom")
        def boom():
            raise RuntimeError("must never reach a user")

        @self.app.get("/api/configuration")
        def configuration():
            raise AIError("configuration", "Invalid AI setting: AI_MAX_ATTEMPTS")

        @self.app.get("/api/soft-failure")
        def soft_failure():
            return jsonify({"ok": False, "error": "Technical SDK failure", "code": "SOURCE_ERROR"})

        @self.app.post("/api/echo")
        def echo():
            return jsonify(request.get_json())

        @self.app.get("/api/stream")
        def stream():
            return Response(iter(["first", "second"]))

        install(self.app, owner_email=lambda: "owner@example.com", login_required=authenticated)
        self.client = self.app.test_client()

    def owner(self):
        self.user = {"id": "owner", "email": "owner@example.com", "is_admin": True}

    def test_all_http_failures_are_friendly_and_have_correlated_owner_diagnostics(self):
        for status in (400, 401, 403, 404, 408, 413, 429, 500, 503, 504):
            response = self.client.get(f"/api/fault/{status}", headers={"X-Request-ID": "untrusted"})
            self.assertEqual(response.status_code, status)
            self.assertIn("مدير المنصة", response.json["error"])
            self.assertNotIn("technical", response.json["error"])
            self.assertNotIn("details", response.json)
            self.assertEqual(response.json["code"], "TEST_FAILURE")
            self.assertEqual(response.headers["X-Request-ID"], response.json["request_id"])
            self.assertNotEqual(response.headers["X-Request-ID"], "untrusted")
            trace = self.monitor.events(trace_id=response.json["request_id"])
            self.assertEqual({row["kind"] for row in trace}, {"http.request", "http.response", "http.error"})
            self.assertNotIn("test-operational-secret", json.dumps(trace))

    def test_unhandled_errors_missing_routes_and_bad_json_are_captured(self):
        for response, expected in ((self.client.get("/api/boom"), 500),
                                   (self.client.get("/api/missing"), 404),
                                   (self.client.post("/api/echo", data="{invalid", content_type="application/json"), 400)):
            self.assertEqual(response.status_code, expected)
            self.assertIn("مدير المنصة", response.json["error"])
            self.assertNotIn("must never", response.get_data(as_text=True))
            self.assertTrue(response.json["incident_id"])

    def test_oversized_upload_does_not_get_read_by_monitor(self):
        response = self.client.post("/api/echo", data=b"x" * 2048, content_type="application/json")
        self.assertEqual(response.status_code, 413)
        self.assertTrue(response.headers["X-Request-ID"])

    def test_streaming_response_is_not_consumed_for_logging(self):
        response = self.client.get("/api/stream")
        self.assertEqual(response.get_data(as_text=True), "firstsecond")
        row = next(row for row in self.monitor.events() if row["kind"] == "http.response")
        self.assertEqual(row["data"]["output"]["omitted"], "stream or file")

    def test_failure_envelope_with_http_200_is_logged_and_safe(self):
        response = self.client.get("/api/soft-failure")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["ok"])
        self.assertIn("مدير المنصة", response.json["error"])
        self.assertNotIn("Technical SDK", response.get_data(as_text=True))
        self.assertTrue(response.json["incident_id"])

    def test_invalid_configuration_and_http_method_headers_are_preserved(self):
        response = self.client.get("/api/configuration")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["code"], "configuration")
        self.assertNotIn("AI_MAX_ATTEMPTS", response.get_data(as_text=True))
        trace = self.monitor.events(trace_id=response.json["request_id"])
        self.assertIn("AI_MAX_ATTEMPTS", json.dumps(trace))
        response = self.client.post("/api/boom")
        self.assertEqual(response.status_code, 405)
        self.assertIn("GET", response.headers["Allow"])

    def test_only_owner_with_admin_role_can_read_events_and_manage_incidents(self):
        incident = self.client.get("/api/fault/503").json["incident_id"]
        endpoint = "/api/admin/observability/incidents"
        for user in ({"id": "admin", "is_admin": True, "email": "other@example.com"},
                     {"id": "spoof", "is_admin": False, "email": "owner@example.com"}):
            self.user = user
            self.assertEqual(self.client.get(endpoint).status_code, 403)
            self.assertEqual(self.client.get("/api/admin/observability/events").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/observability/health").status_code, 403)
            self.assertEqual(self.client.post("/api/admin/observability/delivery/retry").status_code, 403)
            self.assertEqual(self.client.patch(endpoint + "/" + incident, json={"state": "resolved"}).status_code, 403)
        self.owner()
        report = self.client.get(endpoint)
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.headers["Cache-Control"], "no-store")
        self.assertTrue(report.json["incidents"])
        self.assertEqual(self.client.patch(endpoint + "/" + incident, json={"state": "resolved"}).status_code, 200)
        self.assertEqual(self.client.patch(endpoint + "/" + incident, json={"state": "invalid"}).status_code, 400)
        self.assertEqual(self.client.get(endpoint + "?state=invalid").status_code, 400)

    def test_owner_can_requeue_failed_alerts_without_repeating_sent_messages(self):
        self.owner()
        self.monitor.event("failure", source="test", status=503, problem=True)
        with self.monitor.connection() as con:
            con.execute("UPDATE alert_outbox SET state='failed',attempts=5,next_attempt=0")
        response = self.client.post("/api/admin/observability/delivery/retry")
        self.assertEqual(response.json, {"ok": True, "requeued": 1})
        with self.monitor.connection() as con:
            row = con.execute("SELECT state,attempts FROM alert_outbox").fetchone()
            self.assertEqual(tuple(row), ("pending", 0))
            con.execute("UPDATE alert_outbox SET state='sent'")
        self.assertEqual(self.client.post("/api/admin/observability/delivery/retry").json["requeued"], 0)


class AlertTests(MonitorCase):
    def create_alert(self):
        return self.monitor.event("failure", source="ai", status=503, problem=True,
                                  data={"operation": "evaluate"})

    def test_inbox_works_without_webhook_and_queue_remains_durable(self):
        self.create_alert()
        sender = Mock()
        result = deliver_pending(self.monitor, send=sender)
        self.assertFalse(result["configured"])
        sender.assert_not_called()
        self.assertEqual(self.monitor.incidents()["delivery"]["pending"], 1)

    def test_delivery_timeout_has_backoff_and_persistent_lease(self):
        self.create_alert()
        with patch.dict(os.environ, {"OWNER_ALERT_WEBHOOK_URL": "https://alerts.example.test/private"}):
            sender = Mock(side_effect=requests.Timeout("secret diagnostic"))
            result = deliver_pending(self.monitor, send=sender)
            self.assertEqual(result["failed"], 1)
            deliver_pending(self.monitor, send=sender)
        self.assertEqual(sender.call_count, 1)
        with self.monitor.connection() as con:
            row = con.execute("SELECT * FROM alert_outbox").fetchone()
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["state"], "pending")
        self.assertGreater(row["next_attempt"], time.time())

    def test_successful_delivery_does_not_repeat(self):
        incident = self.create_alert()
        response = Mock(status_code=204, headers={})
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        sender = Mock(return_value=response)
        with patch.dict(os.environ, {"OWNER_ALERT_WEBHOOK_URL": "https://alerts.example.test/private"}):
            self.assertEqual(deliver_pending(self.monitor, send=sender)["sent"], 1)
            self.assertEqual(deliver_pending(self.monitor, send=sender)["sent"], 0)
        self.assertEqual(sender.call_count, 1)
        self.assertEqual(sender.call_args.kwargs["json"]["incident_id"], incident)
        self.assertFalse(sender.call_args.kwargs["allow_redirects"])


if __name__ == "__main__":
    unittest.main()
