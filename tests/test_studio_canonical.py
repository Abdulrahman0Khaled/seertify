"""Real PDF/page-pixel acceptance for the immutable canonical renderer."""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageChops
from pypdf import PdfReader
import pypdfium2

from resume_documents import DocumentError
from resume_model import validate_resume
from studio_canonical import artifact_identity, build_artifact, engine_identity
from studio_model import from_resume, validate_studio_document


def canonical_fixture(language="ar", pages=2):
    base = validate_resume({"language": language, "basics": {"name": "Synthetic Canonical", "email": "canonical@example.test"}})
    doc = from_resume(base, "c" * 32)
    doc["layout"]["mode"] = "free"
    doc["sections"] = [{"id": "content", "title": "Synthetic content", "order": 0}]
    doc["pages"] = [{"id": f"page-{index+1}", "width": 794 if index == 0 else 650, "height": 1123} for index in range(pages)]
    doc["elements"] = []

    def element(id, text, y, *, page=1, kind="text", **style):
        value = {"id": id, "type": kind, "text": text, "page_id": f"page-{page}", "section_id": "content",
                 "reading_order": len(doc["elements"]), "layout": {"x": 48, "y": y, "width": 698 if page == 1 else 554, "height": 120},
                 "style": {"font_family": "IBM Plex Sans Arabic" if language == "ar" else "Arial", "font_size": 16,
                           "direction": "rtl" if language == "ar" else "ltr", **style}}
        doc["elements"].append(value)
        return value

    element("heading", "سارة الاختبار — Sara Example" if language == "ar" else "Alex Example — Canonical PDF", 48,
            font_size=28, font_weight=600, color="#14532d", align="right" if language == "ar" else "left")
    text = ("خِبْرَةٌ في تطوير Python وواجهات API؛ الرياض 2024، نسبة التحسن 20٪.\nهاتف +966 500 000 000 — sara@example.test"
            if language == "ar" else "Built reliable Python APIs in 2024, reducing latency by 20%.\nContact alex@example.test or +1 202 555 0100.")
    element("mixed", text, 200, line_height=1.6, padding=6, border_width=1, border_color="#cbd5e1")
    item = element("rich", "Python SQL\nArabic English", 380)
    item["rich_text"] = {"type": "doc", "content": [
        {"type": "bulletList", "content": [
            {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Python SQL", "marks": [{"type": "bold"}]}]}]},
            {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Arabic English", "marks": [{"type": "italic"}]}]}]}
        ]}
    ]}
    shape = element("shape", "", 650, kind="shape", background="#cffafe", border_width=2, border_color="#0891b2", border_radius=8)
    shape["layout"].update(width=220, height=80)
    image = Image.new("RGB", (24, 24), "#c026d3")
    stream = io.BytesIO(); image.save(stream, format="PNG"); image.close()
    picture = element("picture", "Synthetic sample image", 800, kind="image")
    picture["url"] = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
    picture["layout"].update(width=80, height=80)
    for index in range(2, pages + 1):
        paragraph = element(f"paragraph-{index}", ("Verified canonical page content. " * 35).strip(), 48, page=index,
                            font_family="Arial", direction="ltr", line_height=1.5, font_size=14)
        paragraph["layout"]["height"] = 700
    return validate_studio_document(doc)


class CanonicalRendererTests(unittest.TestCase):
    def test_nested_renderer_joins_queue_group_and_timeout_kills_only_child(self):
        from studio_documents import _worker
        process = Mock(returncode=0, pid=12345)
        process.communicate.side_effect = [subprocess.TimeoutExpired("render", 55), (b"{}", b"")]
        with patch.dict(os.environ, {"STUDIO_RENDER_CHILD": "1"}), patch("studio_documents.subprocess.Popen", return_value=process) as popen, patch("studio_documents.os.killpg") as killgroup:
            with self.assertRaises(DocumentError) as timeout:
                _worker({}, render=True)
            self.assertEqual(timeout.exception.code, "DOCUMENT_TIMEOUT")
            self.assertFalse(popen.call_args.kwargs["start_new_session"])
            process.kill.assert_called_once()
            killgroup.assert_not_called()
        process.communicate.side_effect = None
        process.communicate.return_value = (b"{}", b"")
        with patch.dict(os.environ, {"STUDIO_RENDER_CHILD": "1"}), patch("studio_documents.subprocess.Popen", return_value=process) as popen:
            _worker({}, render=False)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_pdf_bidi_run_order_preserves_shared_multiplicity_budget(self):
        from studio_documents import validate_visual_artifact
        doc = canonical_fixture(pages=1)
        doc["elements"] = [doc["elements"][0]]
        doc["elements"][0].update(type="text", text="وSQL sqlو")
        with patch("studio_documents._artifact_text", return_value="SQLو SQLو"):
            self.assertTrue(validate_visual_artifact(doc, b"synthetic", "pdf")["text_layer"])
        # Two source aliases cannot both be satisfied by one extracted token.
        with patch("studio_documents._artifact_text", return_value="SQLو"):
            with self.assertRaises(DocumentError) as missing:
                validate_visual_artifact(doc, b"synthetic", "pdf")
            self.assertEqual(missing.exception.code, "EXPORT_CONTENT_MISMATCH")
        doc["elements"][0]["text"] = "Hello خبرة"
        with patch("studio_documents._artifact_text", return_value="olleH ةربخ"):
            with self.assertRaises(DocumentError):
                validate_visual_artifact(doc, b"synthetic", "pdf")

    def test_identity_pins_revision_content_and_renderer(self):
        doc = canonical_fixture(pages=1)
        original = copy.deepcopy(doc)
        identity = artifact_identity(doc)
        self.assertEqual(identity, artifact_identity(copy.deepcopy(doc)))
        self.assertEqual(len(engine_identity()), 64)
        newer = copy.deepcopy(doc); newer["version_id"] += 1
        self.assertNotEqual(identity, artifact_identity(newer))
        changed = copy.deepcopy(doc); changed["elements"][0]["style"]["color"] = "#abcdef"
        self.assertNotEqual(identity, artifact_identity(changed))
        with patch("studio_canonical.engine_identity", return_value="different-engine"):
            self.assertNotEqual(identity, artifact_identity(doc))
        self.assertEqual(doc, original)

    def test_arabic_mixed_multiple_page_pdf_and_png_are_same_pixels(self):
        self._verify_fixture("ar", 2)

    def test_english_pdf_remains_searchable_and_supports_styling(self):
        self._verify_fixture("en", 1)

    def _verify_fixture(self, language, pages):
        doc = canonical_fixture(language, pages)
        original = copy.deepcopy(doc)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "artifact"
            manifest = build_artifact(doc, root)
            self.assertEqual(manifest["artifact_id"], artifact_identity(doc))
            self.assertEqual(manifest["version_id"], doc["version_id"])
            self.assertEqual(manifest["page_count"], pages)
            self.assertTrue(manifest["text_layer"])
            self.assertTrue(manifest["pixel_verified"])
            self.assertTrue(manifest["pdf_fonts"])
            self.assertTrue(all(font["embedded"] for font in manifest["pdf_fonts"]))
            self.assertTrue(manifest["font_resolutions"])
            self.assertTrue(all(len(font["file_sha256"]) == 64 for font in manifest["font_resolutions"]))
            if language == "ar":
                bundled = [font for font in manifest["font_resolutions"] if font["requested"] == "IBM Plex Sans Arabic"]
                self.assertTrue(bundled)
                self.assertTrue(all(font["source"] == "bundled" and not font["substituted"] for font in bundled))
            self.assertEqual(json.loads((root / "manifest.json").read_text()), manifest)
            reader = PdfReader(root / "document.pdf")
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
            self.assertIn("Python", extracted)
            self.assertIn("example.test", extracted)
            self.assertTrue(any(page.get("/Resources", {}).get("/Font") for page in reader.pages))
            if language == "ar":
                self.assertTrue(any("\u0600" <= char <= "\u06ff" for char in extracted))
            with pypdfium2.PdfDocument(root / "document.pdf") as source, Image.open(root / "document.png") as sheet:
                for index, entry in enumerate(manifest["pages"]):
                    page = source[index]
                    bitmap = page.render(scale=manifest["raster_scale"])
                    expected = bitmap.to_pil().convert("RGB")
                    try:
                        with Image.open(root / entry["file"]) as saved:
                            self.assertEqual(saved.size, (entry["pixel_width"], entry["pixel_height"]))
                            self.assertIsNone(ImageChops.difference(expected, saved.convert("RGB")).getbbox())
                        crop = sheet.crop((0, entry["offset_y"], entry["pixel_width"], entry["offset_y"] + entry["pixel_height"]))
                        self.assertIsNone(ImageChops.difference(expected, crop.convert("RGB")).getbbox())
                        crop.close()
                        self.assertEqual(entry["width"], doc["pages"][index]["width"])
                        self.assertEqual(entry["height"], doc["pages"][index]["height"])
                    finally:
                        expected.close(); bitmap.close(); page.close()
            for kind in ("pdf", "png"):
                entry = manifest[kind]
                self.assertEqual(hashlib.sha256((root / entry["file"]).read_bytes()).hexdigest(), entry["sha256"])
            with self.assertRaises(DocumentError) as conflict:
                build_artifact(doc, root)
            self.assertEqual(conflict.exception.code, "ARTIFACT_DIRECTORY_CONFLICT")
        self.assertEqual(doc, original)

    def test_raster_budget_is_checked_before_allocating_sheet(self):
        with tempfile.TemporaryDirectory() as temp, patch("studio_canonical.MAX_RASTER_PIXELS", 100):
            with self.assertRaises(DocumentError) as rejected:
                build_artifact(canonical_fixture(pages=1), Path(temp) / "artifact")
            self.assertEqual(rejected.exception.code, "PREVIEW_TOO_LARGE")

    def test_external_image_is_rejected_before_any_render_or_fetch(self):
        doc = canonical_fixture(pages=1)
        next(e for e in doc["elements"] if e["type"] == "image")["url"] = "https://127.0.0.1/private.png"
        with tempfile.TemporaryDirectory() as temp, patch("studio_documents.render_studio_document") as render:
            with self.assertRaises(ValueError):
                build_artifact(doc, Path(temp) / "artifact")
            render.assert_not_called()

    def test_graphic_cannot_be_silently_clipped_by_page_bounds(self):
        doc = canonical_fixture(pages=1)
        next(e for e in doc["elements"] if e["type"] == "image")["layout"]["x"] = 790
        with tempfile.TemporaryDirectory() as temp, patch("studio_documents.render_studio_document") as render:
            with self.assertRaises(DocumentError) as overflow:
                build_artifact(doc, Path(temp) / "artifact")
            self.assertEqual(overflow.exception.code, "LAYOUT_OVERFLOW")
            render.assert_not_called()


if __name__ == "__main__":
    unittest.main()
