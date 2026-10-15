#!/usr/bin/env python3
"""تشخيص الجذر: هل بنية الأسطر تصل سليمة من ملفات PDF؟"""
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
import cv_parser  # noqa: E402

TERMINAL = ".!?:;،؛»)\"'"
PUA = re.compile(r"[\ue000-\uf8ff]")

CASES = [
    ("98a59730-5afd-4ae6-821d-f63a3dcf7fd2", "عبدالرحمن"),
    ("c64cd764-ff3d-4dde-a9f7-870bd917fb10", "ديما"),
    ("f967ad9e-9348-4fcf-ad51-4607ad71c8e0", "مرام"),
]

print(f"{'السيرة':<12} {'أسطر':>5} {'مقطوعة':>7} {'نسبة':>6} {'Wingdings/PUA':>13} {'أقسام':>6}")
print("─" * 62)
summary = {}
for uid, label in CASES:
    path = sorted((ROOT / "user_spaces" / uid / "cv" / "originals").glob("*/text.txt"))
    if not path:
        continue
    text = path[0].read_text(encoding="utf-8", errors="replace")
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    # «سطر مقطوع» = سطر لا ينتهي بترقيم واللاحق يبدأ بحرف صغير
    broken = sum(
        1 for i in range(len(lines) - 1)
        if lines[i] and lines[i][-1] not in TERMINAL
        and lines[i + 1][:1].islower()
    )
    pua = len(PUA.findall(text))
    sections = cv_parser.split_sections(cv_parser.repair_text(text))
    pct = (broken / max(1, len(lines) - 1)) * 100
    summary[label] = (len(lines), broken, pua)
    print(f"{label:<12} {len(lines):>5} {broken:>7} {pct:>5.0f}% {pua:>13} {len(sections):>6}")

print()
print("=== عيّنة: أسطر مقطوعة من سيرة ديما ===")
text = sorted((ROOT / "user_spaces" / "c64cd764-ff3d-4dde-a9f7-870bd917fb10" / "cv" / "originals").glob("*/text.txt"))[0].read_text()
lines = [l for l in text.split("\n") if l.strip()]
for i in range(6, 16):
    flag = "⛔" if (lines[i][-1] not in TERMINAL and lines[i + 1][:1].islower()) else "  "
    print(f"  {flag} {lines[i][:74]!r}")

print()
print("=== عيّنة: رموز نقطية خاصة في سيرة مرام ===")
mtext = sorted((ROOT / "user_spaces" / "f967ad9e-9348-4fcf-ad51-4607ad71c8e0" / "cv" / "originals").glob("*/text.txt"))[0].read_text()
chars = {}
for ch in PUA.findall(mtext):
    chars[ch] = chars.get(ch, 0) + 1
for ch, n in sorted(chars.items(), key=lambda kv: -kv[1])[:6]:
    print(f"  U+{ord(ch):04X}  ×{n:<4} اسمه: {unicodedata.name(ch, '?')[:48]}")
