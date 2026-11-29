"""Hybrid PDF text/OCR import orchestration.

PDF inspection is isolated locally. External OCR receives only a sanitized PDF
subset containing pages that need it, while the original bytes remain the source
artifact returned to the caller.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

from resume_documents import DocumentError, MAX_PDF_PAGES, MAX_SOURCE_BYTES, ingest_document
from resume_model import validate_resume
from resume_quality import assess_text_quality, pdf_page_texts, quality_summary

_PREFLIGHT_SLOTS = threading.BoundedSemaphore(2)
_MAX_TOTAL_TEXT = 200_000
_MAX_OCR_PAGE_TEXT = 20_000
_MAX_OCR_TOTAL_TEXT = 100_000


def _preflight_inline(blob: bytes, force_external: bool) -> dict:
    from pypdf import PdfReader, PdfWriter
    from io import BytesIO

    if not isinstance(blob, bytes) or not blob:
        raise DocumentError("Uploaded document is empty.", 400, "EMPTY_DOCUMENT")
    if len(blob) > MAX_SOURCE_BYTES:
        raise DocumentError("Document exceeds the 5 MB limit.", 413, "DOCUMENT_TOO_LARGE")
    if not blob.startswith(b"%PDF-"):
        raise DocumentError("File content does not match the PDF format.", 415, "TYPE_MISMATCH")
    try:
        reader = PdfReader(BytesIO(blob), strict=True)
        if reader.is_encrypted:
            raise DocumentError("Password-protected PDFs are not supported.", 422, "PDF_ENCRYPTED")
        count = len(reader.pages)
        if count > MAX_PDF_PAGES:
            raise DocumentError(f"PDF exceeds the {MAX_PDF_PAGES}-page limit.", 422, "PDF_PAGE_LIMIT")
        pages = pdf_page_texts(reader, blob)
        for page in pages:
            page["needs_ocr"] = force_external or page["quality"]["needs_ocr"]
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("The PDF could not be read.", 422, "INVALID_PDF") from exc
    total_chars = sum(len(p["text"]) for p in pages)
    if total_chars > _MAX_TOTAL_TEXT:
        raise DocumentError("Extracted PDF text exceeds the 200,000-character limit.", 422, "TEXT_TOO_LARGE")
    requested = [p["page_number"] for p in pages if p["needs_ocr"]]
    subset = b""
    if requested:
        try:
            writer = PdfWriter()
            for number in requested:
                page = reader.pages[number - 1]
                # Remove active content and annotations before sending pages to
                # an external processor. A fresh writer omits source catalog
                # actions, metadata, attachments, and other document-level data.
                for key in ("/Annots", "/AA", "/A"):
                    if key in page:
                        del page[key]
                writer.add_page(page)
            writer.add_metadata({})
            stream = BytesIO()
            writer.write(stream)
            subset = stream.getvalue()
            if not subset or len(subset) > MAX_SOURCE_BYTES:
                raise DocumentError("OCR page subset exceeds the permitted size.", 413, "OCR_SUBSET_TOO_LARGE")
        except DocumentError:
            raise
        except Exception as exc:
            raise DocumentError("Could not create a safe PDF page subset.", 422, "PDF_SUBSET_FAILED") from exc
    return {"source_sha256": hashlib.sha256(blob).hexdigest(), "page_count": count,
            "pages": pages, "requested_pages": requested, "ocr_pdf_blob": subset}


def _preflight_worker() -> int:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    try:
        payload = json.loads(sys.stdin.buffer.read(MAX_SOURCE_BYTES * 2 + 4096))
        blob = base64.b64decode(payload["blob"], validate=True)
        result = _preflight_inline(blob, bool(payload.get("force_external")))
        result["ocr_pdf_blob"] = base64.b64encode(result["ocr_pdf_blob"]).decode("ascii")
        sys.stdout.write(json.dumps({"result": result}, ensure_ascii=False))
        return 0
    except DocumentError as exc:
        sys.stdout.write(json.dumps({"error": {"message": str(exc), "status": exc.status, "code": exc.code}}))
        return 0
    except Exception:
        sys.stdout.write(json.dumps({"error": {"message": "PDF preflight failed.", "status": 422,
                                         "code": "PDF_PREFLIGHT_FAILED"}}))
        return 0


def preflight_pdf(blob: bytes, force_external: bool = False) -> dict:
    """Inspect PDF pages locally in a bounded child; never invokes OCR."""
    if not isinstance(blob, bytes) or not blob:
        raise DocumentError("Uploaded document is empty.", 400, "EMPTY_DOCUMENT")
    if len(blob) > MAX_SOURCE_BYTES:
        raise DocumentError("Document exceeds the 5 MB limit.", 413, "DOCUMENT_TOO_LARGE")
    payload = json.dumps({"blob": base64.b64encode(blob).decode("ascii"),
                          "force_external": bool(force_external)}).encode()
    if not _PREFLIGHT_SLOTS.acquire(blocking=False):
        raise DocumentError("PDF inspection is currently busy.", 429, "DOCUMENT_BUSY")
    try:
        process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--pdf-preflight"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        try:
            output, _ = process.communicate(payload, timeout=18)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise DocumentError("PDF inspection exceeded its time limit.", 422, "DOCUMENT_TIMEOUT") from None
        if process.returncode != 0:
            raise DocumentError("PDF inspection exceeded its resource limits.", 422, "DOCUMENT_RESOURCE_LIMIT")
        try:
            value = json.loads(output)
        except (ValueError, UnicodeError) as exc:
            raise DocumentError("PDF inspector returned invalid output.", 422, "DOCUMENT_PARSE_FAILED") from exc
        if isinstance(value, dict) and value.get("error"):
            err = value["error"]
            raise DocumentError(str(err.get("message", "PDF inspection failed.")),
                                int(err.get("status", 422)), str(err.get("code", "PDF_PREFLIGHT_FAILED")))
        result = value.get("result") if isinstance(value, dict) else None
        if not isinstance(result, dict):
            raise DocumentError("PDF inspector returned invalid output.", 422, "DOCUMENT_PARSE_FAILED")
        subset = base64.b64decode(result.pop("ocr_pdf_blob", ""), validate=True) if result.get("ocr_pdf_blob") else b""
        if result.get("source_sha256") != hashlib.sha256(blob).hexdigest():
            raise DocumentError("PDF inspector source fingerprint mismatch.", 422, "PREFLIGHT_MISMATCH")
        pages, requested = result.get("pages"), result.get("requested_pages")
        if (not isinstance(pages, list) or len(pages) != result.get("page_count") or
                not isinstance(requested, list) or requested != [p.get("page_number") for p in pages if p.get("needs_ocr")]):
            raise DocumentError("PDF inspector returned invalid page metadata.", 422, "PREFLIGHT_MISMATCH")
        if sum(len(p.get("text", "")) for p in pages if isinstance(p, dict)) > _MAX_TOTAL_TEXT:
            raise DocumentError("Extracted PDF text exceeds the 200,000-character limit.", 422, "TEXT_TOO_LARGE")
        result["ocr_pdf_blob"] = subset
        return result
    finally:
        _PREFLIGHT_SLOTS.release()


def _usage_error(message, code, status, usage=None):
    error = DocumentError(message, status, code)
    error.usage = usage or {}
    return error


def _safe_ocr_failure(response):
    """Normalize provider-service failures to fixed local messages/statuses."""
    code = response.get("code", "OCR_FAILED") if isinstance(response, dict) else "OCR_FAILED"
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", code):
        code = "OCR_FAILED"
    normalized = code.casefold().replace("-", "_")
    status = {
        "invalid_input": 400,
        "input_limit": 413,
        "ocr_page_limit": 413,
        "rate_limited": 429,
        "rate_limit": 429,
        "budget": 429,
        "budget_exceeded": 429,
        "calls": 429,
        "busy": 429,
        "service_unavailable": 503,
        "ocr_unavailable": 503,
        "ocr_not_configured": 503,
        "ocr_model_required": 503,
        "ocr_disabled": 503,
        "ocr_dependency_unavailable": 503,
        "timeout": 504,
        "provider_timeout": 504,
    }.get(normalized, 502)
    usage = response.get("usage", {}) if isinstance(response, dict) else {}
    if not isinstance(usage, dict):
        usage = {}
    return _usage_error("External OCR processing failed.", code, status, usage)


def _safe_ocr_exception(exc):
    code = getattr(exc, "code", "OCR_FAILED")
    usage = getattr(exc, "usage", {})
    return _safe_ocr_failure({"code": code, "usage": usage})


def _merge_page_text(local, external):
    """Append OCR-only lines while retaining original text and line order."""
    local = local or ""
    external = external or ""
    if not local.strip():
        return external
    seen = {re.sub(r"\s+", " ", line).strip().casefold()
            for line in local.splitlines() if line.strip()}
    additions = []
    for line in external.splitlines():
        normalized = re.sub(r"\s+", " ", line).strip().casefold()
        if not normalized:
            additions.append(line)
            continue
        if normalized in seen:
            continue
        additions.append(line)
    return "\n".join(part for part in (local.rstrip(), "\n".join(additions)) if part.strip())


def _safe_identifier(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^A-Za-z0-9._:/-]", "", value)[:150]


def ingest_pdf_hybrid(blob: bytes, filename: str, *, user_id: str, ocr_service,
                      language_hint: str = "auto", processing_mode: str = "auto") -> dict:
    try:
        return _ingest_pdf_hybrid(blob, filename, user_id=user_id, ocr_service=ocr_service,
                                 language_hint=language_hint, processing_mode=processing_mode)
    except DocumentError as exc:
        # A paid/cache-backed transcription may precede a local mapping failure.
        # No resume exists to own that result, so discard its private cache too.
        cleanup = getattr(ocr_service, "clear_document_cache", None)
        if isinstance(getattr(exc, "usage", None), dict) and callable(cleanup):
            try:
                cleanup(user_id, hashlib.sha256(blob).hexdigest())
            except (OSError, ValueError, sqlite3.Error):
                pass  # Preserve the original failure; cache also has a TTL.
        raise


def _ingest_pdf_hybrid(blob: bytes, filename: str, *, user_id: str, ocr_service,
                      language_hint: str = "auto", processing_mode: str = "auto") -> dict:
    """Import a PDF with optional OCR; OCR pages remain unconfirmed evidence."""
    if processing_mode not in {"auto", "external", "local"}:
        raise DocumentError("Invalid PDF processing mode.", 400, "INVALID_PROCESSING_MODE")
    if processing_mode == "local":
        result = ingest_document(blob, filename)
        result["usage"] = {"charged": False}
        return result
    preflight = preflight_pdf(blob, force_external=(processing_mode == "external"))
    requested = preflight["requested_pages"]
    if not requested:
        result = ingest_document(blob, filename)
        result["usage"] = {"charged": False}
        result["ocr"] = {"used": False, "pages": []}
        return result
    try:
        response = ocr_service.ocr_resume_document(
            user_id, preflight["ocr_pdf_blob"], "resume.pdf", requested,
            language_hint=language_hint, source_sha256=preflight["source_sha256"])
    except Exception as exc:
        raise _safe_ocr_exception(exc) from None
    if not isinstance(response, dict) or response.get("ok") is not True:
        raise _safe_ocr_failure(response)
    usage = response.get("usage", {})
    if not isinstance(usage, dict):
        usage = {}
    data = response.get("data")
    ocr_pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(ocr_pages, list):
        raise _usage_error("OCR response is invalid.", "OCR_INVALID_RESPONSE", 502, usage)
    received = []
    ocr_text = {}
    for item in ocr_pages:
        if not isinstance(item, dict) or type(item.get("page_number")) is not int or not isinstance(item.get("text"), str):
            raise _usage_error("OCR response is invalid.", "OCR_INVALID_RESPONSE", 502, usage)
        number, text = item["page_number"], item["text"]
        if number in received or number not in requested:
            raise _usage_error("OCR response page coverage does not match the request.", "OCR_PAGE_MISMATCH", 502, usage)
        if not text.strip() or len(text) > _MAX_OCR_PAGE_TEXT:
            raise _usage_error("OCR page text is empty or exceeds its limit.", "OCR_TEXT_LIMIT", 502, usage)
        if assess_text_quality(text, allow_sparse=True)["needs_ocr"]:
            raise _usage_error("OCR text failed readability checks.", "OCR_LOW_QUALITY", 422, usage)
        received.append(number)
        ocr_text[number] = text
    if sorted(received) != requested or sum(map(len, ocr_text.values())) > _MAX_OCR_TOTAL_TEXT:
        raise _usage_error("OCR response page coverage does not match the request.", "OCR_PAGE_MISMATCH", 502, usage)
    warnings = data.get("warnings", [])
    if not isinstance(warnings, list) or len(warnings) > 30 or any(not isinstance(w, str) or len(w) > 500 for w in warnings):
        raise _usage_error("OCR response warnings are invalid.", "OCR_INVALID_RESPONSE", 502, usage)

    page_texts = []
    for page in preflight["pages"]:
        number = page["page_number"]
        local = page["text"]
        if number in ocr_text:
            # Corrupt local glyphs must not contaminate a readable transcription.
            content = ocr_text[number] if page["quality"]["needs_ocr"] else _merge_page_text(local, ocr_text[number])
        else:
            content = local
        page_texts.append((number, content))
    merged = "\n\n".join(text for _, text in page_texts if text.strip())
    if not merged.strip() or len(merged) > _MAX_TOTAL_TEXT:
        raise _usage_error("Merged PDF text is empty or exceeds its limit.", "TEXT_TOO_LARGE", 422, usage)
    try:
        result = ingest_document(merged.encode("utf-8"), "extracted.txt")
        canonical = result.get("document")
        if not isinstance(canonical, dict):
            raise DocumentError("Resume extraction failed.", 422, "DOCUMENT_PARSE_FAILED")
        canonical = validate_resume(canonical)
    except DocumentError as exc:
        code = exc.code if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(exc.code)) else "DOCUMENT_PARSE_FAILED"
        status = exc.status if exc.status in {400, 413, 415, 422, 429, 503} else 422
        raise _usage_error("Resume extraction failed after OCR.", code, status, usage) from None
    except Exception:
        raise _usage_error("Resume extraction failed after OCR.", "DOCUMENT_PARSE_FAILED", 422, usage) from None
    source_id = preflight["source_sha256"]
    for evidence in canonical.get("evidence", []):
        evidence["source_id"] = source_id
        evidence["source_type"] = "import"
        evidence["status"] = "extracted_unconfirmed"
        matched = [number for number, text in page_texts if evidence.get("original_text") and evidence["original_text"] in text]
        evidence["location"] = f"page:{matched[0]}" if len(matched) == 1 else (
            ",".join(f"page:{n}" for n in matched[:5]) if matched else "document;page_uncertain")
    # Replace parser-text source reference with the immutable original PDF.
    source = {"filename": Path(str(filename).replace("\\", "/")).name[:120], "format": "pdf",
              "sha256": source_id, "method": "local_text+external_ocr" if requested else "local_text",
              "immutable": True}
    unconfirmed_note = "OCR-imported facts are unconfirmed; review them before using this resume."
    local_warnings = result.get("extraction", {}).get("warnings", [])
    combined_warnings = [str(x)[:500] for x in local_warnings[:30] if isinstance(x, str)]
    combined_warnings.extend(str(x)[:500] for x in warnings)
    combined_warnings.append(unconfirmed_note)
    provider = _safe_identifier(response.get("provider", ""))
    model = _safe_identifier(response.get("model", ""))
    extraction = {"text": merged, "language": canonical["language"],
                  "page_texts": [{"page_number": number, "text": text,
                      "method": "external_ocr" if number in ocr_text else "native_text"}
                      for number, text in page_texts],
                  "warnings": list(dict.fromkeys(combined_warnings)), "quality": result["extraction"].get("quality", 0),
                  "status": "needs_review", "method": "local_text+external_ocr",
                  "pages": preflight["page_count"], "ocr_pages": requested,
                  "ocr_used": True, "ocr_provider": provider, "ocr_model": model,
                  "local_quality": quality_summary(preflight["pages"]),
                  "quality_assessment": quality_summary([{"page_number": number,
                      "method": "external_ocr" if number in ocr_text else "native_text",
                      "quality": assess_text_quality(text, allow_sparse=number in ocr_text)}
                      for number, text in page_texts])}
    source["ocr_provider"] = provider
    source["ocr_model"] = model
    return {"document": canonical, "source": source, "source_blob": blob,
            "extraction": extraction,
            "ocr": {"used": True, "pages": requested,
                    "provider": provider, "model": model},
            "usage": usage}


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--pdf-preflight":
    raise SystemExit(_preflight_worker())
