#!/usr/bin/env python3
"""تقرير سوقي بالجهات — من أرشيف المنصة نفسه، بـ SQL خالص (صفر توكن · صفر ذكاء).

لماذا هذا موثوق بطبيعته: كل رقم فيه يُعاد حسابه من صفوف محفوظة (وظيفة حقيقية
برابط حقيقي). لا نموذج، لا تخمين، لا أسماء جهات مُختلقة. وحيث لا تكفي البيانات
يقول التقرير ذلك صراحةً ولا يُخمّن.

الاستخدام:
    /usr/bin/python3 ops/company_market_report.py
    /usr/bin/python3 ops/company_market_report.py --sector retail --min 2
"""
import argparse
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
DB = ROOT / "job_archive.sqlite3"

# قطاعات يمكن نسبتها من نصّ الوظيفة (مسمّى + مهارات + وصف مصغّر)
SECTORS = {
    "retail": r"retail|e-?commerce|store|shop|merchandis|pos\b|تجزئة|بيع بالتجزئة",
    "technology": r"software|developer|engineer|data|cloud|devops|azure|aws|machine learning|ai\b|تقني|برمج",
    "aviation": r"aviation|airline|airport|ground service|flight|طيران|مطار",
    "healthcare": r"nurse|hospital|clinic|medical|pharma|patient|صحة|تمريض|مستشفى|صيدل",
    "education": r"teacher|instructor|academy|school|university|curriculum|تعليم|معلم|جامعة|تدريب",
    "finance": r"accountant|audit|financial|banking|treasury|محاسب|مالي|مصرف|بنك",
    "engineering": r"civil|mechanical|electrical|construction|site engineer|هندسة|مدني|ميكانيك",
    "logistics": r"logistic|supply chain|warehouse|freight|procurement|لوجست|مشتريات|مخازن",
    "marketing": r"marketing|brand|social media|content|advertis|تسويق|إعلام|علامة تجارية",
    "design": r"designer|graphic|ui/ux|visual identity|تصميم|مصمم",
    "hr": r"human resources|recruitment|talent|hr\b|موارد بشرية|توظيف",
    "sales": r"\bsales\b|business development|account manager|مبيعات|تطوير أعمال",
}

# لواحق قانونية تُزال من اسم الجهة لتوحيد العدّ
_LEGAL_SUFFIX = re.compile(
    r"\b(?:co\.?|company|corp(?:oration)?|inc\.?|llc|ltd\.?|limited|plc|group|holdings?|"
    r"establishment|enterprises?|trading|contracting|شركة|مؤسسة|مجموعة)\b\.?",
    re.IGNORECASE,
)


# أسماء ليست جهات عمل بل بوابات/مجمّعات/عناصر نائبة — تُستبعد من التقرير
_NOT_AN_EMPLOYER = re.compile(
    r"^(?:unknown|confidential|غير معروف|سري|n/?a|—|-|none)\b"
    r"|jobs for humanity|jobsforhumanity|المنصة الوطنية|جدارات|jadarat"
    r"|linkedin|indeed|glassdoor|bayt|tanqeeb|freehire|monster|ziprecruiter"
    r"|careers?$|jobsite|jobbank|jobindex|jobnet|jobdanmark"
    r"|talent pool|talentpool|^careers\b|^jobs\b|\bjobs\b$",
    re.IGNORECASE,
)


def is_real_employer(name: str) -> bool:
    """هل الاسم جهة عمل حقيقية؟ (لا بوابة ولا مجمّع ولا عنصر نائب)."""
    value = (name or "").strip()
    if len(value) < 3:
        return False
    return not _NOT_AN_EMPLOYER.search(value)


def normalize_company(name: str) -> str:
    """مفتاح موحّد للعدّ: بلا لواحق قانونية ولا علامات ترقيم ولا حالة أحرف."""
    value = (name or "").strip().lower()
    value = re.split(r"\s*[|/]\s*", value)[0]          # «Savola | Panda Retail Company» ⇒ savola
    value = re.sub(r"[\"'()\[\]]", " ", value)
    value = _LEGAL_SUFFIX.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip(" -–—,.")
    return value


def sector_of(title: str, skills: str) -> str:
    haystack = f"{title or ''} {skills or ''}".lower()
    best, best_hits = "", 0
    for sector, pattern in SECTORS.items():
        hits = len(re.findall(pattern, haystack))
        if hits > best_hits:
            best, best_hits = sector, hits
    return best or "unclassified"


