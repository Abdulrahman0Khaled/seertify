"""Telegram transport for owner alerts; credentials stay on the server."""
import json
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from observability import retry_after, scrub


class TelegramDeliveryError(Exception):
    def __init__(self, status=None, wait=None):
        # Request exceptions and Telegram descriptions may include the bot URL.
        super().__init__("Telegram alert delivery did not complete")
        self.status = status
        self.wait = wait


def bot_request(method, payload, *, send=None, token=None):
    if method not in ("getMe", "getWebhookInfo", "getUpdates", "sendMessage"):
        raise ValueError("Unsupported Telegram method")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() if token is None else token
    if not token:
        raise TelegramDeliveryError(401)
    try:
        with (send or requests.post)("https://api.telegram.org/bot" + token + "/" + method,
                json=payload, timeout=(3, 8), allow_redirects=False, stream=True) as response:
            blob = bytearray()
            for chunk in response.iter_content(chunk_size=16_384):
                blob.extend(chunk)
                if len(blob) > 524_288:
                    raise TelegramDeliveryError(502)
            try:
                data = json.loads(blob.decode("utf-8"))
            except (ValueError, UnicodeError):
                raise TelegramDeliveryError(response.status_code if response.status_code >= 400 else 502,
                                            retry_after(response.headers.get("Retry-After"))) from None
            if not isinstance(data, dict):
                raise TelegramDeliveryError(502)
            if not (200 <= response.status_code < 300 and data.get("ok") is True):
                parameters = data.get("parameters")
                parameters = parameters if isinstance(parameters, dict) else {}
                wait = retry_after(parameters.get("retry_after"))
                if wait is None:
                    wait = retry_after(response.headers.get("Retry-After"))
                status = data.get("error_code")
                status = status if type(status) is int and 400 <= status < 600 else response.status_code
                raise TelegramDeliveryError(status if status >= 400 else 502, wait)
            return data.get("result")
    except requests.RequestException:
        raise TelegramDeliveryError() from None


def format_alert(payload):
    payload = scrub(payload)
    if payload.get("notification_type") == "digest":
        heading = "🚨 أعطال مهمة تحتاج متابعة" if payload.get("severity") == "critical" else "📋 ملخص تنبيهات سيرتيفاي"
        lines = [heading, "", f"جُمعت {payload.get('total', 0)} إشارات في {payload.get('group_count', 0)} مجموعات."]
        for item in payload.get("items", []):
            if not isinstance(item, dict):
                continue
            state = "✅ تعافٍ" if item.get("recovered") else "•"
            lines.extend(["", f"{state} {item.get('source', '')} · {item.get('code', '')} ({item.get('count', 1)})",
                str(item.get("impact") or item.get("action") or "راجع لوحة مراقبة النظام.")[:250],
                "المرجع: " + str(item.get("incident_id") or "—")[:128]])
        lines.extend(["", "التفاصيل والتكرارات محفوظة في لوحة مراقبة النظام."])
        return "\n".join(lines).encode("utf-16-le")[:7800].decode("utf-16-le", errors="ignore")
    severity = {"critical": "حرج", "error": "خطأ", "warning": "تنبيه"}.get(payload.get("severity"), "تنبيه")
    heading = "✅ عادت الخدمة للعمل" if payload.get("recovered") else ("✅ اختبار تنبيهات سيرتيفاي" if payload.get("code") == "TELEGRAM_CONNECTION_TEST" else "🚨 تنبيه من نظام سيرتيفاي")
    if not payload.get("recovered") and payload.get("source") == "http" and payload.get("status") in (400, 401, 403, 404, 409, 413, 415, 422):
        heading = "⚠️ رُفض طلب لحماية المنصة"
    lines = [heading, "", "الخطورة: " + severity,
             "المصدر: " + str(payload.get("source") or "النظام"),
             "المشكلة: " + str(payload.get("code") or "غير محددة")]
    if payload.get("status") is not None:
        lines.append("حالة الخدمة: " + str(payload["status"]))
    if payload.get("impact"):
        lines.append("نطاق التأثير: " + str(payload["impact"])[:500])
    occurred = payload.get("occurred_at")
    if type(occurred) in (int, float):
        try:
            zone = ZoneInfo(os.environ.get("OWNER_ALERT_TIMEZONE", "UTC"))
        except (ZoneInfoNotFoundError, ValueError):
            zone = timezone.utc
        try:
            lines.append("الوقت: " + datetime.fromtimestamp(occurred, zone).isoformat(timespec="seconds"))
        except (ValueError, OverflowError, OSError):
            pass
    lines.extend(["التكرار: " + str(payload.get("occurrences") or 1), "",
                  "الإجراء المقترح: " + str(payload.get("action") or "راجع لوحة مراقبة النظام.")[:1500], "",
                  "رقم الحادثة: " + str(payload.get("incident_id") or "—")[:128],
                  "رقم الطلب: " + str(payload.get("request_id") or "—")[:128]])
    # Count UTF-16 units as well: emoji consume two units in Telegram entities.
    return "\n".join(lines).encode("utf-16-le")[:7800].decode("utf-16-le", errors="ignore")


def send_alert(payload, *, send=None):
    chat_id = os.environ.get("TELEGRAM_OWNER_CHAT_ID", "").strip()
    if not chat_id:
        raise TelegramDeliveryError(400)
    return bot_request("sendMessage", {"chat_id": chat_id, "text": format_alert(payload),
        "link_preview_options": {"is_disabled": True}}, send=send)
