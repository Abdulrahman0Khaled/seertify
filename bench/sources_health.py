"""Saudi job sources: availability, coverage and freshness.

Runs a fixed query set through each adapter and reports: success rate, number
of jobs, how recent the postings are, and whether the source failed closed.
No proxy rotation is used here beyond the configured local transport.
"""
import json
import os
import statistics
import sys
from datetime import datetime, timezone

ROOT = "/home/ubuntu/ai-job-search"
sys.path.insert(0, ROOT)

QUERIES = ["data engineer", "محاسب", "مهندس", "مطور برمجيات", "مسؤول موارد بشرية", "أخصائي تسويق"]
PORTALS = ["jadarat", "tanqeeb", "bayt"]
OUT = "/tmp/sources_health.json"


def age_days(value):
    if not value:
        return None
    text = str(value)[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return (datetime.now(timezone.utc) - datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)).days
        except ValueError:
            continue
    return None


def main():
    report = {}
    for portal in PORTALS:
        try:
            module = __import__(f"{portal}_search")
        except Exception as exc:  # noqa: BLE001
            report[portal] = {"error": f"import: {type(exc).__name__}"}
            continue
        rows, failures = [], 0
        errors = []
        for query in QUERIES:
            try:
                jobs, warnings, _ = module.search([query], limit=10)
                if warnings:
                    failures += 1
                    errors.extend(w.get("code", "?") for w in warnings)
                rows.extend(jobs)
            except Exception as exc:  # noqa: BLE001
                failures += 1
                errors.append(type(exc).__name__)
        ages = [a for a in (age_days(j.get("date")) for j in rows) if a is not None]
        fresh = sum(1 for a in ages if a <= 14)
        report[portal] = {
            "queries": len(QUERIES),
            "failed_queries": failures,
            "jobs": len(rows),
            "jobs_with_date": len(ages),
            "fresh_14d": fresh,
            "median_age_days": round(statistics.median(ages), 1) if ages else None,
            "error_codes": sorted(set(errors)),
            "sample_titles": [j.get("title", "")[:40] for j in rows[:3]],
        }
    json.dump(report, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
