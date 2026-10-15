#!/usr/bin/env python3
"""يدمج حقول الاستخراج الموسّع في مكتبات السير المخزّنة **بلا** لمس إثراء الذكاء.

السبب: الإصلاحات الجديدة (كل المسمّيات، الجهات، الشهادات، المشاريع، القطاعات)
لا تُطبَّق إلا على الرفعات الجديدة. هذا السكربت يعيد بناء الحقول الحتمية من
النص المخزَّن ويحفظ `parsed.ai` كما هو (لا يستهلك أي توكن).

الاستخدام:
    /usr/bin/python3 ops/merge_extended_cv_fields.py            # معاينة
    /usr/bin/python3 ops/merge_extended_cv_fields.py --apply     # تنفيذ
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
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
BACKUPS = ROOT / "runtime" / f"extended-fields-backup-{STAMP}"

# الحقول الحتمية الجديدة التي ندمجها (ونحفظ ai كما هو)
EXTENDED_KEYS = ("titles", "companies", "experience_entries", "certifications",
                 "projects", "industries", "suggested_queries", "skill_counts",
                 "sections_found", "text_chars", "experience_source")

for space in sorted((ROOT / "user_spaces").glob("*/cv/library.json")):
    library = json.loads(space.read_text(encoding="utf-8"))
    uid = space.parent.parent.name
    print(f"\n═══ {uid[:12]} ═══")
    touched = False
    for cv in library.get("cvs", []):
        text_path = space.parent / "originals" / str(cv.get("id")) / "text.txt"
        if not text_path.is_file():
            print(f"  • {cv.get('name')}: لا نص مخزَّن — تُخطّى")
            continue
        parsed = cv.get("parsed") or {}
        fresh = cv_parser.parse_cv(text_path.read_text(encoding="utf-8", errors="replace"))
        before = {key: len(parsed.get(key) or []) for key in ("titles", "companies", "certifications",
                                                              "projects", "industries", "suggested_queries")}
        for key in EXTENDED_KEYS:
            if key in fresh:
                parsed[key] = fresh[key]
        # لا نلمس المستخرجات الذكية القديمة، وننقل الجديدة لو وُجدت
        if fresh.get("ai") and not parsed.get("ai"):
            parsed["ai"] = fresh["ai"]
        # المهارات: نأخذ الأوسع فقط (لا نُفقد شيئاً)
        if len(fresh.get("skills") or []) > len(parsed.get("skills") or []):
            parsed["skills"] = fresh["skills"]
        cv["parsed"] = parsed
        touched = True
        after = {key: len(parsed.get(key) or []) for key in before}
        print(f"  • {str(cv.get('name'))[:34]:<34}")
        print(f"      المسمّى : {fresh.get('title')!r}")
        print(f"      المسمّيات {before['titles']}→{after['titles']} · الجهات {before['companies']}→{after['companies']}"
              f" · الشهادات {before['certifications']}→{after['certifications']}"
              f" · المشاريع {before['projects']}→{after['projects']}")
        print(f"      القطاعات: {parsed.get('industries')}")
        print(f"      استعلامات {before['suggested_queries']}→{after['suggested_queries']}: {parsed.get('suggested_queries')}")

    if touched and APPLY:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(space, BACKUPS / f"{uid}__library.json")
        space.write_text(json.dumps(library, ensure_ascii=False, indent=1), encoding="utf-8")
        print("  ✅ كُتب (مع نسخة احتياطية)")

if not APPLY:
    print("\n(معاينة فقط — أعد التنفيذ مع --apply للتطبيق)")
else:
    print(f"\nالنسخ الاحتياطية: {BACKUPS}")
