"""Offline contract tests for provider PDF transports; no provider calls are made."""
import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

try:
    import google.genai
    from httpx import Response
    HAS_GEMINI_SDK = True
except ImportError:
    HAS_GEMINI_SDK = False

import ai_service
import resume_ocr_transport as transport


PDF = b"%PDF-1.7\nsynthetic fixture"
SCHEMA = {"type": "object", "properties": {"pages": {"type": "array", "items": {"type": "object"}}},
          "required": ["pages"], "additionalProperties": False}


def config(**overrides):
    values = {
        "api_key": "fake-key-never-used", "model": "gemini-3.8-flash", "timeout_seconds": 7,
        "max_response_bytes": 100_000, "max_output_tokens": 3_200,
        "prompt_price_per_million": 0.75, "completion_price_per_million": 3.75,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class ResumeOCRTransportTests(unittest.TestCase):
    def test_openrouter_payload_uses_native_pdf_and_bounded_structured_output(self):
        cfg = config()
        payload = transport.openrouter_document_payload(cfg, "system rules", "extract", SCHEMA, PDF, 1500)
        self.assertEqual(payload["model"], cfg.model)
        self.assertEqual(payload["messages"][0], {"role": "system", "content": "system rules"})
        self.assertEqual(payload["messages"][1]["content"], [
            {"type": "file", "file": {"filename": "resume.pdf",
                                          "file_data": "data:application/pdf;base64," + base64.b64encode(PDF).decode()}},
            {"type": "text", "text": "extract"},
        ])
        self.assertEqual(payload["response_format"], {"type": "json_schema", "json_schema": {
            "name": "resume_extraction", "strict": True, "schema": SCHEMA}})
        self.assertEqual(payload["plugins"], [{"id": "file-parser", "pdf": {"engine": "native"}}])
        self.assertEqual(payload["provider"], {
            "require_parameters": True, "sort": "price", "allow_fallbacks": False,
            "data_collection": "deny",
            "max_price": {"prompt": 0.75, "completion": 3.75, "request": 0},
        })
        self.assertNotIn("tools", payload)
        self.assertEqual(payload["max_tokens"], 1500)

    def test_invalid_pdf_and_limits_reject_before_provider_call(self):
        for raw in (b"not pdf", b"", None):
            with self.subTest(raw=raw), self.assertRaises(ai_service.AIError) as raised:
                transport.openrouter_document_payload(config(), "s", "p", SCHEMA, raw, 10)
            self.assertEqual(raised.exception.code, "invalid_input")
        oversize = b"%PDF-" + b"x" * transport.MAX_PDF_BYTES
        with self.assertRaises(ai_service.AIError) as raised:
            transport.openrouter_document_payload(config(), "s", "p", SCHEMA, oversize, 10)
        self.assertEqual(raised.exception.status, 413)
        for bad_limit in (True, 0, 8001):
            with self.subTest(limit=bad_limit), self.assertRaises(ai_service.AIError):
                transport.openrouter_document_payload(config(), "s", "p", SCHEMA, PDF, bad_limit)
        limited = transport.openrouter_document_payload(config(max_output_tokens=12), "s", "p", SCHEMA, PDF, 20)
        self.assertEqual(limited["max_tokens"], 12)

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_gemini_call_contract_and_usage_estimate(self):
        captured = {}
        answer = {"pages": [{"page_number": 1, "text": "synthetic"}], "warnings": []}

        class FakeClient:
            def __init__(self, *, api_key, http_options):
                captured["client"] = {"api_key": api_key, "http_options": http_options}
                self.interactions = self
                self.sdk_configuration = SimpleNamespace(retry_config=object())
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def create(self, **kwargs):
                captured["request"] = kwargs
                return SimpleNamespace(status="completed", output_text=json.dumps(answer), errors=[],
                                       usage=SimpleNamespace(total_input_tokens=258, total_output_tokens=100,
                                                             total_thought_tokens=12))

        with patch("google.genai.Client", FakeClient):
            data, usage = transport.gemini_document_call(config(), "rules", "extract", SCHEMA, PDF, 1200)
        self.assertEqual(data, answer)
        self.assertEqual(captured["client"], {"api_key": "fake-key-never-used", "http_options": {
            "timeout": 7000, "retry_options": {"attempts": 1}}})
        req = captured["request"]
        self.assertEqual(req["model"], "gemini-3.8-flash")
        self.assertEqual(req["input"], [
            {"type": "document", "data": base64.b64encode(PDF).decode(), "mime_type": "application/pdf"},
            {"type": "text", "text": "extract"},
        ])
        self.assertEqual(req["system_instruction"], "rules")
        self.assertEqual(req["response_format"], {"type": "text", "mime_type": "application/json", "schema": SCHEMA})
        self.assertEqual(req["generation_config"], {"temperature": 0, "max_output_tokens": 1200,
                                                     "thinking_level": "low", "thinking_summaries": "none"})
        self.assertIs(req["store"], False)
        self.assertNotIn("tools", req)
        self.assertEqual(usage, {"prompt_tokens": 258, "completion_tokens": 112,
                                 "cost": (258 * 0.75 + 112 * 3.75) / 1_000_000,
                                 "cost_is_estimate": True})

    def _call_with_interaction(self, interaction, **cfg):
        class FakeClient:
            def __init__(self, **_kwargs):
                self.interactions = self
                self.sdk_configuration = SimpleNamespace(retry_config=object())
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def create(self, **_kwargs): return interaction
        with patch("google.genai.Client", FakeClient):
            return transport.gemini_document_call(config(**cfg), "s", "p", SCHEMA, PDF, 100)

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_unknown_or_invalid_usage_is_none_not_zero(self):
        variants = [None,
                    SimpleNamespace(total_input_tokens=0, total_output_tokens=2, total_thought_tokens=None),
                    SimpleNamespace(total_input_tokens=12, total_output_tokens=2, total_thought_tokens=-1),
                    SimpleNamespace(total_input_tokens=True, total_output_tokens=2, total_thought_tokens=0),
                    SimpleNamespace(total_input_tokens=12, total_output_tokens=None, total_thought_tokens=0)]
        for usage in variants:
            with self.subTest(usage=usage):
                interaction = SimpleNamespace(status="completed", output_text='{"pages":[],"warnings":[]}',
                                              errors=[], usage=usage)
                _data, measured = self._call_with_interaction(interaction)
                self.assertIsNone(measured)

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_rejects_nonterminal_statuses_and_bad_output(self):
        for status in ("in_progress", "requires_action", "failed", "cancelled", "queued", "IDLE"):
            with self.subTest(status=status), self.assertRaises(ai_service.AIError) as raised:
                self._call_with_interaction(SimpleNamespace(status=status, output_text='{}', errors=[], usage=None))
            self.assertEqual(raised.exception.code, "upstream_unavailable")
        with self.assertRaises(ai_service.AIError) as raised:
            self._call_with_interaction(SimpleNamespace(status="incomplete", output_text='{}', errors=[], usage=None))
        self.assertEqual(raised.exception.code, "invalid_response")
        for response in ("", "not json", "[]", '{"bad":NaN}'):
            with self.subTest(response=response), self.assertRaises(ai_service.AIError) as raised:
                self._call_with_interaction(SimpleNamespace(status="COMPLETED", output_text=response, errors=[], usage=None))
            self.assertEqual(raised.exception.code, "invalid_response")

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_response_limit_and_status_error_mapping_hide_remote_body(self):
        with self.assertRaises(ai_service.AIError) as raised:
            self._call_with_interaction(SimpleNamespace(status="completed", output_text='{"pages":[]} ' * 10,
                                                        errors=[], usage=None), max_response_bytes=20)
        self.assertEqual(raised.exception.code, "upstream_limit")

        class Unauthorized(Exception):
            status_code = 401
        class ErrorClient:
            def __init__(self, **_kwargs):
                self.interactions = self
                self.sdk_configuration = SimpleNamespace(retry_config=object())
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def create(self, **_kwargs): raise Unauthorized("remote response must not be forwarded")
        with patch("google.genai.Client", ErrorClient), self.assertRaises(ai_service.AIError) as raised:
            transport.gemini_document_call(config(), "s", "p", SCHEMA, PDF, 100)
        self.assertEqual(raised.exception.code, "upstream_auth")
        self.assertNotIn("remote response", str(raised.exception))

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_installed_sdk_deserializes_completed_interaction_and_request_contract(self):
        """Exercise google-genai's real response model with a mocked HTTP wire."""
        answer = {"pages": [{"page_number": 1, "text": "SDK parsed"}], "warnings": []}
        captured = {}

        def send(_client, request, **_kwargs):
            captured["request"] = request
            return Response(200, request=request, headers={"content-type": "application/json"}, json={
                "id": "test-interaction", "status": "completed",
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(answer)}]}],
                "usage": {"total_input_tokens": 258, "total_output_tokens": 100, "total_thought_tokens": 0},
            })

        with patch("httpx.Client.send", send):
            data, usage = transport.gemini_document_call(config(), "rules", "extract", SCHEMA, PDF, 1200)

        self.assertEqual(data, answer)
        self.assertEqual(usage["prompt_tokens"], 258)
        wire = json.loads(captured["request"].content)
        self.assertEqual(wire["store"], False)
        self.assertEqual(wire["generation_config"]["thinking_level"], "low")
        self.assertEqual(wire["generation_config"]["thinking_summaries"], "none")
        def find_type(value, expected):
            if isinstance(value, dict):
                if value.get("type") == expected:
                    return value
                for nested in value.values():
                    found = find_type(nested, expected)
                    if found is not None:
                        return found
            elif isinstance(value, list):
                for nested in value:
                    found = find_type(nested, expected)
                    if found is not None:
                        return found
            return None
        document_part = find_type(wire["input"], "document")
        self.assertIsNotNone(document_part)
        self.assertEqual(document_part["mime_type"], "application/pdf")
        self.assertEqual(document_part["data"], base64.b64encode(PDF).decode())

    @unittest.skipUnless(HAS_GEMINI_SDK, "Install requirements-ocr.txt for direct Gemini tests")
    def test_installed_sdk_does_not_retry_billable_document_attempt(self):
        for status in (429, 500, 503):
            calls = []
            def send(_client, request, **_kwargs):
                calls.append(1)
                return Response(status, request=request, headers={"content-type":"application/json"},
                                json={"error":{"code":status,"message":"synthetic"}})
            with self.subTest(status=status), patch("httpx.Client.send", send):
                with self.assertRaises(ai_service.AIError):
                    transport.gemini_document_call(config(), "s", "p", SCHEMA, PDF, 100)
                self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
