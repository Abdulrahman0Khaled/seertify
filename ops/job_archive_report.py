#!/usr/bin/env python3
"""تقرير أرشيف الوظائف — «ماذا يطلب السوق فعلاً؟»

    /usr/bin/python3 ops/job_archive_report.py            # التقرير الكامل
    /usr/bin/python3 ops/job_archive_report.py --json     # للتحليل الآلي

يقرأ الأرشيف الدائم (job_archive.sqlite3) الذي يُكتب تلقائياً من كل بحث في المنصة.
"""

import json
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

from job_archive import JobArchive  # noqa: E402

ARCHIVE = ROOT / "job_archive.sqlite3"
AS_JSON = "--json" in sys.argv

if not ARCHIVE.is_file():
    sys.exit("لا يوجد أرشيف بعد — نفّذ بحثاً واحداً في المنصة ثم أعد المحاولة.")

archive = JobArchive(ARCHIVE)
stats = archive.stats()

if AS_JSON:
    print(json.dumps({**stats, "skills": archive.top("skill", 50),
                      "certificates": archive.top("certificate", 30),
                      "degrees": archive.top("degree", 10),
                      "experience": archive.top("experience", 10),
                      "languages": archive.top("language", 10)}, ensure_ascii=False, indent=2))
    sys.exit(0)

print("═" * 62)
print("  أرشيف الوظائف — ما يطلبه السوق")
print("═" * 62)
print(f"  إجمالي الوظائف المحفوظة : {stats['total_jobs']}")
print(f"  متطلبات مستخرجة        : {stats['requirements']}")
print(f"  أول رصد / آخر رصد      : {stats['first_seen']} → {stats['last_seen']}")
print("\n  حسب المصدر:")
for row in stats["by_portal"]:
    print(f"     {row['portal'] or '—':<12} {row['n']}")
if stats["top_countries"]:
    print("\n  حسب البلد:")
    for row in stats["top_countries"]:
        print(f"     {row['country'] or '—':<6} {row['n']}")


def block(title: str, kind: str, limit: int = 25) -> None:
    rows = archive.top(kind, limit)
    if not rows:
        return
    print(f"\n  {title}")
    for row in rows:
        bar = "█" * min(30, max(1, round(row["n"] / max(1, rows[0]["n"]) * 30)))
        print(f"     {row['value'][:34]:<34} {row['n']:>4}  {bar}")


block("أكثر المهارات المطلوبة", "skill", 30)
block("أكثر الشهادات المطلوبة", "certificate", 20)
block("الدرجات العلمية المطلوبة", "degree")
block("سنوات الخبرة المطلوبة", "experience")
block("اللغات المطلوبة", "language")

with_sql = archive._connect() if hasattr(archive, "_connect") else None
if with_sql is not None:
    rows = with_sql.execute(
        """SELECT city, COUNT(*) n FROM jobs WHERE city <> '' AND COALESCE(is_duplicate,0)=0 GROUP BY city ORDER BY n DESC LIMIT 10"""
    ).fetchall()
    if rows:
        print("\n  أكثر المدن في الإعلانات (السعودية)")
        for row in rows:
            print(f"     {row['city']:<12} {row['n']}")
print()
