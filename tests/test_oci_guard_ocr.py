import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfWriter
import requests

from ai_service import AIService
from oci_guard_ocr import process, status


def pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class GuardOCRTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.service = AIService(db_path=self.root / "ai.sqlite3")
        self.token = self.root / "token"
        self.token.write_text("synthetic-local-token")
        self.env = patch.dict(os.environ, {"OCI_GUARD_TOKEN_FILE": str(self.token),
            "OCI_OCR_DEFAULT_LANGUAGE": "ar", "OCI_OCR_USER_MONTHLY_UNITS": "10"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.directory.cleanup)

    def response(self, path, **kwargs):
        if path == "/api/catalog":
            return 200, [{"id": "pdf_ocr", "enabled": True, "used": 104, "pilot": 120}]
        return 200, {"result": {"pages": [{"page_number": 1,
            "text": "Synthetic CV: software engineer, Python and SQL experience."}]}}

    def test_mapping_cache_and_owner_isolation(self):
        with patch("oci_guard_ocr._request", side_effect=self.response) as remote:
            first = process(self.service, "alice", pdf(), [3])
            self.assertTrue(first["ok"])
            self.assertEqual(first["data"]["pages"][0]["page_number"], 3)
            again = process(self.service, "alice", pdf(), [3])
            self.assertTrue(again["cached"])
            self.assertEqual(remote.call_count, 2)
            other = process(self.service, "bob", pdf(), [3])
            self.assertFalse(other["cached"])
            self.assertEqual(remote.call_count, 4)

    def test_timeout_is_not_retried(self):
        def failing(path, **kwargs):
            if kwargs.get("blob") is not None:
                raise requests.Timeout("synthetic")
            return self.response(path, **kwargs)
        with patch("oci_guard_ocr._request", side_effect=failing) as remote:
            self.assertFalse(process(self.service, "alice", pdf(), [1])["ok"])
            self.assertEqual(process(self.service, "alice", pdf(), [1])["code"], "busy")
            self.assertEqual(remote.call_count, 2)

    def test_rejects_sizes_languages_and_mapping_before_dispatch(self):
        with patch("oci_guard_ocr._request") as remote:
            for blob, pages, language in [(b"%PDF-" + b"x" * (4*1024*1024), [1], "ar"),
                    (pdf(), [1, 2], "ar"), (pdf(), [1], "mixed"), (pdf(), [2, 1], "en")]:
                self.assertFalse(process(self.service, "alice", blob, pages, language_hint=language)["ok"])
            remote.assert_not_called()

    def test_less_than_five_units_disables_pdf(self):
        with patch("oci_guard_ocr._request", return_value=(200, [
                {"id": "pdf_ocr", "enabled": True, "used": 116, "pilot": 120}])):
            self.assertFalse(status()["enabled"])

    def test_blocked_guard_does_not_consume_user_quota(self):
        def blocked(path, **kwargs):
            return (403, {}) if kwargs.get("blob") is not None else self.response(path, **kwargs)
        with patch("oci_guard_ocr._request", side_effect=blocked):
            self.assertFalse(process(self.service, "alice", pdf(), [1])["ok"])
        with self.service._connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM oci_ocr_jobs").fetchone()[0], 0)

    def test_partial_page_result_retains_reservation(self):
        def invalid(path, **kwargs):
            return (200, {"result": {"pages": []}}) if kwargs.get("blob") is not None else self.response(path, **kwargs)
        with patch("oci_guard_ocr._request", side_effect=invalid):
            self.assertFalse(process(self.service, "alice", pdf(), [1])["ok"])
        with self.service._connect() as db:
            self.assertEqual(db.execute("SELECT state FROM oci_ocr_jobs").fetchone()[0], "unknown")

    def test_monthly_user_cap_and_cache_deletion_keep_billing_history(self):
        with patch.dict(os.environ, {"OCI_OCR_USER_MONTHLY_UNITS": "5"}), patch(
                "oci_guard_ocr._request", side_effect=self.response):
            self.assertTrue(process(self.service, "alice", pdf(), [1])["ok"])
            self.assertEqual(process(self.service, "alice", pdf(), [2])["code"], "budget_exceeded")
            self.assertEqual(self.service.clear_document_cache("alice"), 1)
            self.assertEqual(process(self.service, "alice", pdf(), [1])["code"], "busy")
