"""Delivery policy: retain every incident, notify only at actionable intervals."""
from dataclasses import dataclass

from observability import setting


@dataclass(frozen=True)
class DeliveryPolicy:
    mode: str
    delay: int
    repeat: int
    group: str


def delivery_policy(source, code, status, severity, operation=""):
    # These are ordinary validation/authentication decisions, not outages.
    expected_http = source == "http" and status in (400, 401, 403, 404, 405, 409, 413, 415, 422)
    expected_ai = code in ("invalid_input", "input_limit", "budget", "busy")
    if expected_http or expected_ai or code in ("PLATFORM_BUSY", "logged_warning"):
        return DeliveryPolicy("local", 0, 0, "")
    # A missing provider setting affects several operations but has one cause.
    family = "ai" if source in ("ai_service", "gemini", "openrouter") else source
    group = f"{family}:{code}:{status or ''}"
    if source == "watchdog":
        group = code
    if severity == "critical":
        return DeliveryPolicy("urgent", 0, setting("OWNER_ALERT_CRITICAL_REPEAT_SECONDS", 3600, 300, 86400), group)
    if severity == "error":
        return DeliveryPolicy("digest", setting("OWNER_ALERT_ERROR_DELAY_SECONDS", 60, 0, 3600),
                              setting("OWNER_ALERT_ERROR_REPEAT_SECONDS", 21600, 300, 86400), group)
    return DeliveryPolicy("digest", setting("OWNER_ALERT_WARNING_DELAY_SECONDS", 3600, 0, 86400),
                          setting("OWNER_ALERT_WARNING_REPEAT_SECONDS", 86400, 3600, 604800), group)


def notification_batch(payloads):
    """Bound the chat message while each original incident remains in the inbox."""
    if len(payloads) == 1:
        return payloads[0]
    groups = {}
    for payload in payloads:
        key = (payload.get("group_key") or f"{payload.get('source')}:{payload.get('code')}", bool(payload.get("recovered")))
        entry = groups.setdefault(key, {key: payload.get(key) for key in (
            "source", "code", "severity", "impact", "action", "incident_id", "recovered")})
        entry["count"] = entry.get("count", 0) + 1
    rank = {"critical": 0, "error": 1, "warning": 2, "info": 3}
    severity = min((item.get("severity", "warning") for item in payloads), key=lambda x: rank.get(x, 2))
    return {"notification_type": "digest", "severity": severity, "occurred_at": max(p.get("occurred_at", 0) for p in payloads),
            "total": len(payloads), "group_count": len(groups), "items": list(groups.values())[:8]}
