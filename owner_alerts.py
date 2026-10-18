"""Deliver the durable owner alert outbox; run separately from request workers.

Usage: python3 owner_alerts.py --once (or omit --once for a persistent worker).
"""
import argparse
import hashlib
import json
import math
import os
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

from app_config import load_environment
from observability import external_alert_settings, get_monitor, retry_after
from telegram_alerts import TelegramDeliveryError, send_alert


def deliver_pending(monitor, *, send=None, limit=10):
    monitor.heartbeat("owner_alerts", {"phase": "delivery"})
    settings = external_alert_settings()
    channel = settings["channel"]
    url = os.environ.get("OWNER_ALERT_WEBHOOK_URL", "").strip()
    if not settings["configured"]:
        return {"sent": 0, "failed": 0, "configured": False}
    if channel == "webhook" and (urlsplit(url).scheme != "https" or not urlsplit(url).hostname):
        raise ValueError("OWNER_ALERT_WEBHOOK_URL must be an HTTPS URL")
    try:
        start_at = float(os.environ.get("OWNER_ALERTS_START_AT", "0") or "0")
        if not math.isfinite(start_at):
            start_at = 0
    except ValueError:
        start_at = 0
    # A newly activated channel starts with current incidents; historical test
    # rows stay in the inbox without flooding the recipient on first startup.
    with monitor.connection() as con:
        con.execute("UPDATE alert_outbox SET state='skipped' WHERE state='pending' AND created<?", (start_at,))
    send = send or requests.post
    sent = failed = 0
    destination = (os.environ.get("TELEGRAM_BOT_TOKEN", "") + ":" + os.environ.get("TELEGRAM_OWNER_CHAT_ID", "")) if channel == "telegram" else url
    cooldown_scope = "owner-alerts:" + channel + ":" + hashlib.sha256(destination.encode()).hexdigest()
    wait_for_channel = monitor.admit(cooldown_scope)
    if wait_for_channel:
        return {"sent": 0, "failed": 0, "configured": True, "retry_after_seconds": wait_for_channel}
    for _ in range(max(1, min(limit, 100))):
        now = time.time()
        with monitor.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("""SELECT * FROM alert_outbox WHERE state='pending'
                AND next_attempt<=? AND lease_until<=? ORDER BY
                CASE WHEN json_valid(payload) THEN CASE json_extract(payload,'$.severity')
                    WHEN 'critical' THEN 0 WHEN 'error' THEN 1 ELSE 2 END ELSE 3 END,id LIMIT 1""", (now, now)).fetchone()
            if row:
                con.execute("UPDATE alert_outbox SET lease_until=?,attempts=attempts+1 WHERE id=?",
                            (now + 60, row["id"]))
        if not row:
            monitor.provider_succeeded(cooldown_scope)
            break
        wait = None
        status = None
        monitor.heartbeat("owner_alerts", {"phase": "sending", "alert_id": row["id"]})
        try:
            if channel == "telegram":
                send_alert(json.loads(row["payload"]), send=send)
                status, success = 200, True
            else:
                headers = {"Content-Type": "application/json", "Idempotency-Key": f"owner-alert-{row['id']}"}
                token = os.environ.get("OWNER_ALERT_WEBHOOK_TOKEN", "")
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                with send(url, json=json.loads(row["payload"]), headers=headers,
                          timeout=(3, 5), allow_redirects=False, stream=True) as response:
                    status = response.status_code
                    success = 200 <= response.status_code < 300
                    wait = retry_after(response.headers.get("Retry-After"))
        except TelegramDeliveryError as error:
            status, wait, success = error.status, error.wait, False
        except requests.RequestException:
            success = False
        except (ValueError, TypeError, KeyError):
            status, success = 422, False
        attempts = row["attempts"] + 1
        permanent = status is not None and 400 <= status < 500 and status not in (408, 429)
        state = "sent" if success else ("failed" if permanent or attempts >= 5 else "pending")
        with monitor.connection() as con:
            con.execute("UPDATE alert_outbox SET state=?,lease_until=0,next_attempt=? WHERE id=?",
                        (state, time.time() + max(wait or 0, min(3600, 30 * 2 ** attempts)), row["id"]))
        sent += int(success)
        failed += int(not success)
        monitor.event("alert.delivery", source="owner_alerts", level="info" if success else "warning", data={
            "operation": "owner_" + channel, "alert_id": row["id"], "incident_id": row["incident_id"],
            "state": state, "attempt": attempts, "response_status": status})
        if status == 429 or (channel == "telegram" and status in (400, 401, 403, 404)):
            monitor.provider_failed(cooldown_scope, status, wait)
            break
        if success:
            monitor.provider_succeeded(cooldown_scope)
        if channel == "telegram":
            # Stay below the per-chat message rate even during a burst.
            time.sleep(1.1)
    return {"sent": sent, "failed": failed, "configured": True}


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
