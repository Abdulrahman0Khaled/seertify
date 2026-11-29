"""Offline tests for AIService's native PDF OCR accounting and cache boundary."""
import base64
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ai_service import AIConfig, AIService


PDF_A = b"%PDF-1.7\nsource A"
PDF_B = b"%PDF-1.7\nsource B"
OCR_DATA = {"pages": [{"page_number": 1, "text": "Synthetic OCR text 0123"}], "warnings": []}


def provider_response(data=OCR_DATA, usage=None, finish="stop"):
    result = {"choices": [{"finish_reason": finish, "message": {"role": "assistant",
              "content": json.dumps(data, ensure_ascii=False)}}]}
    if usage is not None:
        result["usage"] = usage
    return result


class RecordingMonitor:
    def __init__(self): self.events = []
    def event(self, name, **kwargs):
        self.events.append((name, kwargs))
        return "synthetic-event-id"
    def admit(self, _scope, **_kwargs): return None
    def provider_succeeded(self, _scope): pass
    def provider_failed(self, *_args): pass


class ResumeOCRServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "ai.sqlite3"
        base = AIConfig(provider="openrouter", api_key="fake-provider-key", model="google/gemini-3.8-flash",
                        daily_tokens=200_000, daily_usd=1.0, daily_calls=20)
        self.monitor = RecordingMonitor()
        self.service = AIService(self.db, config=base, monitor=self.monitor)
        self.env = patch.dict("os.environ", {
            "RESUME_OCR_ENABLED": "true", "RESUME_OCR_MODEL": "google/gemini-3.8-flash",
            "RESUME_OCR_MAX_PAGES": "3", "RESUME_OCR_INPUT_TOKEN_RESERVATION": "16384",
            "RESUME_OCR_MAX_OUTPUT_TOKENS": "256", "RESUME_OCR_MAX_PROMPT_PRICE": "1",
            "RESUME_OCR_MAX_COMPLETION_PRICE": "5", "RESUME_OCR_CACHE_TTL_SECONDS": "3600",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def ocr(self, service=None, user="alice", blob=PDF_A, pages=None, filename="private-resume-name.pdf", **kwargs):
        return (service or self.service).ocr_resume_document(
            user, blob, filename, [1] if pages is None else pages, **kwargs)

    def test_budget_blocks_before_any_provider_wire_call(self):
        tight = AIService(self.db, config=replace(self.service._config(), daily_tokens=10), monitor=self.monitor)
        with patch.object(tight, "_post") as post:
            result = self.ocr(tight)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "budget")
        post.assert_not_called()
        self.assertEqual(tight.status("alice")["usage"], {"tokens": 0, "usd": 0.0, "calls": 0})

    def test_invalid_or_unordered_pages_fail_before_provider_call(self):
        with patch.object(self.service, "_post") as post:
            cases = [([], "OCR_PAGE_LIMIT"), ([2, 1], "OCR_PAGE_LIMIT"), ([1, 1], "OCR_PAGE_LIMIT"),
                     ([1, 2, 3, 4], "OCR_PAGE_LIMIT"), ([0], "OCR_PAGE_LIMIT"), ([True], "OCR_PAGE_LIMIT")]
            for pages, code in cases:
                with self.subTest(pages=pages):
                    result = self.ocr(pages=pages)
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["code"], code)
        post.assert_not_called()

    def test_incomplete_page_response_is_rejected(self):
        bad = {"pages": [{"page_number": 3, "text": "wrong page"}], "warnings": []}
        with patch.object(self.service, "_post", return_value=provider_response(bad)) as post:
            result = self.ocr(pages=[1])
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "OCR_INVALID_RESPONSE")
        self.assertEqual(post.call_count, 1)

    def test_missing_usage_keeps_full_reservation_and_success_is_cached(self):
        with patch.object(self.service, "_post", return_value=provider_response()) as post:
            first = self.ocr()
            second = self.ocr(filename="changed-name-is-not-cache-input.pdf")
        self.assertTrue(first["ok"])
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(post.call_count, 1)
        self.assertFalse(first["usage"]["cost_known"])
        self.assertEqual(first["usage"]["reserved_tokens"], 16384 + 256)
        self.assertEqual(self.service.status("alice")["usage"]["tokens"], 16384 + 256)

    def test_cache_is_per_user_and_can_clear_one_source_without_clearing_others(self):
        with patch.object(self.service, "_post", return_value=provider_response()) as post:
            alice_a = self.ocr(user="alice", blob=PDF_A)
            alice_a_cached = self.ocr(user="alice", blob=PDF_A)
            alice_b = self.ocr(user="alice", blob=PDF_B)
            bob_a = self.ocr(user="bob", blob=PDF_A)
            self.assertTrue(alice_a_cached["cached"])
            self.assertFalse(alice_b["cached"])
            self.assertFalse(bob_a["cached"])
            sha_a = __import__("hashlib").sha256(PDF_A).hexdigest()
            self.assertEqual(self.service.clear_document_cache("alice", sha_a), 1)
            alice_a_again = self.ocr(user="alice", blob=PDF_A)
            alice_b_still_cached = self.ocr(user="alice", blob=PDF_B)
            bob_a_still_cached = self.ocr(user="bob", blob=PDF_A)
        self.assertFalse(alice_a_again["cached"])
        self.assertTrue(alice_b_still_cached["cached"])
        self.assertTrue(bob_a_still_cached["cached"])
        self.assertEqual(post.call_count, 4)
        from ai_service import AIError
        with self.assertRaises(AIError):
            self.service.clear_document_cache("alice", "not-a-sha")

    def test_telemetry_contains_only_document_metadata_not_pdf_text_or_filename(self):
        with patch.object(self.service, "_post", return_value=provider_response()) as post:
            result = self.ocr()
        self.assertTrue(result["ok"])
        events = json.dumps(self.monitor.events, ensure_ascii=False)
        self.assertNotIn(base64.b64encode(PDF_A).decode(), events)
        self.assertNotIn(PDF_A.decode("latin1"), events)
        self.assertNotIn("Synthetic OCR text", events)
        self.assertNotIn("private-resume-name.pdf", events)
        requests = [kwargs["data"] for name, kwargs in self.monitor.events if name == "llm.request"]
        self.assertEqual(len(requests), 1)
        request_data = requests[0]
        self.assertEqual(request_data["source_sha256"], __import__("hashlib").sha256(PDF_A).hexdigest())
        self.assertEqual(request_data["document_bytes"], len(PDF_A))
        self.assertEqual(request_data["page_count"], 1)
        self.assertEqual(request_data["content_type"], "application/pdf")
        self.assertNotIn("input", request_data)
        responses = [kwargs["data"] for name, kwargs in self.monitor.events if name == "llm.response"]
        self.assertEqual(responses[0], {"operation": "resume_ocr", "attempt": 1,
                                        "usage": None, "duration_ms": responses[0]["duration_ms"],
                                        "page_count": 1})
        post.assert_called_once()

    def test_unsupported_pdf_model_fails_with_clear_code_before_provider_call(self):
        unsupported = AIService(self.db, config=replace(self.service._config(), model="deepseek/deepseek-v4"),
                                monitor=self.monitor)
        with patch.dict("os.environ", {"RESUME_OCR_MODEL": "deepseek/deepseek-v4"}):
            with patch.object(unsupported, "_post") as post:
                result = self.ocr(unsupported)
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "OCR_MODEL_REQUIRED")
        post.assert_not_called()

    def test_reported_usage_reconciles_reservation_and_zero_input_does_not_release_it(self):
        measured = {"prompt_tokens": 300, "completion_tokens": 100, "cost": 0.001}
        with patch.object(self.service, "_post", return_value=provider_response(usage=measured)):
            result = self.ocr()
        self.assertTrue(result["usage"]["cost_known"])
        self.assertEqual(self.service.status("alice")["usage"]["tokens"], 400)
        self.assertEqual(self.service.status("alice")["usage"]["usd"], 0.001)
        with patch.object(self.service, "_post", return_value=provider_response(usage={
                "prompt_tokens": 0, "completion_tokens": 0, "cost": 0})):
            unknown = self.ocr(user="bob")
        self.assertFalse(unknown["usage"]["cost_known"])
        self.assertEqual(self.service.status("bob")["usage"]["tokens"], 16640)


if __name__ == "__main__":
    unittest.main()
