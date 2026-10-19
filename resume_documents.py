"""Bounded resume document ingestion, editable rendering, and artifact QA.

This module is deliberately local and deterministic. It never calls an AI
service, follows user-supplied URLs, or treats OCR as available unless a real
backend is implemented and configured.
"""
from __future__ import annotations

import hashlib
import base64
import ipaddress
import io
import json
import os
import signal
import socket
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from resume_model import from_parsed, make_evidence, validate_resume

MAX_SOURCE_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 15
MAX_DOCX_EXPANDED = 25 * 1024 * 1024
MAX_DOCX_XML = 8 * 1024 * 1024
_PDF_MAGIC = b"%PDF-"
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_INGEST_SLOTS = threading.BoundedSemaphore(2)


class DocumentError(ValueError):
    """Safe, API-ready document processing failure."""

    def __init__(self, message: str, status: int = 400, code: str = "INVALID_DOCUMENT"):
        super().__init__(message)
        self.status = status
        self.code = code


# Six deliberately distinct, editable, single-column styles. The policy is an
# honest description, not a claim that any ATS accepts every document.
TEMPLATES = [
    {"id": "ats-classic", "version": "1.0", "name": "ATS Classic", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["Aptos", "Arial", "IBM Plex Sans Arabic"], "ATS_policy": "plain headings, no tables or text boxes", "style": "classic", "page_size": "A4", "margins_mm": [18, 18, 18, 18], "density": "standard"},
    {"id": "modern-clean", "version": "1.0", "name": "Modern Clean", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["Aptos", "Arial", "IBM Plex Sans Arabic"], "ATS_policy": "single-column, restrained accent", "style": "modern", "page_size": "A4", "margins_mm": [18, 18, 18, 18], "density": "standard"},
    {"id": "executive", "version": "1.0", "name": "Executive", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["Aptos Display", "Arial", "IBM Plex Sans Arabic"], "ATS_policy": "single-column, leadership summary first", "style": "executive", "page_size": "A4", "margins_mm": [20, 20, 20, 20], "density": "relaxed"},
    {"id": "graduate", "version": "1.0", "name": "Graduate", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["Aptos", "Arial", "IBM Plex Sans Arabic"], "ATS_policy": "single-column, education before work", "style": "graduate", "page_size": "A4", "margins_mm": [18, 18, 18, 18], "density": "standard"},
    {"id": "technical", "version": "1.0", "name": "Technical", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["Aptos", "Arial", "IBM Plex Sans Arabic"], "ATS_policy": "single-column, skills before experience", "style": "technical", "page_size": "A4", "margins_mm": [16, 16, 16, 16], "density": "compact"},
    {"id": "arabic-professional", "version": "1.0", "name": "Arabic Professional", "languages": ["ar", "en"],
     "layout": "single-column", "fonts": ["IBM Plex Sans Arabic", "Aptos"], "ATS_policy": "single-column, bidirectional paragraphs and accessible headings", "style": "arabic", "page_size": "A4", "margins_mm": [18, 18, 18, 18], "density": "standard", "rtl_preferred": True},
]
_TEMPLATE_BY_ID = {item["id"]: item for item in TEMPLATES}


def capabilities() -> dict[str, Any]:
    """Report installed/configured capabilities without probing remote hosts."""
    try:
        import docx  # noqa: F401
        docx_available = True
    except ImportError:
        docx_available = False
    try:
        import pypdf  # noqa: F401
        pypdf_available = True
    except ImportError:
        pypdf_available = False
    try:
        import pdfplumber  # noqa: F401
        pdfplumber_available = True
    except ImportError:
        pdfplumber_available = False
    converter = bool(os.environ.get("RESUME_GOTENBERG_URL")) or bool(shutil.which("libreoffice"))
    return {"ingest": {"pdf_text": pypdf_available, "pdf_layout_assessment": pdfplumber_available,
                        "docx": docx_available, "txt": True, "json": True,
                        "ocr": False, "ocr_languages": [], "formats": ["pdf", "docx", "txt", "json"]},
            "render": {"docx": docx_available, "pdf": converter, "html": True,
                       "formats": ["docx", "pdf", "html", "md", "txt", "json"]},
            "limits": {"max_source_bytes": MAX_SOURCE_BYTES, "max_pdf_pages": MAX_PDF_PAGES}}


def _extension(filename: str) -> str:
    return Path(str(filename).replace("\\", "/")).suffix.lower()


