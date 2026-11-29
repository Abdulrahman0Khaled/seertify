"""Tests for email_service: templates, idempotency, suppression, quota, retries.

Runs with EMAIL_TRANSPORT=memory — no network, no real email.
"""
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["EMAIL_STATE_DIR"] = self.tmp.name
        os.environ["EMAIL_TRANSPORT"] = "memory"
        os.environ["EMAIL_DAILY_LIMIT"] = "5"
        import email_service
        self.es = importlib.reload(email_service)

    def tearDown(self):
        self.tmp.cleanup()

    def msg(self, **kw):
        base = dict(to=["a@example.test"], subject="s", html="<p>h</p>", text="t",
                    from_address="Seertify <no-reply@mail.seertify.qutb.dev>")
        base.update(kw)
        return self.es.EmailMessage(**base)

    def test_send_records_message(self):
        r = self.es.send(self.msg(idempotency_key="k1"))
        self.assertEqual(r["status"], "sent")
        outbox = Path(self.tmp.name) / "memory-outbox.jsonl"
        self.assertEqual(len(outbox.read_text().strip().splitlines()), 1)

    def test_idempotency_prevents_second_send(self):
        self.assertEqual(self.es.send(self.msg(idempotency_key="k2"))["status"], "sent")
        self.assertEqual(self.es.send(self.msg(idempotency_key="k2"))["status"], "skipped")
        lines = (Path(self.tmp.name) / "memory-outbox.jsonl").read_text().strip().splitlines()
        self.assertEqual(len(lines), 1)

    def test_suppressed_recipient_is_skipped(self):
        self.es.suppress("bad@example.test", "email.bounced")
        r = self.es.send(self.msg(to=["bad@example.test"], idempotency_key="k3"))
        self.assertEqual(r["status"], "skipped")
        self.assertIn("suppressed", r["reason"])

    def test_quota_blocks_after_limit(self):
        for i in range(5):
            self.es.send(self.msg(idempotency_key=f"q{i}"))
        with self.assertRaises(self.es.EmailError):
            self.es.send(self.msg(idempotency_key="q-over"))

    def test_webhook_event_suppresses_bounced(self):
        self.es.handle_event("email.bounced", {"data": {"to": ["x@example.test"], "email_id": "e1"}})
        self.assertTrue(self.es.is_suppressed("x@example.test"))
        events = (Path(self.tmp.name) / "events.jsonl").read_text().strip()
        self.assertIn("email.bounced", events)
        self.assertNotIn("x@example.test", events)  # only hashed recipients are logged

    def test_retry_then_success(self):
        calls = {"n": 0}
        orig = self.es._send_memory

        def flaky(msg, timeout=0):
            calls["n"] += 1
            if calls["n"] == 1:
                raise self.es.RetryableEmailError("boom")
            return orig(msg)

        self.es._transport = lambda: flaky
        r = self.es.send(self.msg(idempotency_key="r1"), base_delay=0)
        self.assertEqual(r["status"], "sent")
        self.assertEqual(calls["n"], 2)

    def test_permanent_error_is_not_retried(self):
        calls = {"n": 0}

        def hard(msg, timeout=0):
            calls["n"] += 1
            raise self.es.EmailError("invalid from")

        self.es._transport = lambda: hard
        with self.assertRaises(self.es.EmailError):
            self.es.send(self.msg(idempotency_key="p1"), base_delay=0)
        self.assertEqual(calls["n"], 1)

    def test_templates_render_both_languages(self):
        for lang in ("ar", "en"):
            html, text = self.es.render("verify_email", lang, code="123456")
            self.assertIn("123456", text)
            self.assertIn("dir=", html)
            self.assertIn("Seertify", html)

    def test_arabic_template_is_rtl(self):
        html, _ = self.es.render("welcome", "ar", name="سارة")
        self.assertIn('dir="rtl"', html)
        self.assertIn("سارة", html)


if __name__ == "__main__":
    unittest.main()
