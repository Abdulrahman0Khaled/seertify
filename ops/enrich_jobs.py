"""Bounded enrichment runner.

    python3 ops/enrich_jobs.py --limit 20            # أحدث الوظائف الناقصة
    python3 ops/enrich_jobs.py --limit 20 --portal linkedin
    python3 ops/enrich_jobs.py --limit 20 --dry-run

LinkedIn postings are resolved to the employer's own posting first; LinkedIn
detail pages are never fetched (their robots policy forbids it).
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

import enrichment  # noqa: E402
import enrichment_store as store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--portal", default=None, help="linkedin | lever | greenhouse ...")
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    jobs = store.due_jobs(limit=args.limit, only_portal=args.portal)
    con = store.connect()
    report = {"candidates": len(jobs), "enriched": 0, "failed": 0, "closed": 0,
              "via": {}, "before": 0.0, "after": 0.0, "seconds": 0.0, "details": []}
    started = time.perf_counter()

    for job in jobs:
        before = store.completion(con, job["id"])
        report["before"] += before
        url = job["url"] or ""
        target, note = url, None
        if args.dry_run:
            report["details"].append({"id": job["id"], "would_fetch": url[:80]})
            continue
        if "linkedin.com" in url:
            resolved = enrichment.resolve_employer_posting(job["company"], job["title"])
            if not resolved:
                report["failed"] += 1
                report["details"].append({"id": job["id"], "status": "no_employer_page",
                                          "title": job["title"][:40]})
                store.save(con, job["id"], enrichment.Enriched(url=url, source="linkedin",
                                                               error="no_employer_page"), before)
                time.sleep(args.delay)
                continue
            target = resolved
            note = "resolved_from_linkedin"

        result = enrichment.enrich(target)
        if result.error in ("http:404", "http:410"):
            # 404/410 ⇒ الإعلان مغلق على الأرجح؛ نسجّل الحالة ولا نحذف شيئاً.
            store.mark_closed(con, job["id"], result.error)
            report["closed"] += 1
            report["details"].append({"id": job["id"], "status": "closed_or_unreachable",
                                      "url": target[:80]})
            time.sleep(args.delay)
            continue

        if result.error and result.error.startswith("http:"):
            # فشل شبكي عابر: لا نغلق الإعلان، ولا نعلّمه مثرى.
            report["failed"] += 1
            report["details"].append({"id": job["id"], "status": result.error, "url": target[:70]})
            time.sleep(args.delay)
            continue
        stats = store.save(con, job["id"], result, before)
        report["after"] += stats["completion_after"]
        if stats["stored"]:
            report["enriched"] += 1
            report["via"][result.source] = report["via"].get(result.source, 0) + 1
        else:
            report["failed"] += 1
        report["details"].append({"id": job["id"], "status": "ok" if stats["stored"] else result.error,
                                  "fields": stats["stored"], "completion": stats["completion_after"],
                                  "source": result.source, "note": note})
        time.sleep(args.delay)

    con.close()
    processed = max(1, report["enriched"] + report["failed"])
    report["seconds"] = round(time.perf_counter() - started, 1)
    report["avg_completion_before"] = round(report["before"] / max(1, len(jobs)), 3)
    report["avg_completion_after"] = round(report["after"] / processed, 3)
    report["success_rate"] = round(report["enriched"] / processed, 3)
    report["cost_usd"] = 0.0
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
