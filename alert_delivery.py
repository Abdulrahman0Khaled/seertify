"""Durable, batched delivery with independent urgent and digest rate limits."""
import hashlib
import json
import math
import os
import time
from urllib.parse import urlsplit

import requests

from alert_policy import delivery_policy, notification_batch
from observability import external_alert_settings, retry_after, setting
from telegram_alerts import TelegramDeliveryError, send_alert


def deliver_pending(monitor, *, send=None, limit=50):
    monitor.heartbeat("owner_alerts", {"phase": "delivery"})
    settings = external_alert_settings()
    channel = settings["channel"]
    result = {"sent": 0, "failed": 0, "configured": settings["configured"]}
    if not settings["configured"]:
        return result
    url = os.environ.get("OWNER_ALERT_WEBHOOK_URL", "").strip()
    if channel == "webhook" and (urlsplit(url).scheme != "https" or not urlsplit(url).hostname):
        raise ValueError("OWNER_ALERT_WEBHOOK_URL must be an HTTPS URL")
    destination = os.environ.get("TELEGRAM_BOT_TOKEN", "") + ":" + os.environ.get("TELEGRAM_OWNER_CHAT_ID", "") if channel == "telegram" else url
    scope = "owner-alerts:" + channel + ":" + hashlib.sha256(destination.encode()).hexdigest()
    cooldown = monitor.admit(scope)
    if cooldown:
        return {**result, "retry_after_seconds": cooldown}
    now = time.time()
    try:
        start_at = float(os.environ.get("OWNER_ALERTS_START_AT", "0") or "0")
        start_at = start_at if math.isfinite(start_at) else 0
    except ValueError:
        start_at = 0
    rows, payloads = [], []
    with monitor.connection() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE alert_outbox SET state='skipped' WHERE state='pending' AND created<? AND lease_until<=?", (start_at, now))
        con.execute("INSERT OR IGNORE INTO notification_channels(scope) VALUES (?)", (scope,))
        gate = con.execute("SELECT * FROM notification_channels WHERE scope=?", (scope,)).fetchone()
        if gate["lease_until"] > now:
            return result
        candidates = con.execute("""SELECT a.*,i.state incident_state FROM alert_outbox a
            LEFT JOIN incidents i ON i.id=a.incident_id WHERE a.state='pending'
            AND a.next_attempt<=? AND a.lease_until<=? ORDER BY
            CASE WHEN json_valid(a.payload) AND json_extract(a.payload,'$.severity')='critical' THEN 0 ELSE 1 END,a.id LIMIT ?""",
            (now, now, max(1, min(limit, 100)))).fetchall()
        for row in candidates:
            try:
                payload = json.loads(row["payload"])
                if not isinstance(payload, dict):
                    raise ValueError()
            except (ValueError, TypeError):
                con.execute("UPDATE alert_outbox SET state='failed' WHERE id=?", (row["id"],))
                continue
            plan = delivery_policy(payload.get("source", ""), payload.get("code", ""), payload.get("status"), payload.get("severity", "warning"))
            if (plan.mode == "local" and not payload.get("recovered")) or (row["incident_state"] == "resolved" and not payload.get("recovered")):
                con.execute("UPDATE alert_outbox SET state='superseded' WHERE id=?", (row["id"],))
                continue
            urgent = payload.get("severity") == "critical" and not payload.get("recovered")
            last = gate["last_urgent"] if urgent else gate["last_digest"]
            interval = setting("OWNER_ALERT_URGENT_MIN_SECONDS", 60, 15, 3600) if urgent else setting("OWNER_ALERT_DIGEST_MIN_SECONDS", 900, 60, 86400)
            if payload.get("severity") == "warning" and not payload.get("recovered"):
                interval = max(interval, setting("OWNER_ALERT_WARNING_MIN_SECONDS", 3600, 60, 86400))
            if last and now < last + interval:
                con.execute("UPDATE alert_outbox SET next_attempt=MAX(next_attempt,?) WHERE id=?", (last + interval, row["id"]))
                continue
            rows.append(row)
            payloads.append(payload)
        if not rows:
            return result
        con.execute("UPDATE notification_channels SET lease_until=? WHERE scope=?", (now + 60, scope))
        for row in rows:
            con.execute("UPDATE alert_outbox SET lease_until=?,attempts=attempts+1 WHERE id=?", (now + 60, row["id"]))
    outgoing = notification_batch(payloads)
    urgent = any(p.get("severity") == "critical" and not p.get("recovered") for p in payloads)
    wait = status = None
    success = False
    monitor.heartbeat("owner_alerts", {"phase": "sending", "incidents": len(rows)})
    try:
        if channel == "telegram":
            send_alert(outgoing, send=send or requests.post)
            status, success = 200, True
        else:
            headers = {"Content-Type": "application/json", "Idempotency-Key": "owner-alert-" + "-".join(str(row["id"]) for row in rows)}
            if os.environ.get("OWNER_ALERT_WEBHOOK_TOKEN"):
                headers["Authorization"] = "Bearer " + os.environ["OWNER_ALERT_WEBHOOK_TOKEN"]
            with (send or requests.post)(url, json=outgoing, headers=headers, timeout=(3, 5), allow_redirects=False, stream=True) as response:
                status = response.status_code
                success = 200 <= status < 300
                wait = retry_after(response.headers.get("Retry-After"))
    except TelegramDeliveryError as error:
        status, wait = error.status, error.wait
    except requests.RequestException:
        pass
    except (ValueError, TypeError, KeyError):
        status = 422
    permanent = status is not None and 400 <= status < 500 and status not in (408, 429)
    completed = time.time()
    with monitor.connection() as con:
        for row in rows:
            attempts = row["attempts"] + 1
            state = "sent" if success else ("failed" if permanent or attempts >= 5 else "pending")
            con.execute("UPDATE alert_outbox SET state=?,lease_until=0,next_attempt=? WHERE id=?",
                (state, completed + max(wait or 0, min(3600, 30 * 2 ** attempts)), row["id"]))
        field = "last_urgent" if urgent else "last_digest"
        if success:
            con.execute(f"UPDATE notification_channels SET lease_until=0,{field}=? WHERE scope=?", (completed, scope))
            if urgent and any(p.get("severity") != "critical" or p.get("recovered") for p in payloads):
                con.execute("UPDATE notification_channels SET last_digest=? WHERE scope=?", (completed, scope))
        else:
            con.execute("UPDATE notification_channels SET lease_until=0 WHERE scope=?", (scope,))
    monitor.event("alert.delivery", source="owner_alerts", level="info" if success else "warning", data={
        "operation": "owner_" + channel, "alert_ids": [row["id"] for row in rows], "incidents": len(rows),
        "state": "sent" if success else ("failed" if permanent else "pending"), "response_status": status})
    if success:
        monitor.provider_succeeded(scope)
    else:
        monitor.provider_failed(scope, status, wait)
    return {**result, "sent": int(success), "failed": int(not success), "incidents": len(rows)}
