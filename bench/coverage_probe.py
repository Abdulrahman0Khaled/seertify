"""Measure LinkedIn (and other) coverage for Saudi Arabia: unique jobs, freshness.

Runs a fixed query set through the installed CLI adapters and reports unique
Saudi postings by city/field, duplicates across queries, and posting age.
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
BUN = "bun"
QUERIES = ["data engineer", "devops engineer", "security analyst", "accountant",
           "تسويق رقمي", "project manager", "software engineer", "مهندس بيانات"]
OUT = Path("/tmp/linkedin_coverage.json")


def run(portal, query, limit=20):
    cli = ROOT / ".agents" / "skills" / f"{portal}-search" / "cli" / "src" / "cli.ts"
    if not cli.is_file():
        return [], "missing"
    cmd = [BUN, "run", str(cli), "search", "--query", query,
           "--location", "Riyadh, Saudi Arabia", "--limit", str(limit), "--format", "json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return [], "timeout"
    if proc.returncode != 0:
        return [], (proc.stderr or "")[:120]
    try:
        return json.loads(proc.stdout).get("results", []), None
    except json.JSONDecodeError:
        return [], "bad_json"


def age_days(value):
    try:
        return (datetime.now(timezone.utc) - datetime.strptime(str(value)[:10], "%Y-%m-%d")
                .replace(tzinfo=timezone.utc)).days
    except Exception:  # noqa: BLE001
        return None


def main():
    portal = sys.argv[1] if len(sys.argv) > 1 else "linkedin"
    seen, per_query, errors = {}, {}, []
    for query in QUERIES:
        jobs, error = run(portal, query)
        if error:
            errors.append(f"{query}: {error}")
        per_query[query] = len(jobs)
        for job in jobs:
            key = str(job.get("id") or job.get("url"))
            if key not in seen:
                seen[key] = job
    jobs = list(seen.values())
    ages = [a for a in (age_days(j.get("date")) for j in jobs) if a is not None]
    cities = {}
    for job in jobs:
        city = (job.get("location") or "?").split(",")[0].strip()
        cities[city] = cities.get(city, 0) + 1
    summary = {
        "portal": portal,
        "queries": len(QUERIES),
        "fetched": sum(per_query.values()),
        "unique": len(jobs),
        "duplicate_rate": round(1 - len(jobs) / max(1, sum(per_query.values())), 3),
        "with_date": len(ages),
        "fresh_7d": sum(1 for a in ages if a <= 7),
        "fresh_30d": sum(1 for a in ages if a <= 30),
        "oldest_days": max(ages) if ages else None,
        "cities": dict(sorted(cities.items(), key=lambda kv: -kv[1])[:6]),
        "per_query": per_query,
        "errors": errors[:3],
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
