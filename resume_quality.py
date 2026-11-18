"""Deterministic extraction diagnostics; never a proof of completeness or truth."""
from __future__ import annotations

import re
import os
import unicodedata


def assess_text_quality(text, *, has_images=False, extraction_failed=False, allow_sparse=False):
    text = text if isinstance(text, str) else ""
    visible = re.sub(r"\s", "", text)
    count = len(visible)
    letters = sum(char.isalpha() for char in visible)
    private = sum(unicodedata.category(char) == "Co" for char in visible)
    controls = sum(unicodedata.category(char) == "Cc" and char not in "\n\r\t\f" for char in text)
    quality_v2 = os.environ.get("RESUME_TEXT_QUALITY_V2", "").lower() in {"1", "true", "yes"}
    # Arabic vowel marks are not word boundaries. Use a diagnostic copy only:
    # the original transcript remains byte-for-byte unchanged in the caller.
    diagnostic = text
    if quality_v2:
        diagnostic = "".join(char for char in unicodedata.normalize("NFKC", text)
                             if not unicodedata.category(char).startswith("M"))
    tokens = re.findall(r"[^\W\d_]+", diagnostic, re.UNICODE)
    singles = sum(len(token) == 1 for token in tokens) / max(1, len(tokens))
    reasons = []
    if extraction_failed:
        reasons.append("local_extraction_failed")
    if not count:
        reasons.append("no_text")
    elif count < 25 and not allow_sparse:
        reasons.append("sparse_text")
    if "\ufffd" in text or re.search(r"\(cid:\s*\d+\)", text, re.I):
        reasons.append("replacement_or_cid_markers")
    if controls or (private and private / max(1, count) > .02):
        reasons.append("invalid_or_private_glyphs")
    if count >= 30 and letters / count < .25:
        reasons.append("low_letter_density")
    if len(tokens) >= 15 and singles > .6:
        reasons.append("fragmented_text")
    if re.search(r"([^\W\d_])\1{11,}", diagnostic):
        reasons.append("repeated_glyphs")
    if has_images and count < 120 and not allow_sparse:
        reasons.append("image_with_sparse_text")
    return {"version": "2" if quality_v2 else "1", "status": "needs_ocr" if reasons else "usable",
            "needs_ocr": bool(reasons), "reasons": reasons,
            "score": round(max(0, 1 - len(reasons) * .3), 2),
            "metrics": {"visible_characters": count, "letter_ratio": round(letters / max(1, count), 3),
                        "single_character_token_ratio": round(singles, 3), "has_images": bool(has_images)},
            "limitations": ["Heuristic text usability does not establish extraction completeness or factual truth."]}


def pdf_page_texts(reader, blob):
    """Inspect native text, then try local layout extraction on suspect pages.

    Invoked only inside the callers' resource-limited PDF subprocesses.
    """
    from io import BytesIO
    result = []
    for number, page in enumerate(reader.pages, 1):
        failed, images = False, False
        try:
            text = page.extract_text() or ""
        except Exception:
            text, failed = "", True
        try:
            resources = page.get("/Resources", {}).get_object()
            objects = resources.get("/XObject", {}).get_object()
            images = any(obj.get_object().get("/Subtype") == "/Image" for obj in objects.values())
        except Exception:
            pass
        assessment = assess_text_quality(text, has_images=images, extraction_failed=failed)
        result.append({"page_number": number, "text": text, "method": "pypdf",
                       "quality": assessment, "needs_ocr": assessment["needs_ocr"]})
    suspect = [page for page in result if page["needs_ocr"]]
    if suspect:
        try:
            import pdfplumber
            with pdfplumber.open(BytesIO(blob)) as pdf:
                for entry in suspect:
                    try:
                        alternative = pdf.pages[entry["page_number"] - 1].extract_text(layout=True) or ""
                        quality = assess_text_quality(alternative, has_images=entry["quality"]["metrics"]["has_images"])
                        rank = lambda q: (not q["needs_ocr"], q["score"], q["metrics"]["visible_characters"])
                        if rank(quality) > rank(entry["quality"]):
                            entry.update(text=alternative, quality=quality, method="pdfplumber",
                                         needs_ocr=quality["needs_ocr"])
                    except Exception:
                        entry["fallback_failed"] = True
        except ImportError:
            pass
        except Exception:
            for entry in suspect:
                entry["fallback_failed"] = True
    return result


def quality_summary(pages):
    version = "2" if any(p["quality"].get("version") == "2" for p in pages) else "1"
    return {"version": version, "status": "needs_review" if any(p["quality"]["needs_ocr"] for p in pages) else "usable",
            "pages": [{"page_number": p["page_number"], "method": p.get("method", ""),
                       **p["quality"]} for p in pages],
            "requires_user_review": True, "completeness_verified": False}
