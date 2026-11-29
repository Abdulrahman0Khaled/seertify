"""Private, at-most-once PDF OCR through the existing loopback cost guard.

No OCI credentials or SDK are used here. Unknown deliveries stay reserved.
"""
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import hashlib
import json
import os
import sqlite3
import time

import requests
from pypdf import PdfReader

BASE = "http://127.0.0.1:8765"
MAX_BYTES = 4 * 1024 * 1024


def enabled():
    return os.environ.get("RESUME_OCR_PROVIDER", "").strip() == "oci_guard"


def _request(path, *, blob=None, token=None):
    # Ignore proxies and redirects so neither CV bytes nor credentials can leave
    # the fixed local guard endpoint through environment configuration.
    with requests.Session() as session:
        session.trust_env = False
        headers = {"Authorization": "Bearer " + token,
                   "Content-Type": "application/octet-stream"} if token else {}
        method = "POST" if blob is not None else "GET"
        with session.request(method, BASE + path, data=blob, headers=headers,
                             timeout=(2, 70 if blob is not None else 2),
                             allow_redirects=False, stream=True) as response:
            data = bytearray()
            deadline = time.monotonic() + 75
            for chunk in response.iter_content(8192):
                data.extend(chunk)
                if len(data) > 2_000_000 or time.monotonic() > deadline:
                    raise ValueError("Guard response limit")
            return response.status_code, json.loads(data)


def status():
    result = {"enabled": False, "provider": "oci_guard", "model": "document-ocr",
              "languages": ["ar", "en"], "default_language": os.environ.get("OCI_OCR_DEFAULT_LANGUAGE", "ar"),
              "limits": {"max_pages": 5, "max_bytes": MAX_BYTES},
              "requires_upload_choice": True, "accounting": "guard_shared_pilot",
              "code": "OCR_UNAVAILABLE"}
    try:
        if os.environ.get("RESUME_OCR_ENABLED", "true").lower() not in {"1", "true", "yes"}:
            return {**result, "code": "OCR_DISABLED"}
        code, catalog = _request("/api/catalog")
        entry = next(x for x in catalog if x.get("id") == "pdf_ocr") if code == 200 else {}
        used, limit = entry.get("used"), entry.get("pilot")
        remaining = limit - used if type(limit) is int and type(used) is int else 0
        result.update(enabled=entry.get("enabled") is True and remaining >= 5,
                      remaining_units=max(0, remaining), reserved_units_per_request=5)
        result["code"] = "ok" if result["enabled"] else "OCR_DISABLED"
    except (OSError, ValueError, TypeError, AttributeError, StopIteration, requests.RequestException):
        pass
    return result


def _failure(code, *, uncertain=False):
    return {"ok": False, "data": None, "cached": False, "provider": "oci_guard",
            "code": code, "error": "Document OCR could not complete; review its status before retrying.",
            "usage": {"charged": uncertain, "cost_known": False}}


