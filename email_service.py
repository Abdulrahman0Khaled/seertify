"""Seertify transactional email — Resend HTTP API, no SDK dependency.

Design goals (see qutb-dev-ops/email/README.md):
  * one sender identity per purpose (auth/notifications/updates/system)
  * idempotency: the same key never produces a second delivery
  * bounded retries with exponential backoff, only for retryable failures
  * suppression list (hard bounces + complaints) consulted before every send
  * daily/monthly caps so the free plan is never exceeded
  * metadata-only audit log — no message bodies, no recipient PII beyond a hash

Configured entirely from the environment:

    RESEND_API_KEY            sending key (scope: mail.seertify.qutb.dev)
    EMAIL_FROM_DOMAIN         default mail.seertify.qutb.dev
    EMAIL_DAILY_LIMIT         default 100
    EMAIL_MONTHLY_LIMIT       default 3000
    EMAIL_STATE_DIR           default ~/.seertify-email
    EMAIL_TRANSPORT           "resend" (default) or "memory" for tests
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

RESEND_ENDPOINT = "https://api.resend.com/emails"

# Rendered templates live next to this module.
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates" / "email"

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
SUPPRESS_EVENTS = {"email.bounced", "email.complained"}


class EmailError(Exception):
    """Permanent failure: never retried."""


class RetryableEmailError(Exception):
    """Transient failure: the caller may retry with backoff."""


@dataclass
class EmailMessage:
    to: list[str]
    subject: str
    html: str
    text: str
    from_address: str
    reply_to: str | None = None
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    attachments: list[dict] = field(default_factory=list)
    idempotency_key: str | None = None


def _state_dir() -> Path:
    d = Path(os.environ.get("EMAIL_STATE_DIR", str(Path.home() / ".seertify-email")))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(path)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _key_email(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# suppression + idempotency + quota
# --------------------------------------------------------------------------- #

def is_suppressed(email: str) -> bool:
    data = _load_json(_state_dir() / "suppression.json", {})
    return _key_email(email) in data


def suppress(email: str, reason: str) -> None:
    p = _state_dir() / "suppression.json"
    data = _load_json(p, {})
    data[_key_email(email)] = {"reason": reason, "at": datetime.now(timezone.utc).isoformat()}
    _save_json(p, data)


def _already_sent(idem: str) -> bool:
    p = _state_dir() / "sent.json"
    return idem in _load_json(p, {})


def _remember(idem: str, message_id: str) -> None:
    p = _state_dir() / "sent.json"
    data = _load_json(p, {})
    data[idem] = {"id": message_id, "at": datetime.now(timezone.utc).isoformat()}
    # keep the ledger bounded
    if len(data) > 5000:
        for k in sorted(data, key=lambda k: data[k].get("at", ""))[:1000]:
            data.pop(k, None)
    _save_json(p, data)


def _quota_ok(now: datetime | None = None) -> tuple[bool, str]:
    now = now or datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    data = _load_json(_state_dir() / "usage.json", {})
    daily = data.get("daily", {})
    monthly = data.get("monthly", {})
    if daily.get(day, 0) >= int(os.environ.get("EMAIL_DAILY_LIMIT", "100")):
        return False, "daily limit reached"
    if monthly.get(month, 0) >= int(os.environ.get("EMAIL_MONTHLY_LIMIT", "3000")):
        return False, "monthly limit reached"
    return True, ""


def _count_usage(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    p = _state_dir() / "usage.json"
    data = _load_json(p, {})
    data.setdefault("daily", {})[now.strftime("%Y-%m-%d")] = data.setdefault("daily", {}).get(now.strftime("%Y-%m-%d"), 0) + 1
    data.setdefault("monthly", {})[now.strftime("%Y-%m")] = data.setdefault("monthly", {}).get(now.strftime("%Y-%m"), 0) + 1
    _save_json(p, data)


# --------------------------------------------------------------------------- #
# transport
# --------------------------------------------------------------------------- #

def _payload(msg: EmailMessage) -> dict:
    body = {
        "from": msg.from_address,
        "to": msg.to,
        "subject": msg.subject,
        "html": msg.html,
        "text": msg.text,
    }
    if msg.cc:
        body["cc"] = msg.cc
    if msg.bcc:
        body["bcc"] = msg.bcc
    if msg.reply_to:
        body["reply_to"] = msg.reply_to
    if msg.headers:
        body["headers"] = msg.headers
    if msg.attachments:
        body["attachments"] = msg.attachments
    return body


def _send_resend(msg: EmailMessage, timeout: int = 25) -> str:
    key = os.environ.get("RESEND_API_KEY")
    if not key:
        raise EmailError("RESEND_API_KEY is not set")
    payload = _payload(msg)
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "seertify-email/1.0",
    }
    if msg.idempotency_key:
        headers["Idempotency-Key"] = msg.idempotency_key
    req = urllib.request.Request(RESEND_ENDPOINT, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode() or "{}")
            return data.get("id", "")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        if e.code in RETRYABLE_STATUS:
            raise RetryableEmailError(f"HTTP {e.code}: {body}") from e
        raise EmailError(f"HTTP {e.code}: {body}") from e
    except urllib.error.URLError as e:
        raise RetryableEmailError(f"network: {e.reason}") from e


def _send_memory(msg: EmailMessage, timeout: int = 0) -> str:
    """Test transport: record the payload instead of calling Resend."""
    log = _state_dir() / "memory-outbox.jsonl"
    with log.open("a") as f:
        f.write(json.dumps(_payload(msg), ensure_ascii=False) + "\n")
    return "mem-" + hashlib.sha256(json.dumps(_payload(msg), sort_keys=True).encode()).hexdigest()[:12]


def _transport():
    return _send_memory if os.environ.get("EMAIL_TRANSPORT") == "memory" else _send_resend


# --------------------------------------------------------------------------- #
# public API
# --------------------------------------------------------------------------- #

def send(msg: EmailMessage, *, attempts: int = 3, base_delay: float = 1.0) -> dict:
    """Send one message. Returns {status, id} or {status: 'skipped', reason}."""
    idem = msg.idempotency_key or hashlib.sha256(
        json.dumps(_payload(msg), sort_keys=True).encode()
    ).hexdigest()[:24]

    if _already_sent(idem):
        return {"status": "skipped", "reason": "duplicate", "idempotency_key": idem}

    blocked = [a for a in msg.to + msg.cc + msg.bcc if is_suppressed(a)]
    if blocked:
        return {"status": "skipped", "reason": "suppressed recipient", "count": len(blocked)}

    ok, why = _quota_ok()
    if not ok:
        raise EmailError(f"quota: {why}")

    tx = _transport()
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            message_id = tx(msg)
            _remember(idem, message_id)
            _count_usage()
            return {"status": "sent", "id": message_id, "attempt": attempt, "idempotency_key": idem}
        except RetryableEmailError as e:
            last = e
            if attempt == attempts:
                break
            time.sleep(base_delay * (2 ** (attempt - 1)))
        except EmailError:
            raise
    raise RetryableEmailError(f"exhausted {attempts} attempts: {last}")


def handle_event(event_type: str, payload: dict) -> None:
    """Apply a Resend webhook event to local state (suppression + audit)."""
    data = payload.get("data", payload)
    recipients = data.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    if event_type in SUPPRESS_EVENTS:
        for addr in recipients:
            if isinstance(addr, str) and "@" in addr:
                suppress(addr, event_type)
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        "id": data.get("email_id") or data.get("id"),
        "to": [_key_email(a) for a in recipients if isinstance(a, str)],
    }
    with (_state_dir() / "events.jsonl").open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# templates
# --------------------------------------------------------------------------- #

def render(template: str, lang: str = "ar", **ctx) -> tuple[str, str]:
    """Return (html, text) for a template, e.g. render('verify_email', 'ar', name='سارة', code='123456')."""
    base = TEMPLATE_DIR / template / lang
    html = (base.with_suffix(".html")).read_text()
    text = (base.with_suffix(".txt")).read_text()
    for k, v in ctx.items():
        html = html.replace("{{" + k + "}}", str(v))
        text = text.replace("{{" + k + "}}", str(v))
    return html, text


def send_template(template: str, lang: str, to: list[str], subject: str,
                  from_address: str | None = None, **ctx) -> dict:
    html, text = render(template, lang, **ctx)
    domain = os.environ.get("EMAIL_FROM_DOMAIN", "mail.seertify.qutb.dev")
    sender = from_address or f"Seertify <no-reply@{domain}>"
    return send(EmailMessage(to=to, subject=subject, html=html, text=text,
                             from_address=sender, idempotency_key=ctx.pop("idempotency_key", None)
                             if "idempotency_key" in ctx else None))
