"""LinkedIn ingestion for Saudi Arabia via the installed public CLI.

Why this shape
--------------
* The CLI returns public job cards (title, company, city, date, url) — no
  descriptions. That is enough for discovery + search by title/company; the
  detail page stays on LinkedIn.
* We never bypass access controls: if the CLI is blocked we record the failure
  and stop, we do not rotate identity or solve CAPTCHAs.
* Each run covers a rotating slice (field × city) so the load stays small and
  every field is refreshed within a few days.

Usage:
    python3 ops/linkedin_sweep.py            # one rotating slice
    python3 ops/linkedin_sweep.py --slice 0  # explicit slice
"""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

from market_insights import MarketCorpus  # noqa: E402

CITIES = ["Riyadh, Saudi Arabia", "Jeddah, Saudi Arabia", "Dammam, Saudi Arabia"]
QUERIES = [
    "data engineer", "devops engineer", "security analyst", "software engineer",
    "accountant", "project manager", "digital marketing", "human resources",
    "civil engineer", "sales representative", "customer service", "graphic designer",
    "مهندس بيانات", "محاسب", "مدير مشاريع", "أخصائي أمن معلومات",
]
MAX_AGE_DAYS = 60
PAGES = 2
PER_PAGE = 10


def cli_path(portal="linkedin"):
    return ROOT / ".agents" / "skills" / f"{portal}-search" / "cli" / "src" / "cli.ts"


def fetch(query, city, page):
    cmd = ["bun", "run", str(cli_path()), "search", "--query", query,
           "--location", city, "--limit", str(PER_PAGE), "--page", str(page), "--format", "json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        return [], (proc.stderr or "cli_error").strip()[:160]
    try:
        return json.loads(proc.stdout).get("results", []), None
    except json.JSONDecodeError:
        return [], "bad_json"


def fresh(job):
    try:
        posted = datetime.strptime(str(job.get("date"))[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return False
    age = datetime.now(timezone.utc) - posted
    if age < timedelta(days=-1):
        return False  # تاريخ مستقبلي: غير موثوق
    return age <= timedelta(days=MAX_AGE_DAYS)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slice", type=int, default=None)
    args = parser.parse_args()

    total = len(QUERIES) * len(CITIES)
    if args.slice is not None:
        index = args.slice
    else:
        cursor = ROOT / ".runtime" / "linkedin_cursor.txt"
        try:
            index = int(cursor.read_text().strip())
        except Exception:  # noqa: BLE001
            index = 0
        cursor.write_text(str((index + 1) % total))
    query = QUERIES[index % len(QUERIES)]
    city = CITIES[(index // len(QUERIES)) % len(CITIES)]

    jobs, errors, stale = [], [], 0
    for page in range(1, PAGES + 1):
        found, error = fetch(query, city, page)
        if error:
            errors.append(error)
            break
        if not found:
            break
        for job in found:
            if not fresh(job):
                stale += 1
                continue
            jobs.append({
                "id": str(job.get("id") or ""),
                "title": job.get("title"),
                "company": job.get("company"),
                "location": job.get("location"),
                "date": job.get("date"),
                "url": job.get("url"),
                "portal": "linkedin",
            })

    stats = {"added": 0, "updated": 0, "ignored": 0}
    if jobs:
        stats = MarketCorpus(ROOT / ".runtime" / "market_corpus.sqlite3").record_jobs(jobs, source="linkedin")
    result = {"slice": index, "query": query, "city": city, "fetched": len(jobs) + stale,
              "kept": len(jobs), "stale_dropped": stale, "written": stats, "errors": errors[:2]}
    print(json.dumps(result, ensure_ascii=False))
    return 1 if errors and not jobs else 0


if __name__ == "__main__":
    sys.exit(main())