def process(service, user_id, blob, pages, *, language_hint="auto", source_sha256=None):
    from ai_service import AIError
    from pypdf.errors import PyPdfError
    dispatched = False
    claimed = False
    key = None
    try:
        user_id = service._user(user_id)
        if (not isinstance(blob, bytes) or not blob.startswith(b"%PDF-")
                or not 0 < len(blob) <= MAX_BYTES):
            return _failure("input_limit")
        if (not isinstance(pages, list) or not 1 <= len(pages) <= 5
                or any(type(p) is not int or not 1 <= p <= 15 for p in pages)
                or pages != sorted(set(pages))):
            return _failure("ocr_page_limit")
        language = os.environ.get("OCI_OCR_DEFAULT_LANGUAGE", "ar") if language_hint == "auto" else language_hint
        if language not in {"ar", "en"}:
            return _failure("invalid_input")
        reader = PdfReader(BytesIO(blob), strict=True)
        if reader.is_encrypted or len(reader.pages) != len(pages):
            return _failure("invalid_input")
        source = source_sha256 or hashlib.sha256(blob).hexdigest()
        if not isinstance(source, str) or len(source) != 64 or any(c not in "0123456789abcdef" for c in source):
            return _failure("invalid_input")
        period = datetime.now(timezone.utc).strftime("%Y-%m")
        key = hashlib.sha256(json.dumps([period, source, hashlib.sha256(blob).hexdigest(),
                                        pages, language, "oci-guard-pages-1"]).encode()).hexdigest()
        with closing(service._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS oci_ocr_jobs(
                user_id TEXT NOT NULL, job_key TEXT NOT NULL, period TEXT NOT NULL,
                state TEXT NOT NULL, units INTEGER NOT NULL, created REAL NOT NULL,
                PRIMARY KEY(user_id,job_key))""")
            db.execute("BEGIN IMMEDIATE")
            cached = db.execute("SELECT data FROM ai_cache WHERE user_id=? AND cache_key=? AND expires>?",
                                (user_id, key, time.time())).fetchone()
            if cached:
                from resume_ocr_schema import validate_ocr_response
                data = validate_ocr_response(json.loads(cached["data"])["data"], pages)
                return {"ok": True, "data": data, "cached": True, "code": "ok",
                        "provider": "oci_guard", "model": "document-ocr", "usage": {"charged": False}}
            if db.execute("SELECT 1 FROM oci_ocr_jobs WHERE user_id=? AND job_key=?",
                          (user_id, key)).fetchone():
                return _failure("busy", uncertain=True)
            used = db.execute("SELECT coalesce(sum(units),0) FROM oci_ocr_jobs WHERE user_id=? AND period=?",
                              (user_id, period)).fetchone()[0]
            user_limit = int(os.environ.get("OCI_OCR_USER_MONTHLY_UNITS", "10"))
            if not 5 <= user_limit <= 120 or used + 5 > user_limit:
                return _failure("budget_exceeded")
            # Never retry this key after a crash or an ambiguous response.
            db.execute("INSERT INTO oci_ocr_jobs VALUES(?,?,?,?,?,?)",
                       (user_id, key, period, "unknown", 5, time.time()))
        claimed = True
        if not status()["enabled"]:
            _unclaim(service, user_id, key)
            return _failure("ocr_disabled")
        token_path = Path(os.environ.get("OCI_GUARD_TOKEN_FILE", "/home/ubuntu/zero-cost-guard/api_token"))
        token = token_path.read_text().strip()
        if not token or "\n" in token or "\r" in token:
            raise ValueError("Invalid guard credential")
        dispatched = True
        code, response = _request("/api/extra/pdf_ocr?language=" + language, blob=blob, token=token)
        if code in {403, 429}:
            # Current guard rejects these before invoking its OCI sender.
            _unclaim(service, user_id, key)
            return _failure("rate_limited" if code == 429 else "ocr_disabled")
        if code != 200:
            return _failure("OCR_UNAVAILABLE", uncertain=True)
        raw_pages = response["result"]["pages"]
        if (not isinstance(raw_pages, list) or len(raw_pages) != len(pages)
                or [x.get("page_number") for x in raw_pages] != list(range(1, len(pages) + 1))):
            raise ValueError("Invalid page mapping")
        from resume_ocr_schema import validate_ocr_response
        data = validate_ocr_response({"pages": [
            {"page_number": original, "text": page["text"]}
            for original, page in zip(pages, raw_pages)], "warnings": []}, pages)
        envelope = {"_task": "resume_ocr", "source_sha256": source, "data": data}
        with closing(service._connect()) as db, db:
            db.execute("UPDATE oci_ocr_jobs SET state='complete' WHERE user_id=? AND job_key=?", (user_id, key))
            db.execute("INSERT OR REPLACE INTO ai_cache VALUES(?,?,?,?)",
                       (user_id, key, json.dumps(envelope, ensure_ascii=False), time.time() + 86400))
        return {"ok": True, "data": data, "cached": False, "code": "ok",
                "provider": "oci_guard", "model": "document-ocr",
                "usage": {"charged": True, "cost_known": False, "reserved_units": 5,
                          "unit": "guard_document_ocr", "period": period}}
    except (AIError, PyPdfError, OSError, ValueError, TypeError, KeyError, sqlite3.Error, requests.RequestException):
        if claimed and not dispatched:
            _unclaim(service, user_id, key)
        return _failure("OCR_UNAVAILABLE", uncertain=dispatched)


def _unclaim(service, user_id, key):
    with closing(service._connect()) as db, db:
        db.execute("DELETE FROM oci_ocr_jobs WHERE user_id=? AND job_key=?", (user_id, key))
