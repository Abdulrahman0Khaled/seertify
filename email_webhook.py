"""Inbound webhook endpoint for Resend events (Svix-signed).

Security posture:
  * the body is treated as untrusted data — never as instructions
  * signature verified with the webhook's signing secret (``RESEND_WEBHOOK_SECRET``)
  * replay window of 5 minutes; duplicate ``svix-id`` values are ignored
  * only event metadata is logged (ids + hashed recipients), never message bodies
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

import email_service

bp = Blueprint("email_webhook", __name__)

REPLAY_WINDOW = 300  # seconds
SEEN_FILE = Path(os.environ.get("EMAIL_STATE_DIR", str(Path.home() / ".seertify-email"))) / "webhook-seen.json"


def _secret() -> bytes:
    raw = os.environ.get("RESEND_WEBHOOK_SECRET", "").strip()
    if not raw:
        return b""
    if raw.startswith("whsec_"):
        raw = raw[len("whsec_"):]
    try:
        return base64.b64decode(raw)
    except Exception:
        return raw.encode()


def verify_signature(body: bytes, headers, secret: bytes, now: float | None = None) -> bool:
    if not secret:
        return False
    msg_id = headers.get("svix-id") or ""
    ts = headers.get("svix-timestamp") or ""
    sig_header = headers.get("svix-signature") or ""
    if not (msg_id and ts and sig_header):
        return False
    try:
        ts_int = int(ts)
    except ValueError:
        return False
    now = time.time() if now is None else now
    if abs(now - ts_int) > REPLAY_WINDOW:
        return False
    signed = f"{msg_id}.{ts_int}.".encode() + body
    expected = base64.b64encode(hmac.new(secret, signed, hashlib.sha256).digest()).decode()
    for part in sig_header.split():
        # each entry looks like "v1,<base64>"
        if "," in part:
            _, candidate = part.split(",", 1)
            if hmac.compare_digest(candidate, expected):
                return True
    return False


def _seen(msg_id: str) -> bool:
    try:
        data = json.loads(SEEN_FILE.read_text())
    except Exception:
        data = {}
    if msg_id in data:
        return True
    data[msg_id] = time.time()
    if len(data) > 2000:
        for k in sorted(data, key=lambda k: data[k])[:1000]:
            data.pop(k, None)
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(data))
    try:
        SEEN_FILE.chmod(0o600)
    except OSError:
        pass
    return False


@bp.post("/api/email/webhook")
def resend_webhook():
    body = request.get_data()
    if not verify_signature(body, request.headers, _secret()):
        return jsonify({"ok": False, "error": "invalid signature"}), 401
    msg_id = request.headers.get("svix-id", "")
    if _seen(msg_id):
        return jsonify({"ok": True, "duplicate": True}), 200
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        return jsonify({"ok": False, "error": "bad json"}), 400
    event_type = payload.get("type", "")
    try:
        email_service.handle_event(event_type, payload)
    except Exception:
        # never leak internals to the caller
        return jsonify({"ok": False}), 500
    return jsonify({"ok": True, "type": event_type}), 200


def register_email_webhook(app):
    app.register_blueprint(bp)
