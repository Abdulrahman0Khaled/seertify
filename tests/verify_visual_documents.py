#!/usr/bin/env python3
"""Standalone synthetic smoke of the visual resume import/reconstruction/export path.

Run from repository root with:
  .runtime/resume-venv/bin/python tests/verify_visual_documents.py

Uses in-memory English PDF, bilingual DOCX, and generated PNG fixtures. Only the
redacted synthetic result summary is written to docs/resume-studio/EXPORT_PROBE.json.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pytesseract

from resume_documents import DocumentError
from resume_model import validate_resume
from studio_documents import import_studio_document, reconstruct_document, render_studio_document
from studio_model import from_resume

OUT = Path("docs/resume-studio/EXPORT_PROBE.json")
FORMATS = ("pdf", "docx", "html", "json", "png")


def fixture(language: str) -> dict:
    arabic = language == "ar"
    return validate_resume({
        "language": language,
        "career_level": "mid",
        "basics": {
            "name": "ليلى اختبار" if arabic else "Alex Example",
            "label": "مهندسة برمجيات Python" if arabic else "Software Engineer",
            "email": "alex.synthetic@example.test",
            "phone": "+1 202 555 0100",
            "location": "الرياض" if arabic else "Austin",
            "summary": "خبرة في بناء واجهات آمنة" if arabic else "Builds secure web services",
            "url": "", "profiles": [],
        },
        "work": [{
            "name": "شركة افتراضية" if arabic else "Example Systems",
            "position": "مهندسة برمجيات" if arabic else "Software Engineer",
            "startDate": "2021-01", "endDate": "2024-06",
            "summary": "طورت خدمات Python" if arabic else "Developed Python services",
            "highlights": ["حسنت زمن الاستجابة بنسبة 20٪" if arabic else "Reduced response time by 20 percent"],
            "technologies": ["Python", "SQL"], "employment_type": "", "results": [],
        }],
        "education": [], "certificates": [],
        "skills": [{"name": "Python", "keywords": ["SQL"], "level": "", "category": ""}],
        "projects": [], "languages": [], "sections": [],
        "section_order": ["summary", "work", "education", "skills", "projects", "certificates", "languages"],
    })


def short_error(exc: Exception) -> dict:
    return {"status": "failed", "code": getattr(exc, "code", type(exc).__name__),
            "message": str(exc)[:240]}


def render_all(document: dict) -> dict:
    outputs = {}
    for fmt in FORMATS:
        try:
            item = render_studio_document(document, fmt)
            blob = item["blob"]
            check = {"status": item["validation"]["status"], "bytes": len(blob),
                     "signature_ok": (blob.startswith(b"%PDF-") if fmt == "pdf" else
                                      blob.startswith(b"PK") if fmt == "docx" else len(blob) > 0),
                     "checked_elements": item["validation"].get("checked_elements"),
                     "text_layer": item["validation"].get("text_layer"),
                     "warnings": item["validation"].get("warnings", [])}
            if fmt == "pdf":
                reader = PdfReader(io.BytesIO(blob))
                check["pages"] = len(reader.pages)
                extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
                check["pdf_text_has_synthetic_name"] = any(
                    token in extracted for token in ("Alex", "ليلى", "Example"))
                check["extracted_text_sha256"] = hashlib.sha256(extracted.encode()).hexdigest()
            elif fmt in {"html", "json"}:
                text = blob.decode("utf-8")
                check["contains_synthetic_name"] = any(
                    name in text for name in ("Alex Example", "ليلى اختبار", "Morgan Sample"))
                check["payload_sha256"] = hashlib.sha256(blob).hexdigest()
            elif fmt == "png":
                with Image.open(io.BytesIO(blob)) as image:
                    check["dimensions"] = list(image.size)
                    check["image_mode"] = image.mode
            outputs[fmt] = check
        except Exception as exc:
            outputs[fmt] = short_error(exc)
    return outputs


def make_png() -> bytes:
    image = Image.new("RGB", (1500, 1000), "white")
    draw = ImageDraw.Draw(image)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font = ImageFont.truetype(font_path, 46)
    small = ImageFont.truetype(font_path, 34)
    lines = [
        (80, 80, "Morgan Sample", font),
        (80, 160, "Software Engineer", small),
        (80, 230, "morgan.synthetic@example.test", small),
        (80, 320, "Experience", font),
        (80, 400, "Example Labs 2021 - 2024", small),
        (80, 470, "Built Python services and APIs", small),
        (80, 560, "Education", font),
        (80, 640, "Example University", small),
    ]
    for x, y, text, face in lines:
        draw.text((x, y), text, fill="#111111", font=face)
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def make_scanned_pdf() -> bytes:
    with Image.open(io.BytesIO(make_png())) as image:
        stream = io.BytesIO()
        image.save(stream, format="PDF", resolution=180)
        return stream.getvalue()


def inspect_import(name: str, blob: bytes, filename: str, reconstruction: str) -> dict:
    result = {"input_format": Path(filename).suffix.lower().lstrip("."), "input_bytes": len(blob)}
    try:
        imported = import_studio_document(blob, filename, reconstruction=reconstruction)
        extraction = imported.get("extraction", {})
        visual_pages = extraction.get("visual_layout", {}).get("pages", [])
        visual_methods = sorted({line.get("method", "") for page in visual_pages
                                 for line in page.get("lines", []) if line.get("method")})
        recognized = "Morgan Sample" in extraction.get("text", "")
        result["import"] = {"status": "ok", "method": imported.get("extraction", {}).get("method"),
                            "source_sha256": imported.get("source", {}).get("sha256"),
                            "source_blob_preserved": hashlib.sha256(imported.get("source_blob", b"")).hexdigest() == imported.get("source", {}).get("sha256"),
                            "extracted_chars": len(extraction.get("text", "")),
                            "visual_layout_pages": len(visual_pages),
                            "visual_layout_methods": visual_methods,
                            "local_ocr_used": "tesseract" in visual_methods,
                            "synthetic_ocr_name_recognized": recognized if "tesseract" in visual_methods else None,
                            "warnings": extraction.get("warnings", [])}
        source_id = imported.get("source", {}).get("sha256", "synthetic-source")
        source = {"source_id": source_id, "sha256": source_id,
                  "extraction": imported.get("extraction", {})}
        item = {"id": hashlib.md5(name.encode()).hexdigest(), "document": imported["document"], "sources": [source]}
        reconstructed = reconstruct_document(item)
        result["reconstruction"] = {"status": "ok", "pages": len(reconstructed["pages"]),
                                    "elements": len(reconstructed["elements"]),
                                    "source_references": len(reconstructed["source_references"]),
                                    "mode": reconstructed["layout"]["mode"]}
        result["exports"] = render_all(reconstructed)
    except Exception as exc:
        result["failure"] = short_error(exc)
    return result


def main() -> int:
    result = {"probe": "synthetic_visual_resume_smoke", "python": sys.version.split()[0],
              "versions": {name: importlib.metadata.version(name) for name in
                           ("weasyprint", "pypdfium2", "python-docx", "pypdf", "pdfplumber", "Pillow", "pytesseract")},
              "tesseract_languages": pytesseract.get_languages(config=""),
              "fixture_policy": "fictional synthetic content; no network, provider, or real candidate data",
              "cases": {}}
    try:
        english = fixture("en")
        source = from_resume(english, hashlib.md5(b"english-pdf").hexdigest())
        pdf = render_studio_document(source, "pdf")["blob"]
        result["cases"]["english_pdf_roundtrip"] = inspect_import(
            "english_pdf_roundtrip", pdf, "synthetic-english.pdf", "professional")
    except Exception as exc:
        result["cases"]["english_pdf_roundtrip"] = {"failure": short_error(exc)}
    try:
        bilingual = fixture("ar")
        source = from_resume(bilingual, hashlib.md5(b"bilingual-docx").hexdigest())
        docx = render_studio_document(source, "docx")["blob"]
        result["cases"]["bilingual_docx_roundtrip"] = inspect_import(
            "bilingual_docx_roundtrip", docx, "synthetic-bilingual.docx", "professional")
    except Exception as exc:
        result["cases"]["bilingual_docx_roundtrip"] = {"failure": short_error(exc)}
    try:
        result["cases"]["synthetic_png_ocr"] = inspect_import(
            "synthetic_png_ocr", make_png(), "synthetic-cv.png", "professional")
    except Exception as exc:
        result["cases"]["synthetic_png_ocr"] = {"failure": short_error(exc)}
    try:
        result["cases"]["scanned_pdf_ocr"] = inspect_import(
            "scanned_pdf_ocr", make_scanned_pdf(), "synthetic-scan.pdf", "professional")
    except Exception as exc:
        result["cases"]["scanned_pdf_ocr"] = {"failure": short_error(exc)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if any("failure" in case or any(v.get("status") == "failed" for v in case.get("exports", {}).values())
                    for case in result["cases"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
