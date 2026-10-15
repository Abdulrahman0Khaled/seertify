#!/usr/bin/env python3
"""يُضيف حقول الاستخراج الموسّع (المسمّيات · الجهات · القطاعات) إلى ملفات المستخدمين.

لماذا: هذه الحقول تُغذّي الترتيب المحلي (توافق القطاع والجهة السابقة)، لكنها كانت
محفوظة في مكتبة السير فقط ولا تصل إلى `profile.json` الذي يقرأه محرّك المطابقة.
المنصة تحفظها عند رفع سيرة جديدة — والسير المرفوعة قبل التحديث تحتاج ترحيلاً.

مبدأ الأمان: **لا نستبدل** ما هو موجود. المسمّى الأساسي والمهارات ربما أثریها
الموديل فصارت أدق من التحليل الحتمي. لذا نضمّ (union) الحقول الجديدة فقط.

    /usr/bin/python3 ops/merge_profile_extended_fields.py            # معاينة
    /usr/bin/python3 ops/merge_profile_extended_fields.py --apply    # تنفيذ
"""
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

import web_app  # noqa: E402

APPLY = "--apply" in sys.argv
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
BACKUPS = ROOT / "runtime" / f"profile-fields-backup-{STAMP}"
NEW_FIELDS = ("titles", "companies", "industries")

for profile_path in sorted((ROOT / "user_spaces").glob("*/profile.json")):
    uid = profile_path.parent.name
    library_path = profile_path.parent / "cv" / "library.json"
    if not library_path.is_file():
        continue
    library = json.loads(library_path.read_text(encoding="utf-8"))
    active_id = library.get("active_cv_id")
    cvs = library.get("cvs") or []
    parsed = next((cv.get("parsed") or {} for cv in cvs if cv.get("id") == active_id),
                  (cvs[0].get("parsed") or {}) if cvs else {})
    if not parsed:
        print(f"— {uid[:12]}: لا سيرة محلَّلة")
        continue

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    before = {field: len(profile.get(field) or []) for field in NEW_FIELDS}
    for field in NEW_FIELDS:
        merged = list(dict.fromkeys(
            [str(x) for x in (profile.get(field) or [])] + [str(x) for x in (parsed.get(field) or [])]
        ))
        if merged:
            profile[field] = merged[:40]
    after = {field: len(profile.get(field) or []) for field in NEW_FIELDS}
    changed = before != after

    print(f"\n═══ {profile.get('name') or uid[:12]} ═══")
    for field in NEW_FIELDS:
        print(f"  {field:<11}: {before[field]} → {after[field]}")
    print(f"  المسمّى الأساسي (لم يُمسّ): {profile.get('title')!r}")
    print(f"  الجهات: {profile.get('companies')}")
    print(f"  القطاعات: {profile.get('industries')}")

    if changed and APPLY:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(profile_path, BACKUPS / f"{uid}__profile.json")
        user = {"id": uid, "email": profile.get("email") or "", "name": profile.get("name") or ""}
        web_app.save_profile(user, profile)
        print("  ✅ كُتب (مع نسخة احتياطية)")
    elif not changed:
        print("  لا تغيير")

if not APPLY:
    print("\n(معاينة فقط — أعد التنفيذ مع --apply للتطبيق)")
else:
    print(f"\nالنسخ الاحتياطية: {BACKUPS}")
