#!/usr/bin/env python3
"""اختبار حيّ لاستخراج السيرة بالذكاء الاصطناعي (extract_cv).

    /usr/bin/python3 ops/test_ai_extract.py "<path to CV text>"

يقارن مخرجات الموديل بمخرجات المحلّل الحتمي، ويطبع مقاييس الاستخدام.
"""
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

# تحميل مفاتيح التطبيق كما تفعل الخدمة (بلا اعتماديات خارجية)
for _line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    _line = _line.strip()
    if not _line or _line.startswith("#") or "=" not in _line:
        continue
    _key, _value = _line.split("=", 1)
    os.environ.setdefault(_key.strip(), _value.strip().strip("'\""))

import cv_parser  # noqa: E402
from ai_service import AIService  # noqa: E402

TEXT_PATH = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else (
    ROOT / "user_spaces/f967ad9e-9348-4fcf-ad51-4607ad71c8e0"
    "/cv/originals/93f8d25c568a428c858da33dfc4135a7/text.txt")
text = TEXT_PATH.read_text(encoding="utf-8")

print("═══ المحلّل الحتمي (regex) ═══")
det = cv_parser.parse_cv(text)
print(f"  المسمّى   : {det.get('title')!r}")
print(f"  المهارات  : {len(det.get('skills') or [])}")
print(f"  الاستعلامات: {det.get('suggested_queries')}")

print("\n═══ استدعاء الموديل (extract_cv) ═══")
svc = AIService(db_path=pathlib.Path(tempfile.mkdtemp()) / "ai.sqlite3", spec_root=ROOT)
res = svc.extract_cv("ops-ai-extract-probe", text, language="ar")

print(f"  ok={res.get('ok')}  code={res.get('code')}")
if not res.get("ok"):
    print(f"  error: {res.get('error')}")
    sys.exit(1)

d = res["data"]
print(f"\n  العنوان المهني : {d.get('title')!r}")
print(f"  المجال         : {d.get('field')!r}")
print(f"  الدرجة         : {d.get('seniority')!r}  |  سنوات: {d.get('years_experience')}")
print(f"  المهارات ({len(d.get('skills') or [])}):")
print("     " + " | ".join(d.get("skills") or []))
print(f"  الأدوات ({len(d.get('tools') or [])}):")
print("     " + " | ".join(d.get("tools") or []))
print(f"  القطاعات: {d.get('industries')}")
print(f"  مواضع البحث: {d.get('search_positions')}")
print(f"  نقاط قوة: {d.get('strengths')}")
print(f"  تحذيرات : {d.get('cautions')}")
print(f"\n  الاستخدام: {res.get('usage')}")
