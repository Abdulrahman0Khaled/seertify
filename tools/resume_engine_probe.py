#!/usr/bin/env python3
"""Offline synthetic probe for the existing resume document pipeline.

Run with: .runtime/resume-venv/bin/python tools/resume_engine_probe.py
No network, API credentials, real CV data, or file output are used.
"""
from __future__ import annotations

import importlib.metadata
import io
import json
import shutil
import sys
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, ".")
from resume_documents import DocumentError, capabilities, render_document  # noqa: E402

FIXTURE = {
    "language": "ar", "career_level": "mid",
    "basics": {"name": "مها سالم", "label": "مهندسة برمجيات", "email": "m.salem@example.test",
                "phone": "+971 50 000 0000", "location": "دبي", "summary": "خبرة في تطوير الأنظمة وتحسين موثوقيتها.",
                "url": "", "profiles": []},
    "work": [{"name": "شركة مثال", "position": "مهندسة برمجيات", "startDate": "2021-01",
               "endDate": "2024-06", "summary": "طورت خدمات رقمية.",
               "highlights": ["حسنت موثوقية واجهات البرمجة بنسبة 20٪."],
               "technologies": ["Python"], "employment_type": "", "results": []}],
    "education": [], "certificates": [], "skills": [{"name": "تطوير البرمجيات", "keywords": [], "level": "", "category": ""}],
    "projects": [], "languages": [], "sections": [],
    "section_order": ["summary", "work", "education", "skills", "projects", "certificates", "languages"],
}


def version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def main() -> None:
    docx = render_document(FIXTURE, "docx", "arabic-professional")
    with zipfile.ZipFile(io.BytesIO(docx["blob"])) as package:
        root = ET.fromstring(package.read("word/document.xml"))
        all_text = "".join(node.text or "" for node in root.iter()
                           if node.tag.endswith("}t"))
        bidi_count = sum(1 for node in root.iter()
                         if node.tag.endswith("}bidi") or node.tag.endswith("}rtl"))
    html = render_document(FIXTURE, "html", "arabic-professional")
    json_result = render_document(FIXTURE, "json", "arabic-professional")
    try:
        render_document(FIXTURE, "pdf", "arabic-professional")
        pdf = {"status": "generated"}
    except DocumentError as exc:
        pdf = {"status": "unavailable", "code": exc.code, "message": str(exc)}
    installed = {"python-docx": version("python-docx"), "pypdf": version("pypdf"),
                 "pdfplumber": version("pdfplumber"), "pydantic": version("pydantic")}
    report = {
        "runtime": {"python": sys.version.split()[0], "packages": installed,
                    "executables": {name: shutil.which(name) for name in ("libreoffice", "soffice")}},
        "existing_capabilities": capabilities(),
        "synthetic_fixture": "Arabic-only fictional test content; in-memory only",
        "checks": {
            "docx": {"status": docx["validation"]["status"], "bytes": len(docx["blob"]),
                     "artifact_contains_name": "مها سالم" in all_text,
                     "artifact_contains_percent_and_arabic": "20٪" in all_text,
                     "bidi_xml_markers": bidi_count, "text_extraction": "passed" if "شركة مثال" in all_text else "failed",
                     "warnings": docx["validation"].get("warnings", [])},
            "html": {"status": html["validation"]["status"], "bytes": len(html["blob"]),
                     "rtl_document": 'dir="rtl"' in html["blob"].decode("utf-8"),
                     "contains_arabic": "مها سالم" in html["blob"].decode("utf-8")},
            "json": {"status": json_result["validation"]["status"], "bytes": len(json_result["blob"]),
                     "contains_arabic": "مها سالم" in json_result["blob"].decode("utf-8")},
            "pdf": pdf,
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