def _validate_docx_zip(blob: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            entries = archive.infolist()
            if len(entries) > 2048 or sum(item.file_size for item in entries) > MAX_DOCX_EXPANDED:
                raise DocumentError("DOCX expansion exceeds the permitted size.", 422, "DOCX_RESOURCE_LIMIT")
            doc = [item for item in entries if item.filename == "word/document.xml"]
            if len(doc) != 1 or doc[0].file_size > MAX_DOCX_XML or doc[0].flag_bits & 1:
                raise DocumentError("The file is not a valid supported DOCX document.", 422, "INVALID_DOCX")
            if any(item.file_size > max(item.compress_size, 1) * 300 for item in entries):
                raise DocumentError("DOCX compression ratio exceeds the permitted limit.", 422, "DOCX_RESOURCE_LIMIT")
    except zipfile.BadZipFile as exc:
        raise DocumentError("The file is not a valid DOCX document.", 422, "INVALID_DOCX") from exc


def _docx_text(blob: bytes) -> str:
    _validate_docx_zip(blob)
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        document = Document(io.BytesIO(blob))
    except ImportError as exc:
        raise DocumentError("DOCX support is unavailable on this server.", 503, "DOCX_UNAVAILABLE") from exc
    except Exception as exc:
        raise DocumentError("The DOCX document could not be read.", 422, "INVALID_DOCX") from exc

    # iter_inner_content preserves top-level paragraph/table order. Include
    # table cells in reading order; nested tables are intentionally bounded out.
    chunks: list[str] = []
    try:
        body_items = document.iter_inner_content()
    except AttributeError:  # compatibility with older python-docx
        body_items = (Paragraph(child, document) if child.tag.endswith("}p") else Table(child, document)
                      for child in document.element.body.iterchildren()
                      if child.tag.endswith("}p") or child.tag.endswith("}tbl"))
    for item in body_items:
        if isinstance(item, Paragraph):
            if item.text.strip():
                chunks.append(item.text.strip())
        elif isinstance(item, Table):
            for row in item.rows:
                cells = [re.sub(r"\s+", " ", cell.text).strip() for cell in row.cells]
                line = " | ".join(value for value in cells if value)
                if line:
                    chunks.append(line)
    return "\n".join(chunks)


def _pdf_text(blob: bytes, run_ocr: bool) -> tuple[str, int, list[str], str]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentError("PDF text extraction is unavailable on this server.", 503, "PDF_UNAVAILABLE") from exc
    try:
        reader = PdfReader(io.BytesIO(blob), strict=True)
        if reader.is_encrypted:
            raise DocumentError("Password-protected PDFs are not supported.", 422, "PDF_ENCRYPTED")
        pages = len(reader.pages)
        if pages > MAX_PDF_PAGES:
            raise DocumentError(f"PDF exceeds the {MAX_PDF_PAGES}-page limit.", 422, "PDF_PAGE_LIMIT")
        page_texts = [(page.extract_text() or "") for page in reader.pages]
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("The PDF could not be read.", 422, "INVALID_PDF") from exc
    warnings: list[str] = []
    sparse = [i + 1 for i, text in enumerate(page_texts) if len(re.sub(r"\s", "", text)) < 25]
    method = "pypdf"
    if sparse:
        # Optional layout extractor is only a conditional comparison/fallback.
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(blob)) as pdf:
                alternative = [page.extract_text(layout=True) or "" for page in pdf.pages[:MAX_PDF_PAGES]]
            if sum(map(len, alternative)) > sum(map(len, page_texts)) * 1.15:
                page_texts = alternative
                method = "pypdf+pdfplumber"
        except ImportError:
            pass
        except Exception:
            warnings.append("Optional PDF layout comparison failed; primary text extraction was retained.")
        sparse = [i + 1 for i, text in enumerate(page_texts) if len(re.sub(r"\s", "", text)) < 25]
    if sparse:
        if run_ocr:
            raise DocumentError("Scanned pages were detected, but no OCR backend is configured.", 422, "OCR_UNAVAILABLE")
        if not any(text.strip() for text in page_texts):
            raise DocumentError("No PDF text layer was found and OCR is unavailable.", 422, "OCR_UNAVAILABLE")
        warnings.append("Some pages have little or no text; this may be a scanned PDF. OCR is unavailable.")
    return "\n\n".join(page_texts), pages, warnings, method


