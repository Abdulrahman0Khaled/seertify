#!/usr/bin/env python3
"""تحقّق من إصلاحات محلّل السيرة: عربي، إنجليزي، نص مكسور، والمسمّى الوظيفي."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv_parser  # noqa: E402

AR_CV = """
سارة العتيبي
الرياض، المملكة العربية السعودية | 0500000000 | sara@example.com

الملخص المهني
محاسبة بخبرة 5 سنوات في إعداد التقارير المالية والميزانيات والزكاة.

الخبرات العملية
محاسب أول - شركة الأفق | 2020 - 2024
أعمال إدارية وإعداد الفواتير والتحصيل، ومتابعة المدينون والدائنون.
تقييم الأداء والمشتريات وإدارة المخزون.

المهارات التقنية
إكسل | مايكروسوفت أوفيس | إدارة الوقت | العمل الجماعي | مهارات التواصل
التفكير النقدي | حل المشكلات | الاهتمام بالتفاصيل | العمل تحت الضغط

التعليم
بكالوريوس محاسبة - جامعة الملك سعود | 2019
"""

BROKEN = "Skills: Marketi ng Materials Design | Adobe Afte r Effects | typograph y"
EN_CV = Path("/home/ubuntu/ai-job-search/user_spaces/f967ad9e-9348-4fcf-ad51-4607ad71c8e0"
             "/cv/originals/93f8d25c568a428c858da33dfc4135a7/text.txt")

passed = failed = 0


def check(label, got, want):
    global passed, failed
    ok = got == want if not callable(want) else want(got)
    if ok:
        passed += 1
        print(f"  ✅ {label}")
    else:
        failed += 1
        print(f"  ❌ {label} — {got!r}")


print(f"القاموس: {len(cv_parser.SKILL_ALIASES)} مهارة معروفة\n")

print("═══ 1. سيرة عربية ═══")
ar = cv_parser.parse_cv(AR_CV)
ar_sk = set(ar.get("skills") or [])
print(f"  المهارات المستخرجة ({len(ar_sk)}): {', '.join(sorted(ar_sk))}")
for expected in ("accounting", "financial-reporting", "budgeting", "taxation",
                 "invoicing", "excel", "microsoft-office", "teamwork",
                 "time-management", "communication", "problem-solving",
                 "attention-to-detail", "inventory-management", "procurement"):
    check(f"العثور على {expected}", expected in ar_sk, True)
check("عدد مهارات السيرة العربية > 10", len(ar_sk) > 10, True)

print("\n═══ 2. النص المكسور من PDF ═══")
fixed = cv_parser.repair_text(BROKEN)
check("إصلاح 'Marketi ng'", "Marketing" in fixed, True)
check("إصلاح 'Afte r Effects'", "After Effects" in fixed, True)
broken_skills = set(cv_parser.extract_skills(fixed))
check("استخراج after-effects من نص مكسور", "after-effects" in broken_skills, True)

print("\n═══ 3. سيرة مرام الإنجليزية (عدم انحدار) ═══")
if EN_CV.is_file():
    en = cv_parser.parse_cv(EN_CV.read_text())
    en_sk = en.get("skills") or []
    print(f"  المهارات: {len(en_sk)}  |  المسمّى: {en.get('title')!r}")
    print(f"  الاستعلامات: {en.get('suggested_queries')}")
    check("مهارات ≥ 30", len(en_sk) >= 30, True)
    check("المسمّى الوظيفي لم يبقَ فارغاً", bool(en.get("title")), True)
    for expected in ("graphic-design", "brand-identity", "adobe-photoshop",
                     "adobe-illustrator", "after-effects", "canva", "logo-design",
                     "print-production", "branding"):
        check(f"العثور على {expected}", expected in set(en_sk), True)
else:
    print("  (ملف مرام غير موجود — تُخطّى)")

print(f"\n{'─' * 46}\nالنتيجة: {passed} نجح · {failed} فشل")
sys.exit(1 if failed else 0)
