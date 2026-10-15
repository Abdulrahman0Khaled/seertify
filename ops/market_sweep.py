#!/usr/bin/env python3
"""جولة سوقية شاملة — تجلب وظائف من مجالات متعددة وتُغذّي الأرشيف الدائم.

لماذا: المنصة كانت تجلب الوظائف فقط عندما يبحث مستخدم، أي أن معرفتها بالسوق
محدودة بما بحث عنه ذلك المستخدم. هذا السكربت يجول السوق **عبر كل المجالات**
(ذكاء اصطناعي، هندسة، تصميم، محاسبة، تمريض، تعليم…) فيبني قاعدة معرفة حقيقية
عن المهارات والشهادات المطلوبة عالمياً ومحلياً — وهي ما تُبنى عليه التوصيات.

بلا أي استدعاء ذكاء اصطناعي (استخراج المتطلبات محلي) ⇒ بلا تكلفة.

الاستخدام:
    /usr/bin/python3 ops/market_sweep.py                      # الجولة الكاملة
    /usr/bin/python3 ops/market_sweep.py --fields ai,design   # مجالات محددة
    /usr/bin/python3 ops/market_sweep.py --portals freehire --limit 15 --pages 1
    /usr/bin/python3 ops/market_sweep.py --global             # بدون فلتر بلد
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

from app_config import load_environment  # noqa: E402

load_environment(ROOT / ".env")

import search_sources as ss  # noqa: E402
import bayt_search  # noqa: E402
import jadarat_search  # noqa: E402
import tanqeeb_search  # noqa: E402
from job_archive import JobArchive  # noqa: E402
from web_app import ISO_TO_COUNTRY_NAME, parse_search_location  # noqa: E402

# بوابات تُجلب عبر فهرس Brave (خوادمها تحجب السيرفر أو تعتمد JavaScript)
BRAVE_PORTALS = {"tanqeeb": tanqeeb_search, "bayt": bayt_search, "jadarat": jadarat_search}

# ── مجالات واسعة: كل مجال بعدة صيغ (إنجليزي + عربي) لتفادي فوات الفرص ──
FIELDS: dict[str, list[str]] = {
    "ai": ["artificial intelligence", "machine learning engineer", "data scientist", "AI engineer", "ذكاء اصطناعي"],
    "software": ["software engineer", "backend developer", "frontend developer", "full stack developer", "مطور برمجيات"],
    "data": ["data analyst", "business intelligence analyst", "data engineer", "محلل بيانات"],
    "design": ["graphic designer", "ui ux designer", "brand identity designer", "مصمم جرافيك"],
    "marketing": ["digital marketing specialist", "social media manager", "content creator", "مسوق رقمي"],
    "accounting": ["accountant", "financial analyst", "auditor", "محاسب"],
    "hr": ["hr specialist", "recruitment specialist", "talent acquisition", "أخصائي موارد بشرية"],
    "sales": ["sales representative", "business development", "account manager", "مندوب مبيعات"],
    "admin": ["administrative assistant", "office manager", "executive secretary", "سكرتير تنفيذي"],
    "customer-service": ["customer service", "call center agent", "خدمة العملاء"],
    "health": ["nurse", "pharmacist", "medical laboratory technician", "ممرض"],
    "education": ["teacher", "instructor", "curriculum developer", "معلم"],
    "engineering": ["civil engineer", "mechanical engineer", "electrical engineer", "مهندس مدني"],
    "legal": ["legal counsel", "compliance officer", "paralegal", "مستشار قانوني"],
    "logistics": ["supply chain specialist", "logistics coordinator", "procurement officer", "مشتريات"],
    "project-management": ["project manager", "program manager", "مدير مشاريع"],
    "hospitality": ["hotel manager", "chef", "restaurant supervisor", "مدير فندق"],
    "retail": ["store manager", "merchandiser", "retail supervisor", "مشرف معارض"],
}


def _to_job(item: dict, portal: str, query: str) -> dict:
    """يحوّل نتيجة بوابة إلى سجل أرشيف موحّد."""
    identity = item.get("id") or item.get("jobAdId") or item.get("slug") or item.get("url") or ""
    return {
        "id": str(identity),
        "portal": portal,
        "title": item.get("title") or item.get("jobTitle") or "",
        "company": item.get("company") or item.get("companyName") or "",
        "location": item.get("location") or item.get("city") or "",
        "description": item.get("description") or item.get("desc") or "",
        "url": item.get("url") or item.get("link") or "",
        "date": str(item.get("date") or item.get("postedDate") or "")[:10],
        "deadline": item.get("deadline"),
        "work_mode": item.get("work_mode") or item.get("workMode"),
        "salary": item.get("salary"),
        "skills": item.get("skills") if isinstance(item.get("skills"), list) else [],
        "search_query": query,
    }


def dynamic_queries(limit: int = 40) -> list[str]:
    """استعلامات مستخرجة من سير المستخدمين وبحوثهم الفعلية — تنمو مع الاستخدام.

    كلما أضاف مستخدم سيرة أو مهارة أو كتب كلمة في البحث، تدخل تلقائياً في
    الجولة التالية، فيتوسّع ما تعرفه المنصة عن السوق بلا أي إعداد يدوي.
    """
    import sqlite3

    queries: list[str] = []

    # 1) من ملفات المستخدمين: المسمّى المهني، الأدوار الهدف، والمهارات
    for profile_path in sorted((ROOT / "user_spaces").glob("*/profile.json")):
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(profile, dict):
            continue
        if profile.get("title"):
            queries.append(str(profile["title"]))
        for role in (profile.get("target_roles") or [])[:4]:
            if str(role).strip():
                queries.append(str(role))
        for skill in (profile.get("skills") or [])[:8]:
            if str(skill).strip():
                queries.append(str(skill))

    # 2) من مواضع البحث التي استخرجها الذكاء لسير المستخدمين
    for library_path in sorted((ROOT / "user_spaces").glob("*/cv/library.json")):
        try:
            library = json.loads(library_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for cv in (library.get("cvs") or []):
            parsed = cv.get("parsed") or {}
            for position in ((parsed.get("ai") or {}).get("positions") or [])[:4]:
                if str(position).strip():
                    queries.append(str(position))

    # 3) من كلمات البحث التي كتبها المستخدمون فعلاً
    for prefs_path in sorted((ROOT / "user_spaces").glob("*/preferences.sqlite3")):
        try:
            con = sqlite3.connect(f"file:{prefs_path}?mode=ro", uri=True, timeout=10)
            for (payload,) in con.execute("SELECT payload FROM events WHERE type = 'search'"):
                try:
                    for query in (json.loads(payload).get("queries") or []):
                        if str(query).strip():
                            queries.append(str(query))
                except (ValueError, TypeError):
                    continue
            con.close()
        except sqlite3.Error:
            continue

    # تنظيف: بلا تكرار، بلا فراغ، وبحد أقصى
    cleaned: list[str] = []
    for query in queries:
        value = " ".join(str(query).split())[:80]
        if value and value.lower() not in {item.lower() for item in cleaned}:
            cleaned.append(value)
    return cleaned[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="جولة سوقية شاملة للأرشيف")
    parser.add_argument("--fields", default="", help="مجالات مفصولة بفواصل (افتراضي: الكل)")
    parser.add_argument("--portals", default="freehire", help="بوابات مفصولة بفواصل")
    parser.add_argument("--country", default="Saudi Arabia", help="بلد التركيز (--global لتعطيله)")
    parser.add_argument("--global", dest="worldwide", action="store_true", help="بلا فلتر بلد")
    parser.add_argument("--limit", type=int, default=20, help="نتائج لكل استعلام")
    parser.add_argument("--sleep", type=float, default=1.5, help="ثوانٍ بين الاستعلامات (رفقاً بالمصادر)")
    args = parser.parse_args()

    selected = [name.strip() for name in args.fields.split(",") if name.strip()] or list(FIELDS)
    unknown = [name for name in selected if name not in FIELDS]
    if unknown:
        sys.exit(f"مجالات غير معروفة: {', '.join(unknown)}")

    # ── الجولة تتعلّم من الاستخدام: مصطلح من كل سيرة/مهارة/بحث فعلي ──
    field_queries = {name: list(FIELDS[name]) for name in selected}
    dynamic = dynamic_queries()
    if dynamic:
        field_queries["الاستخدام الفعلي (سير وبحوث المستخدمين)"] = dynamic
    portals = [name.strip() for name in args.portals.split(",") if name.strip()] or ["freehire"]
    locations = [] if args.worldwide else [args.country]

    archive = JobArchive(ROOT / "job_archive.sqlite3")
    started = datetime.now(timezone.utc)
    print(f"═══ جولة سوقية · {started:%Y-%m-%d %H:%M UTC} ═══")
    print(f"  المجالات: {len(selected)} · البوابات: {', '.join(portals)} · "
          f"الموقع: {'عالمي' if args.worldwide else args.country}")

    total_written = total_queries = failures = 0
    per_field: dict[str, int] = {}

    for field, queries_list in field_queries.items():
        written_for_field = 0
        for query in queries_list:
            for portal in portals:
                try:
                    if portal in BRAVE_PORTALS:
                        raw, _warnings, _cache = BRAVE_PORTALS[portal].search([query], limit=args.limit)
                    else:
                        commands = ss.build_commands(ROOT, portal, [query], locations, "", "",
                                                     args.limit, 1, parse_search_location, ISO_TO_COUNTRY_NAME)
                        raw, _warnings, _cache = ss.run_searches(ROOT, commands)
                except Exception as exc:  # noqa: BLE001 - مصدر واحد لا يُسقط الجولة
                    failures += 1
                    print(f"  ⚠️ {field}/{query}/{portal}: {type(exc).__name__}")
                    continue
                jobs = [_to_job(item, portal, query) for item in (raw or []) if isinstance(item, dict)]
                written_for_field += archive.record(jobs, query_text=f"{field}:{query}")
                total_queries += 1
                time.sleep(args.sleep)
        per_field[field] = written_for_field
        total_written += written_for_field
        print(f"  • {field:<18} {written_for_field} وظيفة")

    stats = archive.stats()
    print("\n  ── الملخص ──")
    print(f"  استعلامات نُفّذت : {total_queries}  (فشل: {failures})")
    print(f"  وظائف كُتبت      : {total_written}")
    print(f"  الأرشيف الآن     : {stats['total_jobs']} وظيفة · {stats['requirements']} متطلباً")
    print(f"  المدة            : {(datetime.now(timezone.utc) - started).total_seconds():.0f} ثانية")

    report = ROOT / "runtime" / "market_sweep_last.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({
        "ran_at": started.isoformat(timespec="seconds"), "fields": per_field,
        "queries": total_queries, "written": total_written, "failures": failures,
        "archive_total": stats["total_jobs"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