def _language(text: str) -> str:
    arabic = len(re.findall(r"[\u0600-\u06ff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "ar" if arabic > latin else "en"


def _quality(text: str, page_count: int | None, warnings: list[str]) -> tuple[float, str]:
    visible = len(re.sub(r"\s", "", text))
    score = min(1.0, visible / 1200.0)
    if page_count:
        score *= min(1.0, visible / max(100, page_count * 120))
    if "�" in text or "(cid:" in text.lower():
        score *= 0.5
        warnings.append("Extracted text contains replacement or CID markers.")
    if warnings:
        score *= 0.8
    status = "needs_review" if score < 0.55 or warnings else "ready_for_review"
    return round(score, 3), status


def _ingest_document_inline(blob: bytes, filename: str, run_ocr: bool = False,
                           mode: str = "rebuild") -> dict[str, Any]:
    """Worker implementation. Public ingest always invokes this in isolation."""
    if not isinstance(blob, bytes) or not blob:
        raise DocumentError("Uploaded document is empty.", 400, "EMPTY_DOCUMENT")
    if len(blob) > MAX_SOURCE_BYTES:
        raise DocumentError("Document exceeds the 5 MB limit.", 413, "DOCUMENT_TOO_LARGE")
    ext = _extension(filename)
    if mode not in {"rebuild", "preserve_layout"}:
        raise DocumentError("Import mode must be rebuild or preserve_layout.", 400, "INVALID_IMPORT_MODE")
    if mode == "preserve_layout":
        if ext != ".docx":
            raise DocumentError("Preserve layout is supported only for DOCX imports.", 422, "UNSUPPORTED_LAYOUT_MODE")
        # We do not patch arbitrary run structures. This explicit limitation
        # prevents claiming layout preservation without a tested replacement map.
        raise DocumentError("DOCX preserve-layout editing is not yet supported; use rebuild mode.",
                            422, "UNSUPPORTED_LAYOUT_MODE")
    if ext not in {".pdf", ".docx", ".txt", ".json"}:
        raise DocumentError("Supported formats are PDF, DOCX, TXT, and JSON.", 415, "UNSUPPORTED_FORMAT")
    warnings: list[str] = []
    source_id = hashlib.sha256(blob).hexdigest()
    page_count = None
    canonical: dict[str, Any] | None = None
    if ext == ".pdf":
        if not blob.startswith(_PDF_MAGIC):
            raise DocumentError("File content does not match the PDF extension.", 415, "TYPE_MISMATCH")
        raw, page_count, warnings, method = _pdf_text(blob, run_ocr)
        if not raw.strip():
            raise DocumentError("PDF has no extractable text.", 422, "NO_TEXT_LAYER")
    elif ext == ".docx":
        if not blob.startswith(b"PK"):
            raise DocumentError("File content does not match the DOCX extension.", 415, "TYPE_MISMATCH")
        raw, method = _docx_text(blob), "python-docx"
        if not raw.strip():
            raise DocumentError("DOCX has no readable paragraph or table text.", 422, "NO_TEXT")
    elif ext == ".txt":
        try:
            raw = blob.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise DocumentError("TXT must use valid UTF-8 encoding.", 422, "INVALID_ENCODING") from exc
        method = "utf-8"
    else:
        try:
            value = json.loads(blob.decode("utf-8-sig"))
            canonical = validate_resume(value)
            # Imported provenance is data from an untrusted document. It cannot
            # certify its own contents, even if its JSON says "verified".
            canonical["evidence"] = make_evidence(canonical, "extracted_unconfirmed", "import", source_id)
        except Exception as exc:
            raise DocumentError("JSON must be a valid canonical resume document.", 422, "INVALID_RESUME_JSON") from exc
        raw, method = json.dumps(canonical, ensure_ascii=False, indent=2), "canonical-json"

    if len(raw) > 200_000:
        raise DocumentError("Extracted content exceeds the 200,000-character limit.", 422, "TEXT_TOO_LARGE")
    if canonical is None:
        try:
            from cv_parser import parse_cv
            parsed = parse_cv(raw)
        except Exception:
            parsed = {}
            warnings.append("Heuristic section mapping failed; verify extracted fields manually.")
        canonical = from_parsed(parsed, raw=raw, source_id=source_id)
        # The canonical adapter already maps identity, projects and credentials.
        # Do not duplicate them or reintroduce placeholders it rejected.
        seniority = parsed.get("seniority")
        if isinstance(seniority, str):
            canonical["career_level"] = seniority
        for item in parsed.get("languages", []) if isinstance(parsed.get("languages"), list) else []:
            if isinstance(item, str) and item.strip():
                canonical["languages"].append({"language": item.strip(), "fluency": ""})
        # The legacy parser returns an education summary string rather than
        # confidently separated institution/degree fields. Preserve it as a
        # detail so the user can review it without relabeling it as a degree.
        education_text = parsed.get("education")
        if isinstance(education_text, str) and education_text.strip() and not canonical["education"]:
            canonical["education"].append({"institution": "", "area": "", "studyType": "",
                                           "startDate": "", "endDate": "", "details": [education_text.strip()]})
        canonical["language"] = _language(raw)
        canonical["evidence"] = make_evidence(canonical, "extracted_unconfirmed", "import", source_id)
        canonical["evidence"].append({"id": "ev-raw-0001", "field_path": "source_document",
            "source_type": "import", "source_id": source_id, "original_text": raw[:3000],
            "status": "extracted_unconfirmed", "confidence": 0.0, "location": "",
            "updated_at": ""})
        canonical = validate_resume(canonical)
        warnings.extend(str(item) for item in parsed.get("warnings", []) if isinstance(item, str))
    if canonical.get("evidence"):
        warnings.append("Imported facts are unconfirmed; review them before using this resume.")
    if ext == ".docx":
        warnings.append("DOCX extraction reads body paragraphs and tables; headers, footnotes, comments, and embedded objects are not included.")
    if ext != ".json":
        warnings.append("This import rebuilds content from extracted text; original layout is not preserved.")
    score, status = _quality(raw, page_count, warnings)
    return {"document": canonical,
            "source": {"filename": Path(str(filename).replace("\\", "/")).name[:120],
                       "format": ext[1:], "sha256": source_id, "method": method,
                       "immutable": True},
            "extraction": {"text": raw, "language": canonical["language"], "warnings": list(dict.fromkeys(warnings)),
                           "quality": score, "status": status, "method": method, "pages": page_count}}


def ingest_document(blob: bytes, filename: str, run_ocr: bool = False,
                    mode: str = "rebuild") -> dict[str, Any]:
    """Run all parsing in a resource-limited child and retain original bytes.

    The caller stores ``source_blob`` immutably in its existing per-user source
    store; the parsed result never rewrites or normalizes that byte sequence.
    """
    if not isinstance(blob, bytes) or len(blob) > MAX_SOURCE_BYTES:
        # Reject before copying input to a child process.
        if isinstance(blob, bytes) and len(blob) > MAX_SOURCE_BYTES:
            raise DocumentError("Document exceeds the 5 MB limit.", 413, "DOCUMENT_TOO_LARGE")
        raise DocumentError("Uploaded document is empty or invalid.", 400, "EMPTY_DOCUMENT")
    payload = json.dumps({"blob": base64.b64encode(blob).decode("ascii"), "filename": str(filename),
                          "run_ocr": bool(run_ocr), "mode": mode}).encode("utf-8")
    if not _INGEST_SLOTS.acquire(blocking=False):
        raise DocumentError("Document processing is currently busy.", 429, "DOCUMENT_BUSY")
    command = [os.environ.get("PYTHON", __import__("sys").executable), str(Path(__file__).resolve()), "--worker"]
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   start_new_session=True, env=dict(os.environ))
        try:
            output, _ = process.communicate(payload, timeout=18)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise DocumentError("Document parsing exceeded its time limit.", 422, "DOCUMENT_TIMEOUT") from None
        if process.returncode != 0:
            raise DocumentError("Document parsing exceeded its resource limits.", 422, "DOCUMENT_RESOURCE_LIMIT")
        try:
            result = json.loads(output)
        except (ValueError, UnicodeError) as exc:
            raise DocumentError("Document parser returned invalid output.", 422, "DOCUMENT_PARSE_FAILED") from exc
        if not isinstance(result, dict):
            raise DocumentError("Document parser returned invalid output.", 422, "DOCUMENT_PARSE_FAILED")
        if result.get("error"):
            error = result["error"]
            raise DocumentError(str(error.get("message", "Document parsing failed.")),
                                int(error.get("status", 422)), str(error.get("code", "DOCUMENT_PARSE_FAILED")))
        result["source_blob"] = blob
        return result
    finally:
        _INGEST_SLOTS.release()


def _worker_main() -> int:
    """Private subprocess entry point with CPU and address-space limits."""
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (15, 16))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if hasattr(resource, "RLIMIT_FSIZE"):
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    except (ImportError, OSError, ValueError):
        pass
    try:
        payload = json.loads(__import__("sys").stdin.buffer.read(MAX_SOURCE_BYTES * 2 + 8192))
        blob = base64.b64decode(payload["blob"], validate=True)
        result = _ingest_document_inline(blob, payload["filename"], payload.get("run_ocr", False), payload.get("mode", "rebuild"))
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    except DocumentError as exc:
        print(json.dumps({"error": {"message": str(exc), "status": exc.status, "code": exc.code}}, ensure_ascii=False))
    except Exception:
        print(json.dumps({"error": {"message": "Document parsing failed.", "status": 422, "code": "DOCUMENT_PARSE_FAILED"}}, ensure_ascii=False))
    return 0


