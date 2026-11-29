"""Deliver the durable owner alert outbox; run separately from request workers.

Usage: python3 owner_alerts.py --once (or omit --once for a persistent worker).
"""
import argparse
import json
import os
import sqlite3
import time
from pathlib import Path


from app_config import load_environment
from observability import get_monitor


from alert_delivery import deliver_pending


def supervise_watchdog(monitor, started, previous_incident=None):
    if os.environ.get("WATCHDOG_ENABLED", "false").lower() != "true":
        return previous_incident
    with monitor.connection() as con:
        row = con.execute("SELECT updated FROM heartbeats WHERE component='system_watchdog'").fetchone()
    age = time.time() - (row[0] if row else started)
    if age > 120:
        return monitor.event("health.failure", source="owner_alerts", code="WATCHDOG_STALE", problem=True,
            level="critical", impact="المراقبة الاستباقية للخدمات والموارد",
            action="راجع خدمة ai-job-search-watchdog.service؛ عامل التنبيهات يعمل مستقلاً عنها.",
            data={"operation": "watchdog_supervision", "age_seconds": round(age)}) or previous_incident
    if previous_incident:
        monitor.recover(previous_incident, source="owner_alerts", operation="watchdog_supervision")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    load_environment(Path(__file__).resolve().parent / ".env")
    monitor = get_monitor()
    started = time.time()
    watchdog_incident = None
    while True:
        try:
            watchdog_incident = supervise_watchdog(monitor, started, watchdog_incident)
            result = deliver_pending(monitor)
        except (OSError, ValueError, sqlite3.Error):
            monitor.event("alert.worker_failure", source="owner_alerts", level="warning",
                          data={"operation": "delivery_cycle", "message": "Delivery worker will retry shortly"})
            result = {"sent": 0, "failed": 0, "configured": False}
        if args.once:
            print(json.dumps(result))
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
