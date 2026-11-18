"""Reproducible offline synthetic Arabic/English quality comparison."""
import json
import os
from pathlib import Path
import re
import statistics
import time
import unicodedata
from unittest.mock import patch

from resume_ingestion import preflight_pdf
from resume_quality import assess_text_quality
from tests.test_resume_quality_diacritics import ARABIC


SAMPLES = [
    ("arabic_plain", "مهندسة برمجيات تعمل على بناء وتطوير الأنظمة الداخلية", False),
    ("arabic_diacritics", ARABIC, False),
    ("mixed_diacritics", ARABIC + " Python SQL developer", False),
    ("english", "Software engineer building reliable Python APIs and SQL databases.", False),
    ("english_accents", "Résumé engineer develops reliable software and manages technical projects.", False),
    ("empty", "", True),
    ("arabic_fragmented", "م ه ن د س ب ر م ج ي ا ت م ت خ ص ص ف ي ع ل م ا ل ب ي ا ن ا ت", True),
    ("english_fragmented", "a b c d e f g h i j k l m n o p q r s t u v w x", True),
    ("cid", "Engineer with unreadable (cid:123) symbols in the profile.", True),
    ("replacement", "مهندس برمجيات يتضمن نصه حرفًا تالفًا � ضمن الخبرات والمهارات", True),
    ("control", "A long enough synthetic text with a null\x00control character.", True),
    ("repeated_marked_glyph", "اَ" * 25, True),
]


def normalized(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text)
                   if not char.isspace() and not unicodedata.category(char).startswith(("M", "C")))


def edit_distance(first, second):
    previous = list(range(len(second) + 1))
    for index, char in enumerate(first, 1):
        current = [index]
        for offset, other in enumerate(second, 1):
            current.append(min(current[-1] + 1, previous[offset] + 1,
                               previous[offset-1] + (char != other)))
        previous = current
    return previous[-1]


def benchmark():
    from weasyprint import HTML
    report = {"fixture_kind": "synthetic_offline", "samples": len(SAMPLES),
              "cloud_calls": 0, "llm_calls": 0, "versions": {}}
    for enabled in [False, True]:
        results, timings = [], []
        with patch.dict(os.environ, {"RESUME_TEXT_QUALITY_V2": str(enabled).lower()}):
            for name, text, expected in SAMPLES:
                quality = assess_text_quality(text)
                results.append({"id": name, "expected_needs_ocr": expected,
                                "actual_needs_ocr": quality["needs_ocr"], "reasons": quality["reasons"]})
            for _ in range(100):
                started = time.perf_counter()
                for _, text, _ in SAMPLES:
                    assess_text_quality(text)
                timings.append((time.perf_counter() - started) * 1000 / len(SAMPLES))
        report["versions"]["v2" if enabled else "v1"] = {
            "correct": sum(r["expected_needs_ocr"] == r["actual_needs_ocr"] for r in results),
            "false_ocr_routes": sum(not r["expected_needs_ocr"] and r["actual_needs_ocr"] for r in results),
            "missed_corruption": sum(r["expected_needs_ocr"] and not r["actual_needs_ocr"] for r in results),
            "median_ms_per_text": round(statistics.median(timings), 4), "results": results}
    records = []
    for language, text in [("ar", ARABIC), ("en", "Software engineer with experience building reliable Python services and SQL databases.")]:
        direction = "rtl" if language == "ar" else "ltr"
        blob = HTML(string=f'<html lang="{language}" dir="{direction}"><body><p>{text}</p></body></html>').write_pdf()
        for enabled in [False, True]:
            with patch.dict(os.environ, {"RESUME_TEXT_QUALITY_V2": str(enabled).lower()}):
                result = preflight_pdf(blob)
            expected = normalized(text)
            actual = normalized(result["pages"][0]["text"])
            records.append({"language": language, "version": "v2" if enabled else "v1",
                "requested_ocr_pages": result["requested_pages"], "method": result["pages"][0]["method"],
                "normalized_character_error_rate": round(edit_distance(expected, actual)/len(expected), 4)})
    report["synthetic_pdf_integration"] = records
    return report


if __name__ == "__main__":
    result = benchmark()
    target = Path(__file__).resolve().parents[1] / "docs/oracle-ai-review/document-quality-benchmark.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({"samples": result["samples"], "cloud_calls": 0,
                      "correct": {k: v["correct"] for k, v in result["versions"].items()}}))