def _field(value: Any) -> str:
    if isinstance(value, list):
        return " · ".join(str(item) for item in value if item)
    return str(value or "").strip()


def _sections(document: dict[str, Any], template_id: str):
    order = document.get("section_order") or ["summary", "work", "education", "skills", "projects", "certificates", "languages"]
    if template_id == "graduate":
        order = ["summary", "education", "projects", "skills", "work", "certificates", "languages"]
    elif template_id == "technical":
        order = ["summary", "skills", "work", "projects", "education", "certificates", "languages"]
    elif template_id == "executive":
        order = ["summary", "work", "skills", "education", "projects", "certificates", "languages"]
    elif template_id == "arabic-professional" and document.get("language") == "ar":
        order = ["summary", "work", "skills", "education", "certificates", "projects", "languages"]
    standard = {"summary", "work", "education", "skills", "projects", "certificates", "languages"}
    yielded_standard: set[str] = set()
    yielded_custom: set[str] = set()
    for identifier in order:
        if identifier in standard:
            yielded_standard.add(identifier)
            populated = bool(document.get("basics", {}).get("summary")) if identifier == "summary" else bool(document.get(identifier))
            if populated:
                yield identifier
        else:
            custom = next((item for item in document.get("sections", []) if item.get("id") == identifier), None)
            if custom:
                yielded_custom.add(custom["id"])
                yield custom
    # A malformed/incomplete order must never silently drop populated facts.
    for identifier, key in (("summary", "summary"), ("work", "work"), ("education", "education"),
                            ("skills", "skills"), ("projects", "projects"), ("certificates", "certificates"),
                            ("languages", "languages")):
        populated = bool(document.get("basics", {}).get("summary")) if key == "summary" else bool(document.get(key))
        if identifier not in yielded_standard and populated:
            yield identifier
    for custom in document.get("sections", []):
        if custom.get("id") not in yielded_custom:
            yield custom


_EN_HEADINGS = {"summary": "Profile", "work": "Experience", "education": "Education", "skills": "Skills",
                "projects": "Projects", "certificates": "Certifications", "languages": "Languages"}
_AR_HEADINGS = {"summary": "نبذة مهنية", "work": "الخبرة المهنية", "education": "التعليم", "skills": "المهارات",
                "projects": "المشاريع", "certificates": "الشهادات", "languages": "اللغات"}


