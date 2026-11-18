"""Source health monitor: knows when a Saudi job source is down.

Runs a small fixed query set per source, records counts/freshness/errors into
.runtime/source_health.json, and exits non-zero when a source that used to work
now fails — so the cron job only speaks when something is actually broken.

No proxy rotation, no evasion: a source that blocks us stays blocked and is
reported as such.
"""
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))

STATE = ROOT / ".runtime" / "source_health.json"
QUERIES = ["data engineer", "محاسب", "مهندس"]
PORTALS = ["jadarat", "tanqeeb", "bayt"]
# مصادر معطّلة معروف سببها (حجب المزوّد) — تُسجَّل ولا تُنبّه كل مرة.
KNOWN_BLOCKED = {"bayt"}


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


def probe(portal):
    try:
        module = __import__(f"{portal}_search")
    except Exception as exc:  # noqa: BLE001
        return {"status": "import_error", "error": type(exc).__name__, "jobs": 0}
    jobs, errors = [], []
    for query in QUERIES:
        try:
            found, warnings, _ = module.search([query], limit=5)
            jobs.extend(found)
            errors.extend(w.get("code", "?") for w in (warnings or []))
        except Exception as exc:  # noqa: BLE001
            errors.append(type(exc).__name__)
    ages = [a for a in (age_days(j.get("date")) for j in jobs) if a is not None]
    return {
        "status": "ok" if jobs else ("blocked" if errors else "empty"),
        "jobs": len(jobs),
        "fresh_14d": sum(1 for a in ages if a <= 14),
        "median_age_days": round(statistics.median(ages), 1) if ages else None,
        "error_codes": sorted(set(errors)),
    }


def main():
    previous = {}
    if STATE.exists():
        try:
            previous = json.loads(STATE.read_text())
        except Exception:  # noqa: BLE001
            previous = {}
    current = {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": {}}
    problems = []
    for portal in PORTALS:
        result = probe(portal)
        current["sources"][portal] = result
        was_ok = previous.get("sources", {}).get(portal, {}).get("status") == "ok"
        if result["status"] != "ok":
            if portal in KNOWN_BLOCKED:
                pass  # معروف ومُوثّق؛ لا ضجيج
            else:
                problems.append(f"{portal}: {result['status']} ({','.join(result['error_codes']) or 'no results'})")
        elif was_ok and result["jobs"] == 0:
            problems.append(f"{portal}: regressed to zero results")
        # بيانات قديمة تُعرض كحديثة = مشكلة أيضاً
        if result["status"] == "ok" and result["median_age_days"] is not None and result["median_age_days"] > 30:
            problems.append(f"{portal}: stale inventory (median age {result['median_age_days']}d)")
    STATE.write_text(json.dumps(current, ensure_ascii=False, indent=1))
    if problems:
        print("SOURCE HEALTH PROBLEMS: " + " | ".join(problems))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
