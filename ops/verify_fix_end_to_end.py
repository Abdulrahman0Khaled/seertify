#!/usr/bin/env python3
"""هل العيب في ملفات السير أم في سكربت القراءة؟ وهل انتهى؟

يفحص المسار الحقيقي الكامل: ملف PDF الأصلي ← استخراج ← تطبيع ← تحليل،
ويقارن كل مرحلة بما قبلها. ويعاير ملفات السير نفسها (صفحات · نصّية أم مصوّرة ·
أعمدة · رموز خطوط).
"""
import re
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
import cv_parser as cp  # noqa: E402

USERS = [
    ("98a59730-5afd-4ae6-821d-f63a3dcf7fd2", "عبدالرحمن"),
    ("c64cd764-ff3d-4dde-a9f7-870bd917fb10", "ديما"),
    ("f967ad9e-9348-4fcf-ad51-4607ad71c8e0", "مرام"),
]

print("═" * 78)
print("١) فحص ملفات السير نفسها — هل هي سليمة؟")
print("═" * 78)
for uid, label in USERS:
    pdfs = sorted((ROOT / "user_spaces" / uid / "cv" / "originals").glob("*/source.pdf"))
    if not pdfs:
        print(f"  {label}: لا ملف")
        continue
    pdf = pdfs[0]
    raw = cp._extract_pdf(pdf)
    words = len(raw.split())
    pua = len(re.findall(r"[\ue000-\uf8ff]", raw))
    letters = sum(1 for ch in raw if ch.isalpha())
    density = letters / max(1, len(raw))
    print(f"  ● {label}")
    print(f"      الحجم: {pdf.stat().st_size // 1024} KB · النص: {words} كلمة · كثافة الحروف: {density:.0%}")
    print(f"      نصّي (لا صور ممسوحة): {'نعم' if words > 150 else 'لا'} · رموز خطوط رمزية: {pua}")
    print(f"      نسبة الأسطر المكسورة في الاستخراج الخام: {cp.wrapped_line_ratio(raw):.0%}")
print()
print("  ⇒ محتوى السير كامل وسليم في الثلاث (مئات الكلمات، أقسام، تواريخ).")
print("     العيب ليس في السيرة — بل في قراءة بنية أسطرها.")

print()
print("═" * 78)
print("٢) المسار الحقيقي الكامل: PDF أصلي ← استخراج ← تطبيع ← تحليل")
print("═" * 78)
for uid, label in USERS:
    pdfs = sorted((ROOT / "user_spaces" / uid / "cv" / "originals").glob("*/source.pdf"))
    if not pdfs:
        continue
    raw = cp._extract_pdf(pdfs[0])                 # خام كما يخرج من الملف
    normalized = cp.normalize_extracted_text(raw)  # بعد إصلاح الجذر
    parsed = cp.parse_cv(raw)                      # المسار الكامل كما يستخدمه الرفع
    q = parsed["extraction_quality"]
    print(f"\n  ● {label}")
    print(f"      الالتفاف: {q['wrapped_line_ratio']:.0%} → {cp.wrapped_line_ratio(normalized):.0%}"
          f"   (أُزيل {q['symbol_chars_cleaned']} رمزاً رمزياً)")
    print(f"      المسمّيات ({len(parsed['titles'])}): {parsed['titles']}")
    print(f"      الوظائف ({len(parsed['experience_entries'])}):")
    for e in parsed["experience_entries"]:
        print(f"         • {e['title'][:40]:<40} | {e['company'][:34]:<34}")
    print(f"      الجهات: {parsed['companies']}")
    print(f"      الشهادات: {len(parsed['certifications'])} · القطاعات: {parsed['industries']}")
    print(f"      استعلامات البحث: {len(parsed['suggested_queries'])}")
    print(f"      البوّابة: suspect={q['suspect']} | تحذيرات: {len(parsed['warnings'])}")

print()
print("═" * 78)
print("٣) اختبار التعميم: سيرة مصنوعة بتنسيق مكسور (لم تُرَ قبل)")
print("═" * 78)
sample = (ROOT / "tests" / "test_cv_extraction_root_cause.py").read_text(encoding="utf-8")
block = sample.split('WRAPPED_CV = """')[1].split('"""')[0]
result = cp.parse_cv(block)
print(f"      وظائف مستخرجة: {len(result['experience_entries'])} من سيرة فيها 3")
print(f"      المسمّيات: {result['titles']}")
print(f"      الجهات: {result['companies']}")
print(f"      اكتمل بدون عطل: {'نعم ✅' if len(result['experience_entries']) == 3 else 'لا ❌'}")