def _render_text(document: dict[str, Any], template_id: str) -> str:
    ar = document.get("language") == "ar"
    headings = _AR_HEADINGS if ar else _EN_HEADINGS
    lines: list[str] = []
    basics = document.get("basics", {})
    if basics.get("name"):
        lines.append(basics["name"])
    if basics.get("label"):
        lines.append(basics["label"])
    contacts = [basics.get(key, "") for key in ("email", "phone", "location", "url") if basics.get(key)]
    if contacts:
        lines.append(" | ".join(contacts))
    for profile in basics.get("profiles", []):
        if profile.get("network") or profile.get("url"):
            lines.append(" — ".join(x for x in [profile.get("network", ""), profile.get("url", "")] if x))
    for section in _sections(document, template_id):
        sid = section if isinstance(section, str) else section["id"]
        lines.extend(["", headings.get(sid, section.get("title", "")) if isinstance(section, dict) else headings[sid]])
        if sid == "summary":
            if basics.get("summary"):
                lines.append(basics["summary"])
        elif sid == "work":
            for item in document.get("work", []):
                title = " — ".join(x for x in [item.get("position", ""), item.get("name", "")] if x)
                dates = " - ".join(x for x in [item.get("startDate", ""), item.get("endDate", "")] if x)
                lines.extend([title + (f" ({dates})" if dates else ""), item.get("employment_type", ""), item.get("summary", "")])
                lines.extend(f"• {v}" for v in item.get("highlights", []) + item.get("results", []) if v)
                if item.get("technologies"):
                    lines.append("Technologies: " + _field(item["technologies"]))
        elif sid == "education":
            for item in document.get("education", []):
                dates = " - ".join(x for x in [item.get("startDate", ""), item.get("endDate", "")] if x)
                lines.append(" — ".join(x for x in [item.get("studyType", ""), item.get("area", ""), item.get("institution", ""), dates] if x))
                lines.extend(item.get("details", []))
        elif sid == "skills":
            lines.extend(" — ".join(x for x in [item.get("name", ""), _field(item.get("keywords", [])),
                                                    item.get("level", ""), item.get("category", "")] if x)
                         for item in document.get("skills", []))
        elif sid == "projects":
            for item in document.get("projects", []):
                dates = " - ".join(x for x in [item.get("startDate", ""), item.get("endDate", "")] if x)
                lines.extend([item.get("name", ""), item.get("role", ""), dates, item.get("description", ""),
                              _field(item.get("keywords", [])), item.get("url", "")])
                lines.extend(f"• {v}" for v in item.get("highlights", []) if v)
        elif sid == "certificates":
            lines.extend(" — ".join(x for x in [item.get("name", ""), item.get("issuer", ""), item.get("date", ""),
                                                    item.get("expiryDate", ""), item.get("identifier", ""), item.get("url", "")] if x)
                         for item in document.get("certificates", []))
        elif sid == "languages":
            lines.extend(" — ".join(x for x in [item.get("language", ""), item.get("fluency", "")] if x)
                         for item in document.get("languages", []))
        elif isinstance(section, dict):
            lines.extend(section.get("items", []))
    return "\n".join(line for line in lines if line is not None).strip() + "\n"


def _docx_render(document: dict[str, Any], template_id: str) -> bytes:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Mm, Pt, RGBColor
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
    except ImportError as exc:
        raise DocumentError("DOCX rendering is unavailable on this server.", 503, "DOCX_UNAVAILABLE") from exc
    template = _TEMPLATE_BY_ID[template_id]
    ar = document["language"] == "ar"
    content = Document()
    section = content.sections[0]
    margins = template["margins_mm"]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = Mm(margins[0])
    section.right_margin = Mm(margins[1])
    section.bottom_margin = Mm(margins[2])
    section.left_margin = Mm(margins[3])
    normal = content.styles["Normal"]
    normal.font.name = "IBM Plex Sans Arabic" if ar else "Aptos"
    normal.font.size = Pt(9 if template_id == "technical" else 10)
    normal.font.color.rgb = RGBColor(38, 49, 61)
    accent = {"classic": "17365D", "modern": "087E8B", "executive": "493548",
              "graduate": "347C65", "technical": "26547C", "arabic": "6B4C7A"}[template["style"]]
    basics = document["basics"]

    def set_bidi(paragraph, alignment=None):
        ppr = paragraph._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        ppr.append(bidi)
        paragraph.alignment = alignment or WD_ALIGN_PARAGRAPH.RIGHT

    def set_run(run):
        run.font.name = "IBM Plex Sans Arabic" if ar else "Aptos"
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.rFonts
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        for name in ("ascii", "hAnsi", "cs", "eastAsia"):
            rfonts.set(qn(f"w:{name}"), "IBM Plex Sans Arabic" if ar else "Aptos")
        if ar:
            rtl = OxmlElement("w:rtl")
            rtl.set(qn("w:val"), "1" if re.search(r"[\u0600-\u06ff]", run.text) else "0")
            rpr.append(rtl)
        if run.font.size is not None:
            size = OxmlElement("w:szCs")
            size.set(qn("w:val"), str(round(run.font.size.pt * 2)))
            rpr.append(size)

    def mixed_runs(paragraph, line):
        # Arabic text and Latin contact details/dates have different run direction.
        # Preserve literal content; OOXML carries direction instead of inserting
        # invisible Unicode controls into ATS-extracted text.
        for part in re.findall(r"[\u0600-\u06ff]+|[^\u0600-\u06ff]+", line):
            set_run(paragraph.add_run(part))

    p = content.add_paragraph()
    if ar:
        set_bidi(p)
    run = p.add_run(basics.get("name", ""))
    run.bold = True
    run.font.size = Pt(22 if template_id != "technical" else 18)
    run.font.color.rgb = RGBColor.from_string(accent)
    set_run(run)
    if basics.get("label"):
        p = content.add_paragraph()
        if ar: set_bidi(p)
        run = p.add_run(basics["label"])
        run.font.size = Pt(12)
        run.font.color.rgb = RGBColor.from_string(accent)
        set_run(run)
    contacts = [basics.get(key, "") for key in ("email", "phone", "location", "url") if basics.get(key)]
    if contacts:
        p = content.add_paragraph()
        if ar: set_bidi(p)
        mixed_runs(p, " | ".join(contacts))
    for profile in basics.get("profiles", []):
        line = " — ".join(x for x in (profile.get("network", ""), profile.get("url", "")) if x)
        if line:
            p = content.add_paragraph()
            if ar: set_bidi(p)
            mixed_runs(p, line)

    text = _render_text(document, template_id)
    headings = _AR_HEADINGS if ar else _EN_HEADINGS
    heading_values = set(headings.values()) | {item.get("title", "") for item in document.get("sections", [])}
    text_lines = text.splitlines()
    first_section = next((index for index, line in enumerate(text_lines) if line in heading_values), len(text_lines))
    for line in text_lines[first_section:]:
        if not line.strip():
            continue
        if line in headings.values() or any(line == item.get("title") for item in document.get("sections", [])):
            p = content.add_paragraph()
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before = Pt(9 if template_id != "technical" else 5)
            run = p.add_run(line.upper() if not ar and template_id in {"classic", "technical"} else line)
            run.bold = True
            run.font.size = Pt(12 if template_id != "technical" else 10)
            run.font.color.rgb = RGBColor.from_string(accent)
            set_run(run)
            if ar: set_bidi(p)
        else:
            is_bullet = line.startswith("• ")
            p = content.add_paragraph(style="List Bullet" if is_bullet else "Normal")
            if ar: set_bidi(p)
            mixed_runs(p, line[2:] if is_bullet else line)
            p.paragraph_format.widow_control = True
            p.paragraph_format.space_after = Pt(2 if template_id != "technical" else 0)
    stream = io.BytesIO()
    content.save(stream)
    return stream.getvalue()


