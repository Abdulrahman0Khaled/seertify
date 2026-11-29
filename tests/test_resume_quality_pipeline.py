"""Offline extraction, source-retention and fact-review acceptance journeys."""
import tests
import copy
import hashlib
import io
import unittest
from unittest.mock import MagicMock, Mock, patch

from resume_documents import DocumentError
from resume_ingestion import ingest_pdf_hybrid, preflight_pdf
from resume_model import make_evidence, validate_resume
from resume_quality import assess_text_quality, pdf_page_texts
from resume_store import ResumeError, ResumeStore
from tests.test_resume_ingestion import pdf_with_pages, FakeOCR
from tests import test_resume_routes as route_fixture


class TextQualityTests(unittest.TestCase):
    def test_clear_arabic_english_and_mixed_text_are_usable_without_asserting_truth(self):
        for text in ("Maya Salem software engineer builds reliable Python services.",
                     "سارة مهندسة برمجيات تعمل على بناء وتطوير الأنظمة الداخلية",
                     "سارة مهندسة Python services تعمل على APIs 2022"):
            with self.subTest(text=text):
                quality = assess_text_quality(text)
                self.assertFalse(quality["needs_ocr"])
                self.assertIn("factual truth", quality["limitations"][0])

    def test_non_sparse_corruption_fragmented_text_and_image_header_are_flagged(self):
        cases = [("Normal engineer text with (cid:123) inside a sufficiently long paragraph.", "replacement_or_cid_markers"),
                 ("a b c d e f g h i j k l m n o p q r s t u v w x y z", "fragmented_text"),
                 ("A sufficiently long paragraph with a control\x00character in its content.", "invalid_or_private_glyphs")]
        for text, code in cases:
            with self.subTest(code=code):
                result = assess_text_quality(text)
                self.assertTrue(result["needs_ocr"])
                self.assertIn(code, result["reasons"])
        self.assertTrue(assess_text_quality("Maya Salem | Software Engineer", has_images=True)["needs_ocr"])

    def test_per_page_local_failure_tries_layout_extractor_before_external_processing(self):
        page = MagicMock()
        page.extract_text.side_effect = ValueError("synthetic extraction failure")
        reader = Mock(pages=[page])
        alternate = "Maya Salem | Software Engineer | maya@example.invalid | Built Python services"
        context = MagicMock()
        context.__enter__.return_value.pages = [Mock(extract_text=Mock(return_value=alternate))]
        with patch("pdfplumber.open", return_value=context):
            result = pdf_page_texts(reader, b"%PDF-synthetic")
        self.assertEqual(result[0]["method"], "pdfplumber")
        self.assertFalse(result[0]["needs_ocr"])

    def test_garbled_long_native_page_routes_to_ocr_and_does_not_contaminate_result(self):
        blob = pdf_with_pages(["Maya Salem software engineer (cid:123) contact and work information."])
        preflight = preflight_pdf(blob)
        self.assertEqual(preflight["requested_pages"], [1])
        self.assertIn("replacement_or_cid_markers", preflight["pages"][0]["quality"]["reasons"])
        service = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 1, "text":
            "Maya Salem\nSoftware Engineer\nmaya@example.invalid\nBuilt Python services"}], "warnings": []},
            "usage": {"charged": True}})
        result = ingest_pdf_hybrid(blob, "source.pdf", user_id="synthetic", ocr_service=service)
        self.assertNotIn("cid:", result["extraction"]["text"])
        self.assertEqual(result["extraction"]["quality_assessment"]["status"], "usable")
        self.assertEqual(result["extraction"]["local_quality"]["status"], "needs_review")
        self.assertEqual(result["source_blob"], blob)

    def test_corrupt_ocr_is_rejected_with_usage_preserved(self):
        service = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 1, "text":
            "Engineer contact text with (cid:123) unreadable characters"}], "warnings": []}, "usage": {"charged": True}})
        with self.assertRaises(DocumentError) as caught:
            ingest_pdf_hybrid(pdf_with_pages([""]), "scan.pdf", user_id="synthetic", ocr_service=service)
        self.assertEqual(caught.exception.code, "OCR_LOW_QUALITY")
        self.assertTrue(caught.exception.usage["charged"])

    def test_readable_pdf_skips_ocr_and_mixed_pdf_sends_only_corrupt_page(self):
        native = "Maya Salem | Software Engineer | maya@example.invalid | Builds Python APIs"
        service = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 2, "text":
            "Experience\nDeveloped software services using Python"}], "warnings": []}, "usage": {"charged": True}})
        readable = ingest_pdf_hybrid(pdf_with_pages([native]), "text.pdf", user_id="synthetic", ocr_service=service)
        self.assertEqual(service.calls, [])
        self.assertEqual(readable["extraction"]["quality_assessment"]["status"], "usable")
        blob = pdf_with_pages([native, "A long and otherwise readable page with (cid:123) corruption in its text."])
        mixed = ingest_pdf_hybrid(blob, "mixed.pdf", user_id="synthetic", ocr_service=service)
        self.assertEqual(service.calls[0][0][3], [2])
        self.assertEqual(mixed["source_blob"], blob)
        self.assertEqual(mixed["source"]["sha256"], hashlib.sha256(blob).hexdigest())
        self.assertIn(native, mixed["extraction"]["text"])
        self.assertNotIn("cid:", mixed["extraction"]["text"])


