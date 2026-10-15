#!/usr/bin/env python3
"""ترحيل: يعيد تحليل السير المخزّنة بالسدّاس المحسّن لكل المستخدمين.

السبب: إصلاحات المحلّل (دعم عربي، قاموس موسّع، تصحيح النص) تُطبَّق على الرفعات
الجديدة فقط. من رفع سيرته قبل الإصلاح تبقى مهاراته ناقصة في ملفه، فتُبنى
استعلامات بحثه على بيانات خاطئة. هذا السكربت يعيد التحليل من النص المخزّن.

آمن: يعمل من النص الأصلي المحفوظ، ويأخذ نسخة احتياطية قبل أي كتابة.
أي مستخدم لم تتغيّر مهاراته لا يُكتب له شيء.

الاستخدام:
    /usr/bin/python3 ops/migrate_reparse_cvs.py            # معاينة فقط
    /usr/bin/python3 ops/migrate_reparse_cvs.py --apply    # تنفيذ
"""
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

import cv_parser  # noqa: E402

APPLY = "--apply" in sys.argv
USE_AI = "--no-ai" not in sys.argv   # الإثراء الذكي مُفعّل افتراضياً
FORCE = "--force" in sys.argv        # إعادة الكتابة حتى لو بدا لا تغيير
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
BACKUPS = ROOT / "runtime" / f"reparse-backup-{STAMP}"

USERS = {
    "98a59730-5afd-4ae6-821d-f63a3dcf7fd2": "abdulrahman4khaled@gmail.com",
    "c64cd764-ff3d-4dde-a9f7-870bd917fb10": "deemasalehalghamdi@gmail.com",
    "f967ad9e-9348-4fcf-ad51-4607ad71c8e0": "almaram_des@outlook.com",
}

changed_any = False
for uid, email in USERS.items():
    space = ROOT / "user_spaces" / uid
    lib_path = space / "cv" / "library.json"
    if not lib_path.is_file():
        print(f"— {email}: لا مكتبة سير")
        continue
    library = json.loads(lib_path.read_text(encoding="utf-8"))
    print(f"\n═══ {email} ═══")

    for cv in library.get("cvs", []):
        cid = cv.get("id")
        text_path = space / "cv" / "originals" / cid / "text.txt"
        if not text_path.is_file():
            print(f"  • {cv.get('name')}: لا نص مخزَّن — تُخطّى")
            continue
        old = cv.get("parsed") or {}
        old_skills = old.get("skills") or []
        new = cv_parser.parse_cv(text_path.read_text(encoding="utf-8"))
        new_skills = new.get("skills") or []

        gained = [s for s in new_skills if s not in old_skills]
        print(f"  • {cv.get('name')}")
        print(f"      المهارات: {len(old_skills)} → {len(new_skills)}  (+{len(gained)})")
        print(f"      المسمّى : {old.get('title')!r} → {new.get('title')!r}")

        # إثراء بالذكاء الاصطناعي (فهم السياق: المجال، الأدوات، القطاعات، مواضع البحث)
        if USE_AI:
            try:
                import web_app  # noqa: PLC0415

                user = {"id": uid, "email": email, "name": (old.get("name") or email)}
                new = web_app._ai_enrich_cv(user, new, text_path.read_text(encoding="utf-8"))
                ai = new.get("ai") or {}
                if ai:
                    print(f"      🤖 المسمّى الذكي: {new.get('title')!r}")
                    print(f"      🤖 المجال: {ai.get('field')!r} | القطاعات: {ai.get('industries')}")
                    print(f"      🤖 الأدوات: {', '.join((ai.get('tools') or [])[:6])}")
                    print(f"      🤖 مواضع البحث: {ai.get('positions')}")
                else:
                    print(f"      ⚠️ لم يُثرَ (تحذيرات: {new.get('warnings')})")
            except Exception as exc:  # noqa: BLE001
                print(f"      ⚠️ تعذّر الإثراء: {type(exc).__name__}: {exc}")

        if not FORCE and not gained and old.get("title") == new.get("title") and not (new.get("ai") and not old.get("ai")):
            print("      لا تغيير — لن يُكتب")
            continue

        changed_any = True
        if APPLY:
            BACKUPS.mkdir(parents=True, exist_ok=True)
            shutil.copy2(lib_path, BACKUPS / f"{uid}__library.json")
            if (space / "profile.json").is_file():
                shutil.copy2(space / "profile.json", BACKUPS / f"{uid}__profile.json")
            cv["parsed"] = new
            lib_path.write_text(json.dumps(library, ensure_ascii=False, indent=2), encoding="utf-8")
            # تحديث الملف الشخصي من السيرة الفعّالة بنفس دوال التطبيق
            try:
                import web_app  # noqa: PLC0415

                user = {"id": uid, "email": email, "name": (old.get("name") or email)}
                profile = web_app.save_profile(user, web_app._candidate_context(user, cid))
                print(f"      ✅ حُدّث الملف الشخصي — المهارات الآن: {len(profile.get('skills') or [])}")
            except Exception as exc:  # noqa: BLE001
                print(f"      ⚠️ تعذّر تحديث الملف الشخصي: {exc}")

if not changed_any:
    print("\nلا يوجد ما يُرحَّل.")
elif APPLY:
    print(f"\n✅ تم الترحيل. النسخ الاحتياطية: {BACKUPS}")
else:
    print("\n(معاينة فقط — أعد التنفيذ مع --apply للتطبيق)")