def _markdown(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if line and not line.startswith("• ") and line in set(_EN_HEADINGS.values()) | set(_AR_HEADINGS.values()):
            lines.extend(["## " + line, ""])
        elif line:
            lines.append("- " + line[2:] if line.startswith("• ") else line)
        else:
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_document(document: dict[str, Any], format: str = "docx", template_id: str = "ats-classic") -> dict[str, Any]:
    """Render canonical data locally; PDF requires a configured converter."""
    try:
        canonical = validate_resume(document)
    except Exception as exc:
        raise DocumentError("Resume data does not match the canonical schema.", 422, "INVALID_RESUME") from exc
    if template_id not in _TEMPLATE_BY_ID:
        raise DocumentError("Unknown resume template.", 400, "UNKNOWN_TEMPLATE")
    if canonical["language"] not in _TEMPLATE_BY_ID[template_id]["languages"]:
        raise DocumentError("Template does not support this language.", 400, "TEMPLATE_LANGUAGE_UNSUPPORTED")
    fmt = format.lower().lstrip(".")
    if not _resume_facts(canonical, root=True):
        raise DocumentError("Add and review resume content before exporting.", 422, "EMPTY_RESUME")
    if any(item.get("status") == "conflicting" for item in canonical.get("evidence", [])):
        raise DocumentError("Resolve conflicting facts before exporting.", 422, "RESUME_FACT_CONFLICT")
    text = _render_text(canonical, template_id)
    if fmt == "docx":
        blob, mime, suffix = _docx_render(canonical, template_id), _DOCX_MIME, "docx"
    elif fmt == "pdf":
        blob = _convert_docx_to_pdf(_docx_render(canonical, template_id))
        mime, suffix = "application/pdf", "pdf"
    elif fmt == "json":
        blob, mime, suffix = json.dumps(canonical, ensure_ascii=False, indent=2).encode(), "application/json; charset=utf-8", "json"
    elif fmt == "txt":
        blob, mime, suffix = text.encode("utf-8"), "text/plain; charset=utf-8", "txt"
    elif fmt == "md":
        blob, mime, suffix = _markdown(text).encode("utf-8"), "text/markdown; charset=utf-8", "md"
    elif fmt == "html":
        import html
        title = html.escape(canonical["basics"].get("name") or "Resume")
        body = "\n".join(f"<p>{html.escape(line)}</p>" if line else "" for line in text.splitlines())
        direction = "rtl" if canonical["language"] == "ar" else "ltr"
        html_doc = (f'<!doctype html><html lang="{canonical["language"]}" dir="{direction}"><meta charset="utf-8"><title>{title}</title>'
                    '<style>body{font:10.5pt/1.45 Arial,sans-serif;color:#26313d;max-width:760px;margin:36px auto;padding:0 24px}p{margin:.35em 0;white-space:pre-wrap}p:empty{margin:.8em 0}main{overflow-wrap:anywhere}@media print{body{margin:0;max-width:none}}</style>'
                    f'<main>{body}</main></html>')
        blob, mime, suffix = html_doc.encode(), "text/html; charset=utf-8", "html"
    else:
        raise DocumentError("Supported output formats are DOCX, PDF, HTML, MD, TXT, and JSON.", 415, "UNSUPPORTED_FORMAT")
    validation = validate_artifact(canonical, blob, suffix, template_id=template_id)
    if validation["status"] in {"failed", "needs_review"}:
        raise DocumentError("Rendered artifact failed content validation.", 500, "ARTIFACT_VALIDATION_FAILED")
    if canonical["language"] == "ar" and suffix == "docx":
        validation.setdefault("warnings", []).append(
            "DOCX references IBM Plex Sans Arabic but does not embed the font; a reader may substitute a local font."
        )
    if any(item.get("status") == "extracted_unconfirmed" for item in canonical.get("evidence", [])):
        validation.setdefault("warnings", []).append("Imported facts remain unconfirmed until the user reviews them.")
    if validation.get("warnings") and validation["status"] == "valid":
        validation["status"] = "valid_with_warnings"
    return {"blob": blob, "mime": mime,
            "filename": (canonical["basics"].get("name") or "resume").strip().replace(" ", "_")[:80] + "." + suffix,
            "validation": validation}


def _convert_docx_to_pdf(docx_blob: bytes) -> bytes:
    endpoint = os.environ.get("RESUME_GOTENBERG_URL", "").strip().rstrip("/")
    if endpoint:
        # The host comes exclusively from deployment configuration. No redirects,
        # user-controlled URL, environment proxy, or external asset fetching.
        from urllib.parse import urlsplit
        from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
        from urllib.error import URLError
        class _NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        parts = urlsplit(endpoint)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise DocumentError("Configured PDF converter URL is invalid.", 503, "PDF_CONVERTER_UNAVAILABLE")
        try:
            resolved = {ipaddress.ip_address(item[4][0]) for item in socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)}
        except (OSError, ValueError) as exc:
            raise DocumentError("Configured PDF converter host could not be resolved.", 503, "PDF_CONVERTER_UNAVAILABLE") from exc
        if not resolved or any(not (address.is_private or address.is_loopback or address.is_link_local) for address in resolved):
            raise DocumentError("PDF converter must resolve only to a private or loopback address.", 503, "PDF_CONVERTER_UNAVAILABLE")
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        boundary = "resume-" + hashlib.sha256(docx_blob).hexdigest()[:24]
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"resume.docx\"\r\n"
                f"Content-Type: {_DOCX_MIME}\r\n\r\n").encode() + docx_blob + f"\r\n--{boundary}--\r\n".encode()
        request = Request(endpoint + "/forms/libreoffice/convert", data=body,
                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
        try:
            with opener.open(request, timeout=20) as response:
                if response.status != 200:
                    raise DocumentError("PDF conversion failed.", 502, "PDF_CONVERSION_FAILED")
                result = response.read(MAX_SOURCE_BYTES + 1)
        except DocumentError:
            raise
        except (URLError, TimeoutError, OSError) as exc:
            raise DocumentError("PDF converter is unavailable or timed out.", 503, "PDF_CONVERTER_UNAVAILABLE") from exc
        if len(result) > MAX_SOURCE_BYTES or not result.startswith(_PDF_MAGIC):
            raise DocumentError("PDF converter returned an invalid or oversized file.", 502, "INVALID_CONVERTER_OUTPUT")
        return result
    binary = shutil.which("libreoffice")
    if not binary:
        raise DocumentError("PDF output requires configured Gotenberg or LibreOffice.", 503, "PDF_CONVERTER_UNAVAILABLE")
    with tempfile.TemporaryDirectory(prefix="resume-render-") as directory:
        root = Path(directory)
        source = root / "resume.docx"
        source.write_bytes(docx_blob)
        try:
            subprocess.run([binary, "--headless", "--convert-to", "pdf", "--outdir", str(root), str(source)],
                           check=True, timeout=20, capture_output=True, env={"HOME": str(root), "PATH": os.environ.get("PATH", "")})
        except (subprocess.SubprocessError, OSError) as exc:
            raise DocumentError("LibreOffice PDF conversion failed or timed out.", 502, "PDF_CONVERSION_FAILED") from exc
        output = root / "resume.pdf"
        if not output.is_file() or output.stat().st_size > MAX_SOURCE_BYTES:
            raise DocumentError("LibreOffice did not produce a valid-sized PDF.", 502, "INVALID_CONVERTER_OUTPUT")
        result = output.read_bytes()
    if not result.startswith(_PDF_MAGIC):
        raise DocumentError("PDF converter returned invalid data.", 502, "INVALID_CONVERTER_OUTPUT")
    return result


def _artifact_text(blob: bytes, fmt: str) -> str:
    if fmt == "docx":
        try:
            # Independent OOXML extraction, not python-docx's object model.
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                xml = ET.fromstring(archive.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            return "\n".join("".join(node.text or "" for node in p.findall(".//w:t", ns))
                             for p in xml.findall(".//w:p", ns))
        except Exception as exc:
            raise DocumentError("DOCX artifact is not a valid readable package.", 422, "INVALID_ARTIFACT") from exc
    if fmt == "pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(blob), strict=True)
            if len(reader.pages) > MAX_PDF_PAGES:
                raise DocumentError("Rendered PDF exceeds the page limit.", 422, "PDF_PAGE_LIMIT")
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except DocumentError:
            raise
        except Exception as exc:
            raise DocumentError("PDF artifact has no readable text layer.", 422, "INVALID_ARTIFACT") from exc
    if fmt == "html":
        from html.parser import HTMLParser
        class VisibleText(HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=True)
                self.parts, self.hidden = [], 0
            def handle_starttag(self, tag, attrs):
                if tag in {"script", "style", "title"}:
                    self.hidden += 1
            def handle_endtag(self, tag):
                if tag in {"script", "style", "title"}:
                    self.hidden = max(0, self.hidden - 1)
            def handle_data(self, data):
                if not self.hidden:
                    self.parts.append(data)
        parser = VisibleText()
        parser.feed(blob.decode("utf-8", errors="strict"))
        return "\n".join(parser.parts)
    if fmt in {"txt", "md"}:
        return blob.decode("utf-8", errors="replace")
    if fmt == "json":
        try:
            return "\n".join(_resume_facts(validate_resume(json.loads(blob)), root=True))
        except Exception as exc:
            raise DocumentError("JSON artifact is invalid.", 422, "INVALID_ARTIFACT") from exc
    raise DocumentError("Artifact format cannot be independently inspected.", 415, "UNSUPPORTED_FORMAT")


def _normalized_fact(value: str) -> str:
    value = value.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    value = value.replace("\u2010", "-").replace("\u2011", "-").replace("\u2012", "-")
    value = value.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    return " ".join(value.split()).casefold()


def _resume_facts(value: Any, key: str = "", root: bool = False) -> list[str]:
    facts: list[str] = []
    if key in {"schema_version", "career_level", "section_order", "evidence", "id"}:
        return facts
    if isinstance(value, dict):
        for child_key, child in value.items():
            if root and child_key == "language":
                continue
            facts.extend(_resume_facts(child, child_key, False))
    elif isinstance(value, list):
        for child in value:
            facts.extend(_resume_facts(child, "", False))
    elif isinstance(value, str) and value.strip():
        facts.append(value.strip())
    return facts


def validate_artifact(document: dict[str, Any], blob: bytes, format: str,
                      template_id: str = "ats-classic") -> dict[str, Any]:
    """Reopen an export independently and check core facts plus text integrity."""
    canonical = validate_resume(document)
    fmt = format.lower().lstrip(".")
    issues: list[str] = []
    checks: dict[str, Any] = {"format": fmt, "non_empty": bool(blob), "extractable": False,
                              "core_fields_present": False, "replacement_chars": False}
    if not blob:
        return {"status": "failed", "extracted_text": "", "checks": checks, "issues": ["empty artifact"]}
    try:
        extracted = _artifact_text(blob, fmt)
    except DocumentError as exc:
        return {"status": "failed", "extracted_text": "", "checks": checks, "issues": [exc.code]}
    checks["extractable"] = bool(extracted.strip())
    checks["replacement_chars"] = "�" in extracted or "(cid:" in extracted.lower()
    if checks["replacement_chars"]:
        issues.append("replacement_or_cid_markers")
    compact = _normalized_fact(extracted)
    core: list[str] = []
    basics = canonical["basics"]
    for key in ("name", "email", "phone", "label"):
        value = basics.get(key, "")
        if len(value.strip()) >= 2:
            core.append(value.strip())
    dates = []
    for entry in canonical.get("work", []) + canonical.get("education", []):
        dates.extend([entry.get("startDate", ""), entry.get("endDate", "")])
    for item in core:
        if _normalized_fact(item) not in compact:
            issues.append("missing_core_field")
            break
    checks["core_fields_present"] = "missing_core_field" not in issues
    missing_facts = [fact for fact in _resume_facts(canonical, root=True) if _normalized_fact(fact) not in compact]
    if missing_facts:
        issues.append("resume_facts_missing")
    checks["resume_facts_present"] = not missing_facts
    # Section headings must survive and remain in the selected order.
    expected_headings = []
    heading_map = _AR_HEADINGS if canonical["language"] == "ar" else _EN_HEADINGS
    for section in _sections(canonical, template_id if template_id in _TEMPLATE_BY_ID else "ats-classic"):
        sid = section if isinstance(section, str) else section["id"]
        expected_headings.append(section.get("title", "") if isinstance(section, dict) else heading_map.get(sid, ""))
    positions = [_normalized_fact(extracted).find(_normalized_fact(heading)) for heading in expected_headings if heading]
    checks["section_order"] = all(position >= 0 for position in positions) and positions == sorted(positions)
    if fmt == "json":
        # Structured exchange preserves section_order as data, not as printed headings.
        checks["section_order"] = True
        checks["section_order_policy"] = "canonical_schema_validated; no printed headings in JSON"
    if not checks["section_order"]:
        issues.append("section_order_invalid")
    if not checks["extractable"]:
        issues.append("no_extractable_text")
    if issues:
        status = "failed" if any(item in issues for item in ("no_extractable_text", "missing_core_field", "resume_facts_missing", "section_order_invalid")) else "valid_with_warnings"
    else:
        status = "valid"
    return {"status": status, "extracted_text": extracted, "checks": checks,
            "issues": list(dict.fromkeys(issues))}


if __name__ == "__main__" and len(__import__("sys").argv) > 1 and __import__("sys").argv[1] == "--worker":
    raise SystemExit(_worker_main())
