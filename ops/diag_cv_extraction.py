#!/usr/bin/env python3
"""تشخيص: ماذا يستخرج محلّل السير فعلاً من سيرة كل مستخدم؟"""
import json
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

import cv_parser  # noqa: E402

for uid, label in [
    ("c64cd764-ff3d-4dde-a9f7-870bd917fb10", "ديما الغامدي"),
    ("98a59730-5afd-4ae6-821d-f63a3dcf7fd2", "عبدالرحمن خالد"),
    ("f967ad9e-9348-4fcf-ad51-4607ad71c8e0", "مرام"),
]:
    space = ROOT / "user_spaces" / uid
    text = ""
    for candidate in sorted((space / "cv" / "originals").glob("*/text.txt")):
        text = candidate.read_text(encoding="utf-8", errors="replace")
    if not text and (space / "cv" / "cv_text.txt").exists():
        text = (space / "cv" / "cv_text.txt").read_text(encoding="utf-8", errors="replace")
    parsed = cv_parser.parse_cv(text)
    print("═" * 68)
    print(f"  {label}")
    print(f"    المسمّى الأساسي : {parsed['title']!r}")
    print(f"    كل المسمّيات    : {parsed['titles']}")
    print(f"    الجهات          : {parsed['companies']}")
    print(f"    القطاعات        : {parsed['industries']}")
    print(f"    الخبرات ({len(parsed['experience_entries'])}):")
    for entry in parsed["experience_entries"]:
        span = f"{entry['start'] or '?'}–{'الآن' if entry['current'] else (entry['end'] or '?')}"
        print(f"       • {entry['title'][:42]:<42} | {entry['company'][:28]:<28} | {span}")
    print(f"    الشهادات ({len(parsed['certifications'])}):")
    for cert in parsed["certifications"][:6]:
        print(f"       • {cert['name'][:48]:<48} | {cert['issuer'][:26]:<26} | {cert['year']}")
    print(f"    المشاريع ({len(parsed['projects'])}): {[p['name'][:34] for p in parsed['projects']]}")
    print(f"    المهارات        : {len(parsed['skills'])}")
    print(f"    استعلامات ({len(parsed['suggested_queries'])}): {parsed['suggested_queries']}")
