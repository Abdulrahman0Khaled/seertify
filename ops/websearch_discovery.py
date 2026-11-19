"""Discover Saudi postings on company career pages / ATS boards via Brave Search.

Why this exists
---------------
Many Saudi vacancies never appear on a local board: they live on the employer's
Greenhouse/Lever/Workable/Ashby page (and are mirrored to LinkedIn). Those pages
are public and indexable. A small number of `site:` queries surfaces them for a
fraction of the cost of crawling, and without touching a protected endpoint.

Budget: a handful of queries per run, once a day. Results are ingested with the
ATS name as the portal so the source stays auditable.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

from market_insights import MarketCorpus  # noqa: E402

OUT = ROOT / ".runtime" / "websearch_discovery.json"
ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

# شكل رابط الإعلان الفعلي لكل منصة (لا صفحة اللوحة).
POSTING_PATHS = {
    "jobs.lever.co": r"^/[^/]+/[0-9a-f-]{16,}$",
    "boards.greenhouse.io": r"^/[^/]+/jobs/\d+",
    "job-boards.greenhouse.io": r"^/[^/]+/jobs/\d+",
    "apply.workable.com": r"^/[^/]+/j/[A-Z0-9]+",
    "jobs.ashbyhq.com": r"^/[^/]+/[0-9a-f-]{16,}",
    "careers.smartrecruiters.com": r"^/[^/]+/[^/]+/\d+",
}

ATS = {
    "jobs.lever.co": "lever",
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "apply.workable.com": "workable",
    "jobs.ashbyhq.com": "ashby",
    "careers.smartrecruiters.com": "smartrecruiters",
}

QUERIES = [
    'site:jobs.lever.co "Saudi Arabia"',
    'site:boards.greenhouse.io "Saudi Arabia"',
    'site:job-boards.greenhouse.io "Riyadh"',
    'site:apply.workable.com "Saudi Arabia"',
    'site:jobs.ashbyhq.com "Saudi Arabia"',
    'site:careers.smartrecruiters.com "Saudi Arabia"',
]

CITY_WORDS = ("riyadh", "jeddah", "dammam", "khobar", "makkah", "medina", "saudi", "الرياض", "جدة", "الدمام")


def brave(query, count=20):
    key = os.environ.get("BRAVE_SEARCH_API_KEY") or ""
    if not key:
        env = Path.home() / ".hermes" / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("BRAVE_SEARCH_API_KEY="):
                    key = line.split("=", 1)[1].strip()
    if not key:
        return [], "no_key"
    url = ENDPOINT + "?" + urllib.parse.urlencode({"q": query, "count": count, "safesearch": "moderate"})
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "X-Subscription-Token": key,
        "User-Agent": "SeertifyDiscovery/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode())
    except Exception as exc:  # noqa: BLE001
        return [], f"http:{type(exc).__name__}"
    return data.get("web", {}).get("results", []), None


def portal_of(url):
    """يعيد (المنصة، الشركة) فقط إذا كان الرابط إعلاناً فعلياً."""
    import re
    from urllib.parse import urlparse
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    for ats_host, name in ATS.items():
        if ats_host in host:
            pattern = POSTING_PATHS.get(ats_host, "")
            if pattern and not re.match(pattern, parsed.path):
                return None, None  # صفحة لوحة أو تصفية، ليست إعلاناً
            company = parsed.path.strip("/").split("/")[0].replace("-", " ").title()
            return name, company
    return None, None


def clean_title(raw, company_hint=""):
    title = (raw or "").split("|")[0].split(" - ")[0].strip()
    for prefix in ("Job Application for ", "Apply for ", "Careers at "):
        if title.lower().startswith(prefix.lower()):
            title = title[len(prefix):].strip()
    return title[:240]


def is_board_page(title, company):
    """صفحة لوحة أو تصنيف، لا إعلاناً."""
    text = f"{title} {company}".lower()
    return (" careers at " in f" {text} ") or text.strip().endswith(" jobs") \
        or " jobs " in f" {text} " or text.strip() in {"lever", "ashby", "greenhouse", "workable"}


def main():
    jobs, errors, per_query = [], [], {}
    for query in QUERIES:
        results, error = brave(query)
        if error:
            errors.append(f"{query}: {error}")
            continue
        kept = 0
        for item in results:
            url = item.get("url") or ""
            portal, company_from_url = portal_of(url)
            if not portal:
                continue
            haystack = " ".join((item.get("title") or "", item.get("description") or "", url)).lower()
            if not any(word in haystack for word in CITY_WORDS):
                continue
            company = ""
            parts = (item.get("title") or "").split(" - ")
            parsed_title = clean_title(item.get("title"))
            if is_board_page(parsed_title, parts[-1] if len(parts) >= 2 else ""):
                continue
            if len(parts) >= 2:
                company = parts[-1].strip()[:240]
            jobs.append({
                "id": url.rsplit("/", 1)[-1].split("?")[0] or url,
                "title": clean_title(item.get("title")),
                "company": company or company_from_url or portal,
                "location": "Saudi Arabia",
                "url": url,
                "portal": portal,
                "date": (item.get("age") or "")[:10],
            })
            kept += 1
        per_query[query] = kept
        time.sleep(1.1)  # احترام حدود الخدمة

    stats = {"added": 0, "updated": 0, "ignored": 0}
    if jobs:
        stats = MarketCorpus(ROOT / ".runtime" / "market_corpus.sqlite3").record_jobs(jobs, source="")
    result = {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "queries": len(QUERIES), "found": len(jobs), "written": stats,
              "per_query": per_query, "errors": errors[:3]}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
