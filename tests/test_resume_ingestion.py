import io
import unittest
from unittest.mock import patch
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from resume_documents import DocumentError
from resume_ingestion import ingest_pdf_hybrid, preflight_pdf


def pdf_with_pages(texts):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii", "replace"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class FakeOCR:
    def __init__(self, response=None):
        self.response = response
        self.calls = []

    def ocr_resume_document(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.response


class ResumeIngestionTests(unittest.TestCase):
    def test_preflight_requests_only_sparse_pages_and_returns_sanitized_subset(self):
        blob = pdf_with_pages(["A sufficiently long locally extracted text layer for page one.", ""])
        result = preflight_pdf(blob)
        self.assertEqual(result["requested_pages"], [2])
        self.assertIn("sufficiently long", result["pages"][0]["text"])
        self.assertTrue(result["ocr_pdf_blob"].startswith(b"%PDF-"))
        self.assertEqual(result["source_sha256"], __import__("hashlib").sha256(blob).hexdigest())

    def test_mixed_pdf_keeps_native_and_ocr_text_and_original_bytes(self):
        blob = pdf_with_pages(["Maya Salem | Data Analyst | maya@example.com", ""])
        ocr = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 2, "text": "Experience\nAcme | Analyst\nBuilt Python APIs"}],
                                          "warnings": []}, "usage": {"charged": True, "input_tokens": 10},
                           "provider": "test", "model": "mock"})
        result = ingest_pdf_hybrid(blob, "source.pdf", user_id="user-a", ocr_service=ocr)
        self.assertEqual(result["source_blob"], blob)
        self.assertEqual(result["source"]["sha256"], __import__("hashlib").sha256(blob).hexdigest())
        self.assertIn("Maya Salem", result["extraction"]["text"])
        self.assertIn("Built Python APIs", result["extraction"]["text"])
        self.assertEqual(ocr.calls[0][0][3], [2])
        self.assertEqual(ocr.calls[0][0][2], "resume.pdf")
        self.assertTrue(all(item["status"] == "extracted_unconfirmed" for item in result["document"]["evidence"]))
        self.assertTrue(all(item["source_id"] == result["source"]["sha256"] for item in result["document"]["evidence"]))
        self.assertNotIn("[Page 1]", result["extraction"]["text"])
        self.assertEqual(result["source"]["ocr_provider"], "test")
        self.assertEqual(result["extraction"]["ocr_model"], "mock")
        self.assertTrue(any("unconfirmed" in warning for warning in result["extraction"]["warnings"]))

    def test_no_sparse_pages_skips_external_call(self):
        blob = pdf_with_pages(["Maya Salem | Data Analyst | maya@example.com"])
        ocr = FakeOCR()
        result = ingest_pdf_hybrid(blob, "source.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(ocr.calls, [])
        self.assertFalse(result["ocr"]["used"])
        self.assertEqual(result["source_blob"], blob)

    def test_external_mode_requests_every_page(self):
        blob = pdf_with_pages(["First page text", "Second page text"])
        result = preflight_pdf(blob, force_external=True)
        self.assertEqual(result["requested_pages"], [1, 2])

    def test_all_scanned_pages_are_imported_from_ocr(self):
        blob = pdf_with_pages(["", ""])
        ocr = FakeOCR({"ok": True, "data": {"pages": [
            {"page_number": 1, "text": "Maya Salem Data Analyst"},
            {"page_number": 2, "text": "Experience Acme Analyst Built Python APIs"}],
            "warnings": []}, "usage": {"charged": True}})
        result = ingest_pdf_hybrid(blob, "scan.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(result["ocr"]["pages"], [1, 2])
        self.assertIn("Maya Salem", result["extraction"]["text"])
        self.assertIn("Built Python APIs", result["extraction"]["text"])
        self.assertTrue(all(e["status"] == "extracted_unconfirmed" for e in result["document"]["evidence"]))

    def test_bad_page_coverage_is_rejected_without_import_result(self):
        blob = pdf_with_pages([""])
        ocr = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 2, "text": "Extra"}], "warnings": []}, "usage": {"charged": True}})
        with self.assertRaises(DocumentError) as caught:
            ingest_pdf_hybrid(blob, "source.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(caught.exception.code, "OCR_PAGE_MISMATCH")
        self.assertEqual(caught.exception.usage, {"charged": True})

    def test_service_error_with_string_message_preserves_top_level_code_and_usage(self):
        blob = pdf_with_pages([""])
        ocr = FakeOCR({"ok": False, "data": None, "code": "OCR_UNAVAILABLE",
                       "error": "External OCR could not complete the document.",
                       "usage": {"charged": False, "cost_known": True}})
        with self.assertRaises(DocumentError) as caught:
            ingest_pdf_hybrid(blob, "scan.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(caught.exception.code, "OCR_UNAVAILABLE")
        self.assertEqual(caught.exception.status, 503)
        self.assertEqual(caught.exception.usage, {"charged": False, "cost_known": True})

    def test_safe_failure_maps_budget_and_missing_configuration(self):
        for code, status in (("budget", 429), ("OCR_NOT_CONFIGURED", 503),
                             ("OCR_MODEL_REQUIRED", 503), ("OCR_DISABLED", 503),
                             ("OCR_DEPENDENCY_UNAVAILABLE", 503)):
            with self.subTest(code=code):
                ocr = FakeOCR({"ok": False, "code": code, "error": "safe generic failure",
                               "usage": {"charged": False}})
                with self.assertRaises(DocumentError) as caught:
                    ingest_pdf_hybrid(pdf_with_pages([""]), "scan.pdf", user_id="u", ocr_service=ocr)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.status, status)

    def test_local_parser_gets_plain_page_order_and_native_text_is_not_duplicated(self):
        blob = pdf_with_pages(["Native name"])
        response = {"ok": True, "data": {"pages": [{"page_number": 1, "text": "Native name\nOCR continuation"}],
                                          "warnings": ["Check faint text."]},
                    "usage": {"charged": True}, "provider": "test", "model": "mock"}
        from resume_documents import ingest_document as real_ingest
        captured = {}

        def capture(content, filename):
            captured["text"] = content.decode()
            return real_ingest(content, filename)

        with patch("resume_ingestion.ingest_document", side_effect=capture):
            result = ingest_pdf_hybrid(blob, "scan.pdf", user_id="u", ocr_service=FakeOCR(response))
        self.assertNotIn("[Page", captured["text"])
        self.assertEqual(captured["text"].count("Native name"), 1)
        self.assertIn("OCR continuation", captured["text"])
        self.assertIn("Check faint text.", result["extraction"]["warnings"])

    def test_repeated_ocr_headings_are_preserved_and_model_identifier_keeps_slashes(self):
        blob = pdf_with_pages(["Native title"])
        response = {"ok": True, "data": {"pages": [{"page_number": 1,
                    "text": "Native title\nSenior Engineer\nSenior Engineer"}], "warnings": []},
                    "usage": {"charged": True}, "provider": "google", "model": "google/gemini-2.5-flash:latest"}
        result = ingest_pdf_hybrid(blob, "scan.pdf", user_id="u", ocr_service=FakeOCR(response))
        text = result["extraction"]["text"]
        self.assertEqual(text.count("Senior Engineer"), 2)
        self.assertEqual(result["ocr"]["model"], "google/gemini-2.5-flash:latest")

    def test_downstream_import_failure_keeps_usage(self):
        blob = pdf_with_pages([""])
        ocr = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 1, "text": "Some OCR text"}],
                                          "warnings": []}, "usage": {"charged": True}})
        with patch("resume_ingestion.ingest_document", side_effect=DocumentError("private detail", 500, "BAD_PARSE")):
            with self.assertRaises(DocumentError) as caught:
                ingest_pdf_hybrid(blob, "scan.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(caught.exception.code, "BAD_PARSE")
        self.assertEqual(caught.exception.status, 422)
        self.assertEqual(caught.exception.usage, {"charged": True})

    def test_page_text_limits_and_bad_pdf_are_rejected(self):
        blob = pdf_with_pages([""])
        ocr = FakeOCR({"ok": True, "data": {"pages": [{"page_number": 1, "text": "x" * 20001}], "warnings": []}})
        with self.assertRaises(DocumentError) as caught:
            ingest_pdf_hybrid(blob, "source.pdf", user_id="u", ocr_service=ocr)
        self.assertEqual(caught.exception.code, "OCR_TEXT_LIMIT")
        with self.assertRaises(DocumentError) as invalid:
            preflight_pdf(b"not pdf")
        self.assertEqual(invalid.exception.code, "TYPE_MISMATCH")

    def test_encrypted_pdf_rejected_before_provider_call(self):
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        writer.encrypt("password")
        stream = io.BytesIO()
        writer.write(stream)
        with self.assertRaises(DocumentError) as caught:
            preflight_pdf(stream.getvalue())
        self.assertEqual(caught.exception.code, "PDF_ENCRYPTED")


if __name__ == "__main__":
    unittest.main()