def main() -> int:
    parser = argparse.ArgumentParser(description="تقرير سوقي بالجهات من أرشيف المنصة")
    parser.add_argument("--sector", default="", help="حصر التقرير على قطاع (retail, technology…)")
    parser.add_argument("--min", type=int, default=2, help="أقل عدد إعلانات لاعتبار الجهة (افتراضي 2)")
    parser.add_argument("--top", type=int, default=12, help="عدد الجهات المعروضة")
    parser.add_argument("--json", action="store_true", help="إخراج JSON")
    args = parser.parse_args()

    if not DB.is_file():
        print("لا أرشيف بعد — شغّل جولة أولاً", file=sys.stderr)
        return 1
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

    rows = con.execute(
        "SELECT company, title, skills, portal, country, first_seen_at, url FROM jobs WHERE COALESCE(is_duplicate,0)=0"
    ).fetchall()
    total_jobs = len(rows)
    with_company = [r for r in rows if (r[0] or "").strip() and is_real_employer(r[0])]
    rejected = len([r for r in rows if (r[0] or "").strip() and not is_real_employer(r[0])])

    # عدّ الجهات مع حفظ الشكل الأكثر ظهوراً للاسم
    per_company: dict[str, dict] = {}
    display: dict[str, Counter] = defaultdict(Counter)
    for company, title, skills, portal, country, seen_at, _url in with_company:
        key = normalize_company(company)
        if not key:
            continue
        display[key][(company or "").strip()] += 1
        entry = per_company.setdefault(key, {"jobs": 0, "portals": Counter(), "countries": Counter(),
                                             "titles": [], "sectors": Counter(), "first": seen_at or ""})
        entry["jobs"] += 1
        entry["portals"][portal or "?"] += 1
        entry["countries"][country or "?"] += 1
        entry["sectors"][sector_of(title, skills)] += 1
        if len(entry["titles"]) < 30 and title:
            entry["titles"].append(title)

    wanted = (args.sector or "").strip().lower()
    if wanted:
        per_company = {k: v for k, v in per_company.items() if v["sectors"].get(wanted)}
        if not per_company:
            print(f"لا جهات في الأرشيف لهذا القطاع: {wanted}", file=sys.stderr)
            return 1

    def sort_count(entry: dict) -> int:
        """عند تصفية قطاع نرتّب بعدد وظائف **ذلك القطاع**، لا بالعدد الكلي."""
        return entry["sectors"].get(wanted, 0) if wanted else entry["jobs"]

    ranked = sorted(per_company.items(), key=lambda kv: (-sort_count(kv[1]), kv[0]))
    report = []
    for key, entry in ranked:
        shown = sort_count(entry)
        if shown < args.min:
            continue
        top_sector = entry["sectors"].most_common(1)[0][0]
        report.append({
            "company": display[key].most_common(1)[0][0],
            "jobs": shown,
            "jobs_total": entry["jobs"],
            "sector": wanted or top_sector,
            "portals": dict(entry["portals"]),
            "first_seen": entry["first"][:10],
            "sample_titles": entry["titles"][:3],
        })

    if args.json:
        import json
        print(json.dumps({
            "total_jobs": total_jobs,
            "jobs_with_real_employer": len(with_company),
            "jobs_rejected_as_portal": rejected,
            "companies": len(per_company),
            "min_postings": args.min,
            "sector_filter": wanted or None,
            "top": report[:args.top],
        }, ensure_ascii=False, indent=1))
        return 0

    print("═" * 78)
    print("  تقرير سوقي بالجهات — من أرشيف المنصة (SQL خالص · بلا ذكاء · بلا توكن)")
    print("═" * 78)
    print(f"  الوظائف في الأرشيف     : {total_jobs}")
    print(f"  منها بجهة عمل حقيقية   : {len(with_company)} ({len(with_company) * 100 // max(1, total_jobs)}%)")
    print(f"  مُستبعَد (بوابة/مجمّع)  : {rejected}")
    print(f"  جهات مميّزة            : {len(per_company)}  ·  الحد الأدنى للعرض: {args.min} إعلاناً")
    if wanted:
        print(f"  القطاع                : {wanted} (العدّ لوظائف القطاع وحدها)")
    print()
    print(f"  {'الجهة':<40} {'إعلانات':>7}  {'القطاع':<14} {'أول ظهور':<10}")
    print("  " + "─" * 74)
    for item in report[:args.top]:
        name = item["company"][:38]
        print(f"  {name:<40} {item['jobs']:>7}  {item['sector']:<14} {item['first_seen']:<10}")
    print()
    print("  ⓘ المصدر: ما التقطته جولات المنصة فقط — عيّنة موثّقة لا حصر للسوق.")
    print("    كل صف يُعاد حسابه من وظائف محفوظة بروابطها؛ ولا تُعرض جهة بأقل من الحد الأدنى.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
