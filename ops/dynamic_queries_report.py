#!/usr/bin/env python3
"""يعرض بالتفصيل ما تستخرجه الجولة من كل مستخدم — للتحقق من التغطية."""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT / "ops"))
sys.argv = ["x"]

namespace: dict = {}
source = (ROOT / "ops" / "market_sweep.py").read_text(encoding="utf-8")
exec(source.split("def main()")[0], namespace)
dynamic_queries = namespace["dynamic_queries"]

print("═══ ما تستخرجه الجولة من كل مستخدم ═══")
for profile_path in sorted((ROOT / "user_spaces").glob("*/profile.json")):
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    user_dir = profile_path.parent
    email = ""
    for lib in (user_dir / "cv" / "library.json",):
        try:
            data = json.loads(lib.read_text(encoding="utf-8"))
            email = (data.get("cvs") or [{}])[0].get("parsed", {}).get("email", "") or ""
        except (OSError, ValueError):
            pass
    skills = profile.get("skills") or []
    print(f"\n  ● {email or user_dir.name[:12]}")
    print(f"      المسمّى      : {profile.get('title')!r}")
    print(f"      الأدوار الهدف : {profile.get('target_roles') or []}")
    print(f"      المهارات      : {len(skills)}")
    if skills:
        print(f"        {', '.join(str(s) for s in skills[:12])}")

queries = dynamic_queries()
print(f"\n═══ النتيجة النهائية: {len(queries)} استعلاماً ═══")
for index, query in enumerate(queries):
    print(f"  {index + 1:>3}. {query}")
