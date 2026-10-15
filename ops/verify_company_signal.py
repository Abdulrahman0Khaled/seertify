#!/usr/bin/env python3
"""تحقق حيّ: هل تُفيد الجهات والقطاعات المستخرجة من السيرة في الترتيب؟"""
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
import web_app  # noqa: E402

USERS = [
    ("f967ad9e-9348-4fcf-ad51-4607ad71c8e0", "مرام (مصممة جرافيك)"),
    ("c64cd764-ff3d-4dde-a9f7-870bd917fb10", "ديما (محللة بيانات)"),
]

CASES_BY_USER = {
    "f967ad9e-9348-4fcf-ad51-4607ad71c8e0": [
        ("وظيفة في جهة عملها السابقة", "Graphic Designer", "Cyber Seeks",
         "We are hiring a graphic designer to build brand identity and marketing materials.", ["design", "branding"]),
        ("وظيفة في قطاعها (بجهة أخرى)", "Graphic Designer", "Nahdi Media House",
         "Graphic design role covering brand identity, visual identity and marketing campaigns.", ["design"]),
        ("وظيفة لا علاقة لها", "Nurse", "Riyadh Medical Center",
         "Registered nurse required for inpatient ward, patient care and clinical documentation.", ["nursing"]),
    ],
    "c64cd764-ff3d-4dde-a9f7-870bd917fb10": [
        ("وظيفة في جهة عملها السابقة", "Data Analyst", "Saudi Ground Service",
         "Data analyst to build reporting pipelines and dashboards for ground operations.", ["sql", "power-bi", "excel"]),
        ("وظيفة في قطاعها (بجهة أخرى)", "Data Analyst", "Noon Retail Group",
         "Data analyst role focused on retail e-commerce analytics and product content reporting.", ["sql", "power-bi"]),
        ("وظيفة لا علاقة لها", "Nurse", "Riyadh Medical Center",
         "Registered nurse required for inpatient ward, patient care and clinical documentation.", ["nursing"]),
    ],
}

for uid, label in USERS:
    profile = web_app.load_profile({"id": uid, "email": "", "name": ""})
    print("═" * 76)
    print(f"  {label}")
    print(f"    ملف المستخدم: title={profile.get('title')!r}")
    print(f"    الجهات ({len(profile.get('companies') or [])}): {profile.get('companies')}")
    print(f"    القطاعات: {profile.get('industries')}")
    print()
    for name, title, company, desc, skills in CASES_BY_USER[uid]:
        result = web_app.evaluate_job_match(title, company, desc, skills, profile, "Riyadh, Saudi Arabia")
        flag = []
        if result.get("matched_employer"):
            flag.append("🏢 جهة سابقة")
        if result.get("matched_sector"):
            flag.append("🎯 قطاع معروف")
        reason = next((s for s in result["strengths"] if "عملت سابقاً" in s or "قطاع تعرفه" in s), "")
        print(f"    {name:<32} الدرجة {str(result['score']):>4}  {' '.join(flag)}")
        if reason:
            print(f"        ← السبب: {reason[:76]}")
    print()
