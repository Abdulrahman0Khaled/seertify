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
import re
import sys
import time
import uuid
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
from market_insights import MarketCorpus  # noqa: E402
from web_app import ISO_TO_COUNTRY_NAME, parse_search_location  # noqa: E402
from observability import get_monitor, request_id_context  # noqa: E402
from operational_events import source_warning  # noqa: E402
from source_worker import search_source  # noqa: E402
from market_status import last_success_timestamp  # noqa: E402




# بوابات تُجلب مباشرة من صفحاتها وواجهاتها العامة، عبر البروكسي المحلي عند تفعيله.
DIRECT_PORTALS = {"tanqeeb", "bayt", "jadarat"}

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
    # مجالات كانت غائبة عن الجولة، وهي الأضعف في تقييم البحث
    "devops": ["devops engineer", "cloud engineer", "site reliability engineer",
               "مهندس ديفوبس", "مهندس سحابة", "مهندس عمليات"],
    "security": ["security analyst", "cybersecurity specialist", "soc analyst",
                 "أخصائي أمن معلومات", "أمن سيبراني", "محلل أمن"],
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


def dynamic_queries(limit: int = 120) -> list[str]:
    """استعلامات مستخرجة من سير المستخدمين وبحثهم الفعلي — تنمو مع الاستخدام.

    الترتيب بالأهمية لأن بعض المصطلحات أفضل للبحث من غيرها:
      1. المسمّى المهني (أصدق وصف للمجال)
      2. الأدوار الهدف التي كتبها المستخدم
      3. مواضع البحث التي استخرجها الذكاء من السيرة
      4. كلمات البحث الفعلية
      5. المهارات — وتُرجَّح المتعدّدة الكلمات والمشتركة بين أكثر من مستخدم
    """
    import sqlite3

    titles: list[str] = []
    roles: list[str] = []
    positions: list[str] = []
    certificate_terms: list[str] = []
    searched: list[str] = []
    skill_counts: dict[str, int] = {}

    def _add(target: list[str], value) -> None:
        text = " ".join(str(value or "").split())[:80]
        if text and text.lower() not in {item.lower() for item in target}:
            target.append(text)

    for profile_path in sorted((ROOT / "user_spaces").glob("*/profile.json")):
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(profile, dict):
            continue
        _add(titles, profile.get("title"))
        for role in (profile.get("target_roles") or []):
            _add(roles, role)
        # كل المهارات (لا حدّ مصطنع)، مع عدّ التكرار بين المستخدمين
        for skill in (profile.get("skills") or []):
            value = " ".join(str(skill or "").split())[:60].lower()
            if len(value) >= 4 and not value.isdigit():
                skill_counts[value] = skill_counts.get(value, 0) + 1

    for library_path in sorted((ROOT / "user_spaces").glob("*/cv/library.json")):
        try:
            library = json.loads(library_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for cv in (library.get("cvs") or []):
            parsed = cv.get("parsed") or {}
            ai = parsed.get("ai") or {}
            for position in (ai.get("positions") or []):
                _add(positions, position)
            for industry in (ai.get("industries") or []):
                _add(positions, industry)
            # ── الحقول الموسّعة: كل مسمّيات الخبرة والقطاعات والشهادات ──
            for title in (parsed.get("titles") or []):
                _add(roles, title)
            for entry in (parsed.get("experience_entries") or []):
                _add(roles, (entry or {}).get("title"))
            for industry in (parsed.get("industries") or []):
                _add(positions, industry)
            for cert in (parsed.get("certifications") or []):
                name = str((cert or {}).get("name") or "")
                # اسم الشهادة دلالة تخصص (PMP · SOCPA · DevOps · Azure…)
                if not re.search(r"(?i)introduction|bootcamp|virtual work|coursera", name):
                    _add(certificate_terms, re.sub(r"(?i)\b(foundation|certificate|certification|course)\b", "", name))

    for prefs_path in sorted((ROOT / "user_spaces").glob("*/preferences.sqlite3")):
        try:
            con = sqlite3.connect(f"file:{prefs_path}?mode=ro", uri=True, timeout=10)
            for (payload,) in con.execute("SELECT payload FROM events WHERE type = 'search'"):
                try:
                    for query in (json.loads(payload).get("queries") or []):
                        _add(searched, query)
                except (ValueError, TypeError):
                    continue
            con.close()
        except sqlite3.Error:
            continue

    # المهارات: مرتّبة بالمشترك بين المستخدمين، ثم المتعدّدة الكلمات (أدقّ)، ثم الطول
    skills = sorted(
        skill_counts.items(),
        key=lambda item: (-item[1], -len(item[0].split()), -len(item[0])),
    )

    ordered: list[str] = []
    for bucket in (titles, roles, positions, certificate_terms, searched):
        ordered.extend(bucket)
    ordered.extend(skill for skill, _ in skills)

    # إزالة التكرار مع الحفاظ على الترتيب
    unique: list[str] = []
    seen: set[str] = set()
    for query in ordered:
        key = query.lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(query)
    return unique[:limit]


def dynamic_report(limit: int = 120) -> dict[str, list[str]]:
    """تفصيل ما استُخرج من الاستخدام (للتشخيص والعرض)."""
    return {"all": dynamic_queries(limit)}


def _run() -> int:
    parser = argparse.ArgumentParser(description="جولة سوقية شاملة للأرشيف")
    parser.add_argument("--fields", default="", help="مجالات مفصولة بفواصل (افتراضي: الكل)")
    parser.add_argument("--portals", default="freehire", help="بوابات مفصولة بفواصل")
    parser.add_argument("--country", default="Saudi Arabia", help="بلد التركيز (--global لتعطيله)")
    parser.add_argument("--global", dest="worldwide", action="store_true", help="بلا فلتر بلد")
    parser.add_argument("--limit", type=int, default=20, help="نتائج لكل استعلام")
    parser.add_argument("--sleep", type=float, default=1.5, help="ثوانٍ بين الاستعلامات (رفقاً بالمصادر)")
    parser.add_argument("--dynamic-limit", type=int, default=40, dest="dynamic_limit",
                        help="أقصى عدد مصطلحات مستخرجة من السير/البحث لكل جولة (حصص محرك البحث)")
    args = parser.parse_args()

    selected = [name.strip() for name in args.fields.split(",") if name.strip()] or list(FIELDS)
    unknown = [name for name in selected if name not in FIELDS]
    if unknown:
        sys.exit(f"مجالات غير معروفة: {', '.join(unknown)}")

    # ── الجولة تتعلّم من الاستخدام: مصطلح من كل سيرة/مهارة/بحث فعلي ──
    field_queries = {name: list(FIELDS[name]) for name in selected}
    dynamic = dynamic_queries(limit=max(1, args.dynamic_limit))
    if dynamic:
        field_queries["الاستخدام الفعلي (سير وبحوث المستخدمين)"] = dynamic
    portals = [name.strip() for name in args.portals.split(",") if name.strip()] or ["freehire"]
    locations = [] if args.worldwide else [args.country]

    archive = JobArchive(ROOT / "job_archive.sqlite3")
    corpus = MarketCorpus(ROOT / ".runtime" / "market_corpus.sqlite3")
    started = datetime.now(timezone.utc)
    monitor = get_monitor()
    with monitor.connection() as connection:
        previous = connection.execute("SELECT data FROM heartbeats WHERE component='market_sweep'").fetchone()
    try:
        last_success = last_success_timestamp(json.loads(previous[0])) if previous else 0
    except (ValueError, TypeError):
        last_success = 0
    report = ROOT / "runtime" / "market_sweep_last.json"
    try:
        last_success = max(last_success, last_success_timestamp(json.loads(report.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        pass
    attempted = successful = found_count = storage_failures = skipped = 0
    blocked_providers = {}
    sources = {portal: {"attempted": 0, "successful": 0, "found": 0, "failures": 0, "skipped": 0, "state": "ok", "reason": ""}
               for portal in portals}

    def heartbeat(state="running"):
        for source in sources.values():
            source["state"] = ("failed" if source["failures"] and not source["successful"]
                               else "degraded" if source["failures"] or source["skipped"] else "ok")
        monitor.heartbeat("market_sweep", {"state": state, "started": started.timestamp(),
            "attempted": attempted, "successful": successful, "found": found_count,
            "failures": failures, "storage_failures": storage_failures, "last_success": last_success,
            "skipped": skipped, "sources": sources, "blocked_providers": blocked_providers})
    print(f"═══ جولة سوقية · {started:%Y-%m-%d %H:%M UTC} ═══")
    print(f"  المجالات: {len(selected)} · البوابات: {', '.join(portals)} · "
          f"الموقع: {'عالمي' if args.worldwide else args.country}")

    total_written = total_queries = failures = 0
    heartbeat()
    per_field: dict[str, int] = {}

    for field, queries_list in field_queries.items():
        written_for_field = 0
        for query in queries_list:
            for portal in portals:
                provider = portal
                if provider in blocked_providers:
                    skipped += 1
                    sources[portal]["skipped"] += 1
                    continue
                attempted += 1
                sources[portal]["attempted"] += 1
                heartbeat()
                try:
                    if portal == "bayt":
                        raw, _warnings, _cache = bayt_search.search_index([query], limit=args.limit, country_filter=not args.worldwide)
                    elif portal in DIRECT_PORTALS:
                        raw, _warnings, _cache = search_source(portal, [query], limit=args.limit)
                    else:
                        commands = ss.build_commands(ROOT, portal, [query], locations, "", "",
                                                     args.limit, 1, parse_search_location, ISO_TO_COUNTRY_NAME)
                        raw, _warnings, _cache = ss.run_searches(ROOT, commands)
                except Exception as exc:  # noqa: BLE001 - مصدر واحد لا يُسقط الجولة
                    failures += 1
                    sources[portal]["failures"] += 1
                    sources[portal]["reason"] = type(exc).__name__
                    monitor.event("sweep.source_failure", source=portal, code="SWEEP_SOURCE_FAILED", problem=True,
                        impact="مصدر واحد في الجولة اليومية", action="راجع المصدر والاتصال؛ تستمر الجولة مع البوابات الأخرى.",
                        data={"operation": "market_sweep", "exception_type": type(exc).__name__})
                    if portal != "bayt":
                        print(f"  ⚠️ {field}/{query}/{portal}: {type(exc).__name__}")
                    heartbeat()
                    continue
                if _warnings:
                    failures += 1
                    sources[portal]["failures"] += 1
                    for warning in _warnings:
                        diagnostic = source_warning(warning, portal)
                        sources[portal]["reason"] = diagnostic["code"]
                        if diagnostic.get("status") in (401, 402, 403) or diagnostic["code"] in (
                                "SOURCE_CONFIGURATION", "SOURCE_PROXY_UNAVAILABLE", "SOURCE_ROBOTS_UNCONFIRMED"):
                            blocked_providers[provider] = {"code": diagnostic["code"], "status": diagnostic.get("status")}
                        monitor.event("sweep.source_warning", source=diagnostic.get("provider", portal), code=diagnostic["code"],
                            status=diagnostic.get("status", 502), problem=True,
                            impact="مصدر " + portal + " في الجولة اليومية",
                            action=diagnostic.get("action", ""),
                            data={"operation": "market_sweep", "diagnostic": diagnostic})
                if raw or not _warnings:
                    successful += 1
                    sources[portal]["successful"] += 1
                jobs = [_to_job(item, portal, query) for item in (raw or []) if isinstance(item, dict)]
                found_count += len(jobs)
                sources[portal]["found"] += len(jobs)
                try:
                    written_for_field += archive.record(jobs, query_text=f"{field}:{query}")
                except Exception as error:
                    storage_failures += 1
                    monitor.event("sweep.storage_failure", source="archive", code="ARCHIVE_WRITE_FAILED", problem=True,
                        level="critical", impact="حفظ الفرص الجديدة في الأرشيف", action="افحص قاعدة الأرشيف والمساحة والأقفال؛ لا تمسح الأرشيف.",
                        data={"operation": "market_sweep", "exception_type": type(error).__name__})
                try:
                    corpus.record_jobs(jobs, source=portal, fetched_at=datetime.now(timezone.utc).isoformat())
                except Exception as c_exc:  # noqa: BLE001
                    storage_failures += 1
                    monitor.event("sweep.storage_failure", source="market", code="MARKET_WRITE_FAILED", problem=True,
                        impact="تحديث تحليل السوق", action="افحص قاعدة السوق وصلاحياتها ومساحة القرص.",
                        data={"operation": "market_sweep", "exception_type": type(c_exc).__name__})
                    print(f"  ⚠️ corpus record failed: {type(c_exc).__name__}")
                total_queries += 1
                heartbeat()
                time.sleep(args.sleep)

        per_field[field] = written_for_field
        total_written += written_for_field
        print(f"  • {field:<18} {written_for_field} وظيفة")

    stats = archive.stats()
    print("\n  ── الملخص ──")
    print(f"  استعلامات نُفّذت : {total_queries}  (فشل: {failures})")
    print(f"  استعلامات عُلّقت : {skipped}  (مزود مرفوض طوال الجولة)")
    print(f"  وظائف كُتبت      : {total_written}")
    print(f"  الأرشيف الآن     : {stats['total_jobs']} وظيفة · {stats['requirements']} متطلباً")
    print(f"  المدة            : {(datetime.now(timezone.utc) - started).total_seconds():.0f} ثانية")

    state = "failed" if not successful or storage_failures else ("degraded" if failures or skipped else "ok")
    completed = datetime.now(timezone.utc)
    if successful and not storage_failures:
        last_success = completed.timestamp()
    heartbeat(state)
    if state != "ok":
        monitor.event("sweep.completed_with_issues", source="market_sweep", code="SWEEP_" + state.upper(),
            problem=True, level="error" if state == "failed" else "warning",
            impact="حداثة الفرص وتوصيات السوق", action="راجع نتائج الجولة وأخطاء المصادر؛ عدم وجود نتائج وحده لا يثبت تعطل المصدر.",
            data={"operation": "market_sweep", "attempted": attempted, "successful": successful,
                  "source_failures": failures, "storage_failures": storage_failures, "found": found_count,
                  "skipped": skipped, "sources": sources, "blocked_providers": blocked_providers})
    report.parent.mkdir(parents=True, exist_ok=True)
    temporary_report = report.with_suffix(".json.tmp")
    temporary_report.write_text(json.dumps({
        "ran_at": started.isoformat(timespec="seconds"), "fields": per_field,
        "queries": total_queries, "written": total_written, "failures": failures,
        "archive_total": stats["total_jobs"],
        "state": state, "found": found_count, "successful": successful, "storage_failures": storage_failures,
        "attempted": attempted, "skipped": skipped, "sources": sources, "blocked_providers": blocked_providers,
        "completed_at": completed.isoformat(timespec="seconds"), "last_success": last_success,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_report.replace(report)
    return 1 if state == "failed" else 0


def main() -> int:
    token = request_id_context.set(uuid.uuid4().hex)
    try:
        return _run()
    finally:
        request_id_context.reset(token)


if __name__ == "__main__":
    raise SystemExit(main())
