"""Bounded, offline script hints and derived search keys.

Neither a script hint nor a normalized key proves language proficiency, job
eligibility, document identity, or candidate skill ownership. Preserve sources.
"""
from __future__ import annotations

import os
import re
import unicodedata

MAX_TEXT_CHARS = 100_000
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ALEF = str.maketrans("أإآٱ", "اااا")
_FORMAT = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _bounded_text(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError("Text must be a string")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError("Text exceeds local language analysis limit")
    return text


def normalize_search_text(text: str) -> str:
    """Create a derived retrieval key; retain technical symbols and Arabic ة/ه.

    Do not replace original evidence, URLs, identifiers, or eligibility clauses
    with this representation. No stemming, translation, or synonym invention.
    """
    text = unicodedata.normalize("NFKC", _bounded_text(text))
    text = _FORMAT.sub("", text).replace("\u0640", "")
    text = "".join(char for char in text
                   if not (unicodedata.category(char) == "Mn"
                           and "ARABIC" in unicodedata.name(char, "")))
    text = text.translate(_DIGITS).translate(_ALEF).casefold()
    return re.sub(r"\s+", " ", text).strip()


def script_profile(text: str, *, minimum_letters: int = 12) -> dict:
    """Describe script distribution without claiming an identified language."""
    text = unicodedata.normalize("NFKC", _bounded_text(text))
    if type(minimum_letters) is not int or not 1 <= minimum_letters <= 1000:
        raise ValueError("Invalid minimum letter count")
    counts = {"arabic": 0, "latin": 0, "other": 0}
    for char in text:
        if not unicodedata.category(char).startswith("L"):
            continue
        name = unicodedata.name(char, "")
        key = "arabic" if "ARABIC" in name else "latin" if "LATIN" in name else "other"
        counts[key] += 1
    total = sum(counts.values())
    script = "unknown"
    if total >= minimum_letters:
        substantial = [key for key, value in counts.items() if value >= 3 and value / total >= .20]
        if len(substantial) > 1:
            script = "mixed"
        elif substantial:
            script = substantial[0]
    return {"script": script, "letter_count": total, "counts": counts,
            "language_verified": False}


def experimental_script_hint(text: str) -> dict:
    """Feature-flagged entry point; disabled by default and never calls a service."""
    if os.environ.get("LOCAL_LANGUAGE_HINTS_ENABLED", "").strip().lower() not in {"1", "true", "yes"}:
        return {"enabled": False, "script": "unknown", "language_verified": False}
    return {"enabled": True, **script_profile(text)}
