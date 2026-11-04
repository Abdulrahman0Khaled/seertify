"""Real installed SDK serializer/parser, synthetic HTTP transport; never network.

The reconstructed request predates this investigation. Neither it nor a passing
fixture proves the server accepted a request, or explains the historical 400.
"""
import copy
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import tests
import httpx
from jsonschema import Draft202012Validator, ValidationError

from ai_service import AIConfig, AIError, AIService, SCHEMAS, _gemini_response_schema

FIXTURES = Path(__file__).parent / "fixtures/gemini"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}


def interaction(data=None, **overrides):
    result = {"id": "synthetic-interaction", "created": "2026-10-21T00:00:00Z",
              "updated": "2026-10-21T00:00:00Z", "model": "gemini-3.8-flash",
              "object": "interaction", "status": "completed",
              "steps": [{"type": "model_output", "content": [
                  {"type": "text", "text": json.dumps(data or {"answer": "literal"})}]}],
              "usage": {"total_input_tokens": 10, "total_output_tokens": 5, "total_thought_tokens": 2}}
    result.update(overrides)
    return result


class GeminiInteractionsContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = AIConfig(provider="gemini", api_key="offline-synthetic-key", model="gemini-3.8-flash", max_attempts=1)
        from observability import Monitor
        self.service = AIService(Path(self.tmp.name) / "ai.sqlite3", config=self.config,
                                 monitor=Monitor(Path(self.tmp.name) / "monitor.sqlite3"))
        self.requests = []
        # A second guard catches accidental escape from the doubled SDK send.
        self.network_guard = patch("socket.create_connection", side_effect=AssertionError("Network forbidden"))
        self.network_guard.start()
        self.addCleanup(self.network_guard.stop)
        retry_sleep = patch("google.genai._gaos.utils.retries.time.sleep")
        retry_sleep.start()
        self.addCleanup(retry_sleep.stop)
        def send(client, request, *args, **kwargs):
            return self.send(client, request, *args, **kwargs)
        self.transport = patch.object(httpx.Client, "send", send)
        self.transport.start()
        self.addCleanup(self.transport.stop)
        self.response = interaction()
        self.status = 200
        self.headers = {}

    def send(self, client, request, *args, **kwargs):
        self.requests.append({"method": request.method, "url": str(request.url), "body": json.loads(request.content), "timeout": request.extensions.get("timeout")})
        return httpx.Response(self.status, json=self.response, headers=self.headers, request=request)

    def call(self, config=None):
        return self.service._call_gemini(config or self.config, "system", "synthetic input", SCHEMA, 100)

    def test_reconstructed_original_is_not_proven_invalid_by_published_contract(self):
        fixture = json.loads((FIXTURES / "reconstructed-builder-request.json").read_text())
        profile = json.loads((FIXTURES / "json-text-request-profile.json").read_text())
        Draft202012Validator(profile).validate(fixture["request"]["body"])
        self.assertTrue(profile["properties"]["generation_config"]["properties"]["temperature"]["deprecated"])
        self.assertIn("NOT a captured historical", fixture["provenance"])

    def test_bare_schema_rejected_by_strict_application_profile(self):
        fixture = json.loads((FIXTURES / "reconstructed-builder-request.json").read_text())
        body = copy.deepcopy(fixture["request"]["body"])
        body["response_format"] = body["response_format"]["schema"]
        profile = json.loads((FIXTURES / "json-text-request-profile.json").read_text())
        with self.assertRaises(ValidationError):
            Draft202012Validator(profile).validate(body)

    def test_actual_sdk_wire_and_steps_parser(self):
        data, usage = self.call()
        req = self.requests[0]
        self.assertEqual(req["url"], "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["body"]["response_format"], {"type": "text", "mime_type": "application/json", "schema": SCHEMA})
        self.assertEqual(req["body"]["generation_config"], {"max_output_tokens": 100})
        self.assertIs(req["body"]["store"], False)
        self.assertIs(req["body"]["background"], False)
        self.assertNotIn("tools", req["body"])
        self.assertEqual(req["timeout"]["read"], 35)
        Draft202012Validator(json.loads((FIXTURES / "json-text-request-profile.json").read_text())).validate(req["body"])
        self.assertEqual(data, {"answer": "literal"})
        self.assertEqual(usage["completion_tokens"], 7)

    def test_nested_array_bounds_do_not_expand_the_provider_grammar(self):
        schema = {"type": "object", "properties": {"rows": {
            "type": "array", "maxItems": 20, "description": "Candidate records.",
            "items": {"type": "array", "maxItems": 30,
                      "items": {"type": "string", "maxLength": 4000}}}}}
        before = copy.deepcopy(schema)
        self.service._call_gemini(self.config, "system", "synthetic input", schema, 100)
        wire = self.requests[0]["body"]["response_format"]["schema"]
        self.assertEqual(schema, before)
        self.assertEqual(wire, _gemini_response_schema(schema))
        self.assertNotIn("maxItems", wire["properties"]["rows"])
        self.assertNotIn("maxItems", wire["properties"]["rows"]["items"])
        self.assertIn("at most 20", wire["properties"]["rows"]["description"])
        self.assertEqual(wire["properties"]["rows"]["items"]["items"]["maxLength"], 4000)

    def test_over_bound_output_is_rejected_locally_after_provider_projection(self):
        before = copy.deepcopy(SCHEMAS["search_plan"])
        self.response = interaction({"positions": ["Engineer " + str(i) for i in range(5)],
                                     "keywords": [], "rationale": "Synthetic request."})
        result = self.service._run("search_plan", "schema-bound-test", {}, {}, "en")
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "invalid_response")
        self.assertEqual(len(self.requests), 1)
        wire = self.requests[0]["body"]["response_format"]["schema"]
        self.assertNotIn("maxItems", wire["properties"]["positions"])
        self.assertEqual(SCHEMAS["search_plan"], before)

    def test_rejects_non_completed_even_if_text_is_valid(self):
        for status in ("incomplete", "failed", "cancelled", "in_progress", "requires_action", "queued", None):
            with self.subTest(status=status):
                self.response = interaction(status=status)
                with self.assertRaises(AIError) as error:
                    self.call()
                self.assertEqual(error.exception.code, "invalid_response")

    def test_known_model_uses_supported_low_thinking_when_requested(self):
        self.call(replace(self.config, reasoning_enabled=False))
        config = self.requests[0]["body"]["generation_config"]
        self.assertEqual(config, {"max_output_tokens": 100, "thinking_level": "low"})
        Draft202012Validator(json.loads((FIXTURES / "json-text-request-profile.json").read_text())).validate(self.requests[0]["body"])

    def test_missing_and_malformed_output(self):
        fixtures = [interaction(steps=[]), interaction(steps=None), {},
                    interaction(steps=[{"type": "model_output", "content": [{"type": "text", "text": "{truncated"}]}]),
                    interaction(steps=[{"type": "model_output", "content": [{"type": "text", "text": ""}]}])]
        for fixture in fixtures:
            with self.subTest(fixture=fixture):
                self.response = fixture
                with self.assertRaises(AIError) as error:
                    self.call()
                self.assertEqual(error.exception.code, "invalid_response")

    def test_refuses_unrequested_function_call_even_with_completed_json(self):
        self.response = interaction()
        self.response["steps"].insert(0, {"type": "function_call", "id": "synthetic-tool", "name": "execute", "arguments": {}})
        with self.assertRaises(AIError) as error:
            self.call()
        self.assertEqual(error.exception.code, "invalid_response")

    def test_oversized_text_and_missing_usage(self):
        with self.assertRaises(AIError) as error:
            self.call(replace(self.config, max_response_bytes=5))
        self.assertEqual(error.exception.code, "upstream_limit")
        self.response = interaction(usage=None)
        self.assertIsNone(self.call()[1])

    def test_remote_400_and_symbolic_code_retained_privately(self):
        self.status = 400
        self.response = {"error": {"code": "parameter_unknown", "message": "synthetic secret@example.test", "details": [
            {"fieldViolations": [{"field": "generation_config.unknown", "description": "private"}]}]}}
        with self.assertRaises(AIError) as error:
            self.call()
        self.assertEqual(error.exception.status, 400)
        self.assertEqual(error.exception.code, "upstream_bad_request")
        self.assertEqual(error.exception.provider_diagnostic["remote_code"], "parameter_unknown")
        self.assertEqual(error.exception.provider_diagnostic["fields"], ["generation_config.unknown"])
        self.assertNotIn("secret", str(error.exception))
        self.assertNotIn("message", error.exception.provider_diagnostic)
        self.assertEqual(len(self.requests), 1)

    def test_no_sdk_retry_on_rate_limit_or_service_failure(self):
        for status, code in ((429, "rate_limited"), (503, "upstream_unavailable"), (403, "upstream_forbidden")):
            with self.subTest(status=status):
                self.requests.clear()
                self.status = status
                self.headers = {"Retry-After": "120"}
                self.response = {"error": {"code": status, "message": "synthetic rejection"}}
                with self.assertRaises(AIError) as error:
                    self.call()
                self.assertEqual(error.exception.code, code)
                self.assertEqual(error.exception.retry_seconds, 120)
                self.assertEqual(len(self.requests), 1)

    def test_timeout_has_no_fallback_or_retry(self):
        with patch.object(httpx.Client, "send", side_effect=httpx.ReadTimeout("offline secret")) as send:
            with self.assertRaises(AIError) as error:
                self.call()
        self.assertEqual(error.exception.code, "network")
        self.assertEqual(error.exception.status, 504)
        self.assertEqual(send.call_count, 1)
        self.assertNotIn("secret", str(error.exception))

    def test_synthetic_capture_preserves_remote_code_and_history_without_prompts(self):
        from tests.gemini_synthetic_diagnostics import capture_rejection
        body = {"model": self.config.model, "input": "private candidate narrative",
                "system_instruction": "private system", "response_format": {"schema": SCHEMA},
                "generation_config": {"max_output_tokens": 100}, "store": False, "background": False}
        req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/interactions", json=body,
                            headers={"x-goog-api-key": "synthetic-credential"})
        resp = httpx.Response(400, request=req, json={"error": {"code": "invalid_request", "message": "synthetic-credential alice@example.test"}})
        directory = Path(self.tmp.name) / "evidence"
        first = capture_rejection(directory, req, resp, ("synthetic-credential",))
        second = capture_rejection(directory, req, resp, ("synthetic-credential",))
        self.assertNotEqual(first, second)
        record = json.loads(first.read_text())
        self.assertEqual(record["provider_error"]["remote_code"], "invalid_request")
        self.assertNotIn("synthetic-credential", first.read_text())
        self.assertNotIn("alice@example.test", first.read_text())
        self.assertNotIn("private candidate narrative", first.read_text())
        self.assertEqual(first.stat().st_mode & 0o777, 0o600)

    def test_real_sdk_builder_rewrite_design_approval_persistence_and_reversion(self):
        from studio_builder import BuilderStore, extract_with_provider
        from studio_store import StudioStore
        from studio_agent import plan_document_edit, _OP_PROPERTIES, _STYLE_PROPERTIES
        from resume_model import validate_resume

        store = StudioStore(Path(self.tmp.name) / "workspace", "synthetic-user")
        builder = BuilderStore(store)
        original = validate_resume({"language": "en"})
        text = "Name: Mira Synthetic; Summary: Built Python services with a team. Engineer at Synthetic Labs."
        self.response = interaction({"fields": [
            {"path": "basics.name", "value": "Mira Synthetic"},
            {"path": "basics.summary", "value": "Built Python services with a team."}],
            "records": [{"section": "work", "fields": [{"key": "name", "value": "Synthetic Labs"}, {"key": "position", "value": "Engineer"}]}],
            "follow_up": "Which dates should be included?"})
        extracted = extract_with_provider(self.service, "synthetic-user", text, original)
        self.assertEqual(extracted["mode"], "provider_literal_extraction")
        self.assertFalse(original["basics"]["name"])
        approved = copy.deepcopy(original)
        for proposal in extracted["proposals"]:
            if proposal["path"].startswith("basics."):
                approved["basics"][proposal["path"].split(".")[1]] = proposal["value"]
            else:
                approved[proposal["path"]] = proposal["value"]
        draft = builder.save({"document": approved})
        item = builder.finish(draft["id"], draft["revision"])
        document = store.get(item["id"])
        target = next(e for e in document["elements"] if e["field_path"] == "basics.summary")
        def operation(**values):
            return {**dict.fromkeys(_OP_PROPERTIES), **values}
        self.response = interaction({"message": "Review the shorter wording.", "warnings": [], "operations": [
            operation(tool="replace_text", element_id=target["id"], text="Built Python services.", start=0, end=len(target["text"]))]})
        result = plan_document_edit(self.service, "synthetic-user", document, "Shorten the selected wording using only its evidence.",
            selection={"element_id": target["id"], "start": 0, "end": len(target["text"])})
        preview = store.preview(item["id"], document["version_id"], result["operations"], agent=True)
        self.assertEqual(store.get(item["id"]), document)
        updated = store.decision(item["id"], preview["proposal_id"], document["version_id"], apply=True)
        self.assertEqual(updated["content"]["basics"]["summary"], "Built Python services.")
        reverted = store.revert_change(item["id"], updated["version_id"], preview["proposal_id"], 0)
        self.assertEqual(reverted["content"]["basics"]["summary"], target["text"])
        targets = reverted["elements"][:2]
        self.response = interaction({"message": "Review the related design edits.", "warnings": [], "operations": [
            operation(tool="set_element_style", element_id=e["id"], style={**dict.fromkeys(_STYLE_PROPERTIES), "color": "#172554"}) for e in targets]})
        result = plan_document_edit(self.service, "synthetic-user", reverted, "Use an editorial treatment on these two specified elements; retain all wording.")
        preview = store.preview(item["id"], reverted["version_id"], result["operations"], agent=True)
        self.assertEqual(store.get(item["id"]), reverted)
        updated = store.decision(item["id"], preview["proposal_id"], reverted["version_id"], apply=True)
        self.assertEqual(StudioStore(store.resumes.workspace, "synthetic-user").get(item["id"]), updated)
        self.assertEqual(updated["content"], reverted["content"])
        self.assertEqual(len(self.requests), 3)
        profile = Draft202012Validator(json.loads((FIXTURES / "json-text-request-profile.json").read_text()))
        for req in self.requests:
            profile.validate(req["body"])
            Draft202012Validator.check_schema(req["body"]["response_format"]["schema"])

    def test_builder_provider_rejection_does_not_return_local_extraction(self):
        from studio_builder import extract_with_provider
        from resume_store import ResumeError
        self.status = 400
        self.response = {"error": {"code": "invalid_request", "message": "synthetic rejection"}}
        with self.assertRaises(ResumeError) as error:
            extract_with_provider(self.service, "synthetic-user", "Name: Mira Synthetic", {"language": "en"})
        self.assertEqual(error.exception.code, "BUILDER_AI_UNAVAILABLE")
        self.assertEqual(error.exception.provider_code, "upstream_bad_request")
        self.assertTrue(error.exception.usage["charged"])
        self.assertEqual(len(self.requests), 1)
        with self.service.monitor.connection() as db:
            event = json.loads(db.execute("SELECT data FROM events WHERE kind='llm.error' ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual(event["provider_diagnostic"]["remote_code"], "invalid_request")
        self.assertNotIn("synthetic rejection", json.dumps(event))

    def test_schema_invalid_builder_output_is_failure(self):
        from studio_builder import extract_with_provider
        from resume_store import ResumeError
        self.response = interaction({"fields": [], "records": []})  # missing follow_up
        with self.assertRaises(ResumeError) as error:
            extract_with_provider(self.service, "synthetic-user", "Name: Mira Synthetic", {"language": "en"})
        self.assertEqual(error.exception.provider_code, "invalid_response")
        self.assertEqual(len(self.requests), 1)


if __name__ == "__main__":
    unittest.main()