class FactPipelineRoutesTests(unittest.TestCase):
    setUp = route_fixture.ResumeRoutesTests.setUp
    tearDown = route_fixture.ResumeRoutesTests.tearDown
    create = route_fixture.ResumeRoutesTests.create

    def test_complete_transcript_is_retained_after_reopening_and_editing_fields(self):
        raw = "Maya Salem\nSoftware Engineer\nmaya@example.invalid\nSummary\nBuilt Python services.\n" + "Original evidence line.\n" * 180
        response = self.client.post("/api/resumes/import", data={"file": (io.BytesIO(raw.encode()), "source.txt")})
        self.assertEqual(response.status_code, 201, response.json)
        item = response.json
        saved = self.client.get(f'/api/resumes/{item["id"]}').json
        extraction = saved["sources"][0]["extraction"]
        self.assertEqual(extraction["text"], raw)
        self.assertEqual(extraction["text_sha256"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertFalse(saved["fact_review"]["factual_truth_verified"])
        changed = copy.deepcopy(saved["document"])
        changed["basics"]["summary"] = "User-corrected professional summary."
        updated = self.client.patch(f'/api/resumes/{item["id"]}', json={"document": changed, "revision": 1})
        self.assertEqual(updated.status_code, 200, updated.json)
        self.assertEqual(updated.json["sources"][0]["extraction"]["text"], raw)
        self.assertTrue(all(ev["status"] != "verified" for ev in updated.json["document"]["evidence"]))

    def test_invalid_dates_block_confirmation_and_do_not_create_a_revision(self):
        document = copy.deepcopy(self.document)
        document["work"][0].update(startDate="2024", endDate="2020")
        item = self.create(document)
        url = f'/api/resumes/{item["id"]}'
        blocked = self.client.post(url + "/verify", json={"confirmed": True, "revision": 1})
        self.assertEqual(blocked.status_code, 422, blocked.json)
        self.assertEqual(blocked.json["code"], "FACT_REVIEW_REQUIRED")
        self.assertEqual(self.client.get(url).json["revision"], 1)
        fixed = copy.deepcopy(item["document"])
        fixed["work"][0]["endDate"] = "2025"
        self.assertEqual(self.client.patch(url, json={"document": fixed, "revision": 1}).status_code, 200)
        accepted = self.client.post(url + "/verify", json={"confirmed": True, "revision": 2})
        self.assertEqual(accepted.status_code, 200, accepted.json)
        self.assertFalse(accepted.json["fact_review"]["factual_truth_verified"])

    def test_source_text_corruption_is_detected_before_it_can_support_fact_review(self):
        import json
        store = ResumeStore(self.root / "users" / self.user["id"], self.user["id"])
        item = store.create(validate_resume({"basics": {"name": "Maya Salem"}}), source={
            "blob": b"original source", "filename": "source.txt", "format": "txt",
            "extraction": {"text": "Maya Salem original transcript"}})
        with store._connect() as connection:
            extraction = item["sources"][0]["extraction"]
            extraction["text"] = "A modified transcript"
            connection.execute("UPDATE resume_sources SET extraction=?", (json.dumps(extraction),))
        with self.assertRaises(ResumeError) as caught:
            store.get(item["id"])
        self.assertEqual(caught.exception.code, "SOURCE_TEXT_CORRUPT")

    def test_same_number_with_changed_metric_is_rejected_before_saving_proposal(self):
        document = validate_resume({"basics": {"summary": "Improved accuracy by 20%."}})
        document["evidence"] = make_evidence(document, "verified", "user")
        item = self.create(document)
        self.fake_ai.rewrite_resume_fragment.return_value = {"ok": True, "usage": {"charged": True},
            "data": {"proposed_text": "Improved revenue by 20%.", "reason": "rewrite", "questions": []}}
        url = f'/api/resumes/{item["id"]}'
        response = self.client.post(url + "/suggest", json={"revision": 1, "use_ai": True, "field_path": "basics.summary"})
        self.assertEqual(response.status_code, 422, response.json)
        self.assertIn("numeric_context_changed", response.json["validation"]["reasons"])
        self.assertTrue(response.json["usage"]["charged"])
        self.assertEqual(self.client.get(url).json["revision"], 1)
        self.assertEqual(self.client.get(url + "/suggest").json["suggestions"], [])

    def test_source_text_checksum_is_enforced_and_edited_ai_acceptance_is_rechecked(self):
        store = ResumeStore(self.root / "users" / self.user["id"], self.user["id"])
        doc = validate_resume({"basics": {"summary": "Built Python APIs"}})
        item = store.create(doc)
        with self.assertRaises(ResumeError):
            store.add_source(item["id"], blob=b"original", filename="source.txt", format="txt",
                extraction={"text": "Original transcript", "text_sha256": "0" * 64})
        suggestion = store.add_suggestion(item["id"], {"field_path": "basics.summary", "original_text": "Built Python APIs",
            "proposed_text": "Developed Python APIs", "reason": "clarity"})
        response = self.client.post(f'/api/resumes/{item["id"]}/suggestions/{suggestion["id"]}', json={
            "revision": 1, "decision": "accept", "proposed_text": "Developed Python APIs with a master's degree"})
        self.assertEqual(response.status_code, 422, response.json)
        self.assertEqual(store.get(item["id"])["revision"], 1)


if __name__ == "__main__":
    unittest.main()
