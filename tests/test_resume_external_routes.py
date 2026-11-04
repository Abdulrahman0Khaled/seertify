"""Hybrid ingestion journeys with real Flask/SQLite and mocked provider HTTP."""
import tests
import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from pypdf import PdfReader

import web_app
from ai_service import AIConfig, AIService
from resume_documents import DocumentError
from tests.test_resume_ingestion import pdf_with_pages
from tests import test_resume_routes as route_fixture
from tests.test_resume_ocr_service import RecordingMonitor, provider_response


class ResumeExternalRoutesTests(unittest.TestCase):
    setUp = route_fixture.ResumeRoutesTests.setUp
    tearDown = route_fixture.ResumeRoutesTests.tearDown

    def provider(self):
        directory = self.root / "users" / self.user["id"]
        directory.mkdir(parents=True, exist_ok=True)
        service = AIService(directory / "ai.sqlite3", monitor=RecordingMonitor(), config=AIConfig(
            provider="openrouter", model="google/gemini-3.8-flash", api_key="fake-test-only",
            daily_tokens=500_000, daily_usd=5, daily_calls=20))
        self.patches.append(patch.dict(os.environ, {"RESUME_OCR_ENABLED": "true",
            "RESUME_OCR_MODEL": "google/gemini-3.8-flash", "RESUME_OCR_MAX_PAGES": "5",
            "RESUME_OCR_INPUT_TOKEN_RESERVATION": "32000", "RESUME_OCR_MAX_OUTPUT_TOKENS": "8000"}))
        self.patches[-1].start()
        self.patches.append(patch.object(web_app, "_ai_service", return_value=service))
        self.patches[-1].start()
        return service

    def upload(self, blob, **options):
        return self.client.post("/api/resumes/import", data={
            "file": (io.BytesIO(blob), "private-synthetic.pdf"), **options})

    def test_mixed_pdf_only_sends_sparse_subset_then_keeps_original_and_unconfirmed_facts(self):
        service = self.provider()
        blob = pdf_with_pages(["Maya Salem | Engineer | maya@example.invalid", ""])
        data = {"pages": [{"page_number": 2, "text": "Experience\nEngineer | Synthetic Co\nBuilt Python APIs"}], "warnings": []}
        with patch.object(service, "_post", return_value=provider_response(data)) as wire:
            result = self.upload(blob, run_ocr="true", processing_mode="auto")
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(wire.call_count, 1)
        outgoing = wire.call_args.args[1]
        parts = outgoing["messages"][1]["content"]
        subset = base64.b64decode(parts[0]["file"]["file_data"].split(",", 1)[1])
        self.assertEqual(len(PdfReader(io.BytesIO(subset)).pages), 1)
        self.assertNotIn(b"Maya Salem", subset)
        self.assertIn('"original_page":2', parts[1]["text"])
        self.assertIn("Maya Salem", result.json["extraction"]["text"])
        self.assertIn("Built Python APIs", result.json["extraction"]["text"])
        self.assertEqual(result.json["extraction"]["ocr_model"], "google/gemini-3.8-flash")
        self.assertFalse(result.json["usage"]["cost_known"])
        self.assertTrue(all(e["status"] == "extracted_unconfirmed" for e in result.json["document"]["evidence"]))
        source = result.json["sources"][0]
        source_id = source.get("id") or source["source_id"]
        saved = self.client.get(f'/api/resumes/{result.json["id"]}/sources/{source_id}')
        self.assertEqual(saved.data, blob)
        # Delete removes the private OCR cache without a provider call or key lookup.
        removed = self.client.delete(f'/api/resumes/{result.json["id"]}')
        self.assertEqual(removed.status_code, 200, removed.json)
        with service._connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)

    def test_default_scanned_import_uses_ocr_and_local_mode_remains_available(self):
        service = self.provider()
        blob = pdf_with_pages([""])
        data = {"pages": [{"page_number": 1, "text": "Maya Salem\nEngineer\nmaya@example.invalid"}], "warnings": []}
        with patch.object(service, "_post", return_value=provider_response(data)) as wire:
            result = self.upload(blob)
            local = self.upload(blob, processing_mode="local")
        self.assertEqual(result.status_code, 201, result.json)
        self.assertTrue(result.json["extraction"]["ocr_used"])
        self.assertEqual(local.status_code, 422)
        self.assertEqual(local.json["code"], "OCR_UNAVAILABLE")
        wire.assert_called_once()

    def test_auto_text_pdf_needs_no_paid_call_but_external_mode_uses_all_pages(self):
        service = self.provider()
        blob = pdf_with_pages(["Maya Salem | Engineer | maya@example.invalid"])
        with patch.object(service, "_post", return_value=provider_response({"pages": [
            {"page_number": 1, "text": "Maya Salem | Engineer | maya@example.invalid"}], "warnings": []})) as wire:
            local = self.upload(blob, run_ocr="true", processing_mode="auto")
            self.assertEqual(local.status_code, 201, local.json)
            self.assertEqual(local.json["usage"], {"charged": False})
            wire.assert_not_called()
            external = self.upload(blob, run_ocr="true", processing_mode="external")
        self.assertEqual(external.status_code, 201, external.json)
        self.assertEqual(external.json["extraction"]["ocr_pages"], [1])
        wire.assert_called_once()

    def test_invalid_provider_page_coverage_saves_nothing_and_does_not_hide_charge(self):
        service = self.provider()
        with patch.object(service, "_post", return_value=provider_response({"pages": [
            {"page_number": 2, "text": "wrong page"}], "warnings": []})):
            result = self.upload(pdf_with_pages([""]), run_ocr="true")
        self.assertEqual(result.status_code, 502, result.json)
        self.assertEqual(result.json["code"], "OCR_INVALID_RESPONSE")
        self.assertTrue(result.json["usage"]["charged"])
        self.assertFalse(result.json["usage"]["cost_known"])
        self.assertEqual(self.client.get("/api/resumes").json["resumes"], [])

    def test_downstream_parse_failure_removes_orphan_ocr_cache(self):
        service = self.provider()
        data = {"pages": [{"page_number": 1, "text": "Maya Salem\nEngineer\nmaya@example.invalid"}], "warnings": []}
        with patch.object(service, "_post", return_value=provider_response(data)), patch(
                "resume_ingestion.ingest_document", side_effect=DocumentError("private text", 422, "INVALID_RESUME")):
            result = self.upload(pdf_with_pages([""]), run_ocr="true")
        self.assertEqual(result.status_code, 422, result.json)
        self.assertTrue(result.json["usage"]["charged"])
        self.assertNotIn("private text", result.get_data(as_text=True))
        with service._connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)

    def test_failed_store_after_ocr_preserves_usage_and_cleans_cache(self):
        from resume_store import ResumeStore, ResumeError
        service = self.provider()
        data = {"pages": [{"page_number": 1, "text": "Maya Salem\nEngineer\nmaya@example.invalid"}], "warnings": []}
        with patch.object(service, "_post", return_value=provider_response(data)), patch.object(
                ResumeStore, "create", side_effect=ResumeError("Resume quota exceeded", 413, "RESUME_QUOTA")):
            result = self.upload(pdf_with_pages([""]), run_ocr="true")
        self.assertEqual(result.status_code, 413, result.json)
        self.assertTrue(result.json["usage"]["charged"])
        self.assertEqual(self.client.get("/api/resumes").json["resumes"], [])
        with service._connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0], 0)

    def test_configuration_discovery_does_not_probe_provider(self):
        service = self.provider()
        with patch.object(service, "_post") as wire:
            available = self.client.get("/api/resumes/capabilities")
        self.assertEqual(available.status_code, 200)
        self.assertFalse(available.json["capabilities"]["ingest"]["external_ocr"]["requires_upload_choice"])
        wire.assert_not_called()

    def test_invalid_ai_configuration_does_not_disable_local_studio_capabilities(self):
        from ai_service import AIError
        with patch.object(web_app, "_ai_service", side_effect=AIError("configuration", "invalid setting")):
            result = self.client.get("/api/resumes/capabilities")
        self.assertEqual(result.status_code, 200, result.json)
        self.assertFalse(result.json["capabilities"]["ingest"]["ocr"])
        self.assertTrue(result.json["capabilities"]["render"]["docx"])

    def test_http_diagnostics_omit_resume_request_and_ocr_response_text(self):
        from web_observability import _request_body, _response_body
        with web_app.app.test_request_context("/api/resumes/import", method="POST", json={"text": "PRIVATE INPUT"}):
            response = web_app.app.json.response({"extraction": {"text": "PRIVATE OCR"}, "code": "ok"})
            logged = json.dumps({"input": _request_body(), "output": _response_body(response)})
        self.assertNotIn("PRIVATE INPUT", logged)
        self.assertNotIn("PRIVATE OCR", logged)
        self.assertIn("private resume data", logged)


if __name__ == "__main__":
    unittest.main()
