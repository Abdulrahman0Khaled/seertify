"""Private operational events, incident inbox, delivery outbox and circuit state.

No model is involved in recovery decisions. Data is bounded and scrubbed before
either persistence destination; failed monitoring must not break application work.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path


request_id_context = contextvars.ContextVar("monitor_request_id", default="")
user_id_context = contextvars.ContextVar("monitor_user_id", default="")
PRIVATE_KEY = re.compile(
    r"password|passwd|secret|token|authorization|cookie|api.?key|credential|"
    r"email|phone|address|full.?name|^name$|birth|raw.?text|cv.?text|reasoning|"
    r"system.?prompt|system_instruction", re.I)
PRIVATE_TEXT = re.compile(
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"\b(?:Bearer\s+\S+|(?:sk-|AIzaSy)[A-Za-z0-9_-]{8,})|"
    r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+|"
    r"\b(?:bot)?\d{6,}:[A-Za-z0-9_-]{25,}|"
    r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)", re.I)
ASSIGNED_SECRET = re.compile(
    r"\b(password|secret|api[_ -]?key|(?:access[_ -]?|refresh[_ -]?|id[_ -]?)?token|authorization|cookie)\s*[:=]\s*[^\s,;]+", re.I)


def setting(name, default, lower, upper):
    try:
        value = int(os.environ.get(name, default))
        return max(lower, min(upper, value))
    except (TypeError, ValueError):
        return default


def scrub(value, *, depth=0, _secrets=None):
    """Bounded best-effort PII removal, including known deployment secrets."""
    # Build one per-root-call snapshot rather than scanning the process
    # environment again for every nested string in a telemetry event.
    if _secrets is None:
        _secrets = sorted((secret for key, secret in os.environ.items()
                           if re.search(r"KEY|SECRET|PASSWORD|PASS$|TOKEN|WEBHOOK", key, re.I)
                           and len(secret) >= 4), key=len, reverse=True)
    if depth > 7:
        return "[depth limit]"
    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:60]:
            key = str(key)[:100]
            counter = key in {"prompt_tokens", "completion_tokens", "total_tokens", "tokens"} and type(item) is int
            result[key] = "[redacted]" if PRIVATE_KEY.search(key) and not counter else scrub(item, depth=depth + 1, _secrets=_secrets)
        if len(value) > 60:
            result["_truncated"] = True
        return result
    if isinstance(value, (list, tuple)):
        items = [scrub(item, depth=depth + 1, _secrets=_secrets) for item in value[:30]]
        return items + (["[truncated]"] if len(value) > 30 else [])
    if isinstance(value, str):
        text = value[:6000]
        # Literal values also catch nonstandard key formats from SDK exceptions.
        for secret in _secrets:
            text = text.replace(secret, "[redacted]")
        text = ASSIGNED_SECRET.sub("[redacted]", text)
        text = PRIVATE_TEXT.sub("[redacted]", text)
        # Never retain URL credentials, query strings or fragments in messages.
        text = re.sub(r"(https?://)[^\s/]+@", r"\1[redacted]@", text)
        text = re.sub(r"((?:https?://|/)[^\s?#]+)[?#][^\s]*", r"\1?[redacted]", text)
        return text + (" [truncated]" if len(value) > 6000 else "")
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return f"[{type(value).__name__}]"


def encoded(value):
    data = scrub(value)
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, default=str)
    if len(text.encode("utf-8")) > 48_000:
        return json.dumps({"truncated": True, "preview": text[:6000]}, ensure_ascii=False)
    return text


def exception_frames(error):
    # Frame locations aid debugging without retaining exception messages, source
    # lines (which may contain literals), local variables or exception arguments.
    return {"type": type(error).__name__, "frames": [
        {"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
        for frame in traceback.extract_tb(error.__traceback__)[-16:]]}


POLICIES = {
    400: ("bad_request", "warning", "راجع بنية الطلب والحقول المطلوبة؛ لا تكرر الطلب نفسه تلقائياً."),
    401: ("unauthorized", "error", "تحقق من صلاحية بيانات الاعتماد. جدّد جلسة المستخدم أو حدّث مفتاح المزود عبر إعدادات الخادم."),
    402: ("payment_required", "error", "راجع رصيد المزود والفوترة وحدود الإنفاق."),
    403: ("forbidden", "error", "راجع الصلاحيات وقيود المفتاح أو النموذج؛ لا تحاول تجاوزها."),
    404: ("not_found", "warning", "تحقق من المسار واسم النموذج وتوفر المورد."),
    405: ("method_not_allowed", "warning", "راجع طريقة HTTP المطلوبة لهذا المسار."),
    408: ("request_timeout", "warning", "انتهت مهلة الطلب؛ تحقق من الشبكة قبل المحاولة مجدداً. قد يكون الطلب مدفوع التكلفة."),
    409: ("conflict", "warning", "حدّث حالة المورد قبل تكرار التعديل لتجنب التعارض."),
    413: ("payload_too_large", "warning", "قلّل حجم الملف أو سياق النموذج مع الحفاظ على الأدلة المهمة."),
    415: ("unsupported_media", "warning", "راجع نوع المحتوى وصيغة الملف المسموح بها."),
    422: ("validation", "warning", "صحّح البيانات أو مخرجات النموذج قبل إعادة التنفيذ."),
    429: ("rate_limited", "warning", "احترم Retry-After وقلّل التزامن. تُعاد المحاولة ضمن حدود الوقت والميزانية."),
    500: ("internal_error", "error", "راجع موقع الاستثناء وسجل الطلب؛ لا تكرر العمليات ذات الآثار الجانبية تلقائياً."),
    502: ("bad_gateway", "error", "تحقق من صحة استجابة الخدمة الخارجية وحالتها."),
    503: ("unavailable", "error", "الخدمة غير متاحة مؤقتاً؛ استخدم انتظاراً محدوداً وقاطع الدائرة للحالات المتكررة."),
    504: ("gateway_timeout", "error", "تحقق من مهلة البوابة والمزود. لا تكرر توليداً قد تم تنفيذه واحتسابه."),
}


def policy(status=None, code=""):
    aliases = {"not_configured": 503, "configuration": 503, "budget": 429,
               "busy": 409, "input_limit": 413, "invalid_input": 400,
               "invalid_response": 502, "network": 504, "circuit_open": 503,
               "service_unavailable": 503}
    status = status or aliases.get(code, 500)
    category, severity, action = POLICIES.get(status, (
        "client_error" if 400 <= status < 500 else "upstream_error", "warning" if status < 500 else "error",
        "راجع تفاصيل الحادثة وسجل الطلب لتحديد الإجراء المناسب."))
    specific = {
        "configuration": ("configuration", "error", "راجع إعدادات المزود والتبعيات المطلوبة على الخادم قبل إعادة التشغيل."),
        "not_configured": ("configuration", "error", "أضف مفتاح المزود المختار إلى أسرار الخادم ثم تحقق من تفعيل الخدمة."),
        "budget": ("budget", "warning", "توقف عن الطلبات المدفوعة حتى تجدد الميزانية اليومية، أو عدّل السقف من إعدادات الخادم. الأدوات المحلية متاحة."),
        "busy": ("in_progress", "warning", "انتظر اكتمال الطلب الجاري بدلاً من بدء توليد مكرر."),
        "circuit_open": ("circuit_open", "warning", "المزود متوقف مؤقتاً لحماية الخدمة؛ راجع حادثة المزود الأصلية وانتظر انتهاء فترة التوقف."),
        "invalid_response": ("invalid_response", "error", "رُفضت مخرجات غير صالحة ولم تُحفظ؛ راجع توافق النموذج مع المخطط وحدود المخرجات."),
        "upstream_limit": ("delivery_limit", "warning", "راجع حجم استجابة النموذج ومهلة استقبالها. لا تكرر طلباً قد تم احتساب تكلفته تلقائياً."),
    }
    if code in specific:
        category, severity, action = specific[code]
    return {"category": category, "severity": severity, "action": action, "status": status}


def public_message(language="ar", status=None):
    messages = {
        400: ("لم نتمكن من قبول بعض البيانات. يرجى مراجعة ما أدخلته، وإذا احتجت مساعدة تواصل مع مدير المنصة وشاركه الرقم المرجعي.",
              "Please review the information you entered. If you need help, contact the platform administrator and share the reference number."),
        401: ("تعذّر تأكيد تسجيل دخولك. يرجى تسجيل الدخول مجدداً، وإذا استمرت المشكلة تواصل مع مدير المنصة وشاركه الرقم المرجعي.",
              "Please sign in again. If the issue continues, contact the platform administrator and share the reference number."),
        403: ("هذه الخطوة غير متاحة لحسابك حالياً. تواصل مع مدير المنصة لمساعدتك وشاركه الرقم المرجعي.",
              "This action is currently unavailable for your account. Please contact the platform administrator and share the reference number."),
        404: ("تعذّر العثور على العنصر المطلوب. يمكنك العودة والمحاولة مجدداً، أو التواصل مع مدير المنصة ومشاركة الرقم المرجعي.",
              "We couldn't find the requested item. Please try again or contact the platform administrator and share the reference number."),
        413: ("حجم المحتوى أكبر مما يمكننا استقباله حالياً. جرّب محتوى أصغر، أو تواصل مع مدير المنصة وشاركه الرقم المرجعي لمساعدتك.",
              "This content is larger than we can accept right now. Please try something smaller or contact the platform administrator with the reference number."),
        429: ("الخدمة مشغولة الآن. يرجى الانتظار قليلاً ثم المحاولة، وإذا استمرت المشكلة تواصل مع مدير المنصة وشاركه الرقم المرجعي.",
              "We're busy right now. Please wait a little and try again. If the issue continues, contact the platform administrator with the reference number."),
    }
    if status in messages:
        return messages[status][1 if str(language).lower().startswith("en") else 0]
    if str(language).lower().startswith("en"):
        return "We couldn't complete your request right now. Please try again shortly. If the issue continues, contact the platform administrator and share the reference number."
    return "عذراً، تعذّر إكمال طلبك حالياً. يُرجى المحاولة بعد قليل، وإذا استمرت المشكلة تواصل مع مدير المنصة وشاركه الرقم المرجعي لمساعدتك."


def retry_after(value, now=None):
    """Parse both Retry-After forms. Large values are respected, never shortened."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(str(value))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            seconds = date.timestamp() - (time.time() if now is None else now)
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def external_alert_settings():
    """Public delivery state only; never expose credentials or recipient IDs."""
    channel = os.environ.get("OWNER_ALERT_CHANNEL", "").strip().lower()
    if not channel:
        channel = "telegram" if os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() else "webhook"
    if channel == "telegram":
        configured = bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and
                          re.fullmatch(r"-?\d+", os.environ.get("TELEGRAM_OWNER_CHAT_ID", "").strip()))
    elif channel == "webhook":
        configured = bool(os.environ.get("OWNER_ALERT_WEBHOOK_URL", "").strip())
    else:
        configured = False
    return {"channel": channel, "configured": configured}


class Monitor:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("OBSERVABILITY_DB", Path(__file__).resolve().parent / ".runtime/observability/events.sqlite3"))
        self.retention_days = setting("OBSERVABILITY_RETENTION_DAYS", 14, 1, 365)
        self.max_events = setting("OBSERVABILITY_MAX_EVENTS", 50_000, 100, 1_000_000)
        self._ready = False
        self._lock = threading.RLock()
        self._last_cleanup = 0
        self._file_handler = None

    @contextmanager
    def connection(self):
        with self._lock:
            if not self._ready:
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.path.parent.chmod(0o700)
            con = sqlite3.connect(self.path, timeout=2)
            try:
                con.row_factory = sqlite3.Row
                con.execute("PRAGMA foreign_keys=ON")
                if not self._ready:
                    self.path.chmod(0o600)
                    con.execute("PRAGMA journal_mode=WAL")
                    con.executescript("""
                        CREATE TABLE IF NOT EXISTS incidents (
                            id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
                            source TEXT, code TEXT, status INTEGER, severity TEXT,
                            action TEXT, state TEXT NOT NULL DEFAULT 'open',
                            occurrences INTEGER NOT NULL, first_seen REAL, last_seen REAL,
                            request_id TEXT, last_alert REAL NOT NULL DEFAULT 0);
                        CREATE TABLE IF NOT EXISTS events (
                            id INTEGER PRIMARY KEY, created REAL, request_id TEXT,
                            user_id TEXT, kind TEXT, source TEXT, level TEXT,
                            status INTEGER, incident_id TEXT, data TEXT);
                        CREATE INDEX IF NOT EXISTS events_trace ON events(request_id, id);
                        CREATE INDEX IF NOT EXISTS events_incident ON events(incident_id, id);
                        CREATE TABLE IF NOT EXISTS alert_outbox (
                            id INTEGER PRIMARY KEY, incident_id TEXT REFERENCES incidents(id) ON DELETE CASCADE,
                            payload TEXT, state TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0,
                            next_attempt REAL, lease_until REAL DEFAULT 0, created REAL);
                        CREATE TABLE IF NOT EXISTS circuits (
                            scope TEXT PRIMARY KEY, failures INTEGER, open_until REAL,
                            last_status INTEGER);
                        CREATE TABLE IF NOT EXISTS heartbeats (
                            component TEXT PRIMARY KEY, updated REAL NOT NULL, data TEXT);
                        CREATE TABLE IF NOT EXISTS active_operations (
                            id TEXT PRIMARY KEY, pid INTEGER, started REAL, deadline REAL,
                            feature TEXT, operation TEXT, user_id TEXT);
                        CREATE TABLE IF NOT EXISTS alert_causes (
                            key TEXT PRIMARY KEY, last_queued REAL, severity TEXT);
                        CREATE TABLE IF NOT EXISTS notification_channels (
                            scope TEXT PRIMARY KEY, lease_until REAL DEFAULT 0,
                            last_urgent REAL DEFAULT 0, last_digest REAL DEFAULT 0);
                    """)
                    self._ready = True
                with con:
                    yield con
            finally:
                con.close()

    def _fallback(self):
        # Deliberately avoid logging here: the root handler uses this monitor.
        sys.stderr.write("Operational event storage unavailable; check disk space and permissions.\n")

    def event(self, kind, *, source="application", level="info", status=None,
              data=None, code="", problem=False, request_id=None, user_id=None,
              action="", impact="", notify=True):
        now = time.time()
        trace_id = request_id or request_id_context.get() or uuid.uuid4().hex
        user_id = scrub(str(user_id if user_id is not None else user_id_context.get())[:128])
        code = scrub(str(code))[:100]
        source = scrub(str(source))[:160]
        incident_id = None
        details = policy(status, code) if problem else None
        if details and action:
            details["action"] = scrub(action)
        impact = scrub(impact)
        safe_data = encoded(data or {})
        stored = False
        try:
            with self.connection() as con:
                con.execute("BEGIN IMMEDIATE")
                if problem:
                    level = details["severity"] if level == "info" else level
                    # Group by operation and cause, never by user or exception text.
                    operation = (data or {}).get("operation", "") if isinstance(data, dict) else ""
                    digest = hashlib.sha256(f"{source}|{code}|{status}|{operation}".encode()).hexdigest()
                    row = con.execute("SELECT * FROM incidents WHERE fingerprint=?", (digest,)).fetchone()
                    incident_id = row["id"] if row else uuid.uuid4().hex
                    escalated = row is not None and {"info": 0, "warning": 1, "error": 2, "critical": 3}.get(level, 1) > {"info": 0, "warning": 1, "error": 2, "critical": 3}.get(row["severity"], 1)
                    con.execute("""INSERT INTO incidents
                        (id,fingerprint,source,code,status,severity,action,occurrences,first_seen,last_seen,request_id)
                        VALUES (?,?,?,?,?,?,?,1,?,?,?) ON CONFLICT(fingerprint) DO UPDATE SET
                        occurrences=occurrences+1,last_seen=excluded.last_seen,request_id=excluded.request_id,
                        severity=excluded.severity,action=excluded.action,
                        state=CASE WHEN incidents.state='acknowledged' AND ?=0
                            THEN 'acknowledged' ELSE 'open' END""",
                        (incident_id, digest, source, code or details["category"], status, level,
                         details["action"], now, now, trace_id, int(escalated)))
                    from alert_policy import delivery_policy
                    plan = delivery_policy(source, code or details["category"], status, level, operation)
                    pending = con.execute("SELECT id,attempts,lease_until FROM alert_outbox WHERE incident_id=? AND state='pending' ORDER BY id DESC LIMIT 1", (incident_id,)).fetchone()
                    cause = con.execute("SELECT * FROM alert_causes WHERE key=?", (plan.group,)).fetchone()
                    group_pending = con.execute("SELECT 1 FROM alert_outbox WHERE state='pending' AND json_valid(payload) AND json_extract(payload,'$.group_key')=? LIMIT 1", (plan.group,)).fetchone()
                    raised_cause = cause and {"info": 0, "warning": 1, "error": 2, "critical": 3}.get(level, 1) > {"info": 0, "warning": 1, "error": 2, "critical": 3}.get(cause["severity"], 1)
                    due = not cause or group_pending or escalated or raised_cause or now - cause["last_queued"] >= plan.repeat
                    # Acknowledging pauses reminders; events and measurements continue.
                    acknowledged = row and row["state"] == "acknowledged" and not escalated
                    if notify and plan.mode != "local" and due and not acknowledged:
                        payload = encoded({"incident_id": incident_id, "request_id": trace_id,
                            "occurred_at": now,
                            "source": source, "code": code or details["category"], "status": status,
                            "severity": level, "action": details["action"],
                            "impact": impact,
                            "notification_mode": plan.mode, "group_key": plan.group,
                            "occurrences": row["occurrences"] + 1 if row else 1})
                        if pending:
                            if pending["lease_until"] <= now and pending["attempts"] == 0:
                                con.execute("UPDATE alert_outbox SET payload=?,next_attempt=MIN(next_attempt,?) WHERE id=?", (payload, now + plan.delay, pending["id"]))
                        else:
                            con.execute("INSERT INTO alert_outbox(incident_id,payload,next_attempt,created) VALUES (?,?,?,?)",
                                        (incident_id, payload, now + plan.delay, now))
                            con.execute("INSERT OR REPLACE INTO alert_causes VALUES (?,?,?)", (plan.group, now, level))
                            con.execute("UPDATE incidents SET last_alert=? WHERE id=?", (now, incident_id))
                con.execute("INSERT INTO events(created,request_id,user_id,kind,source,level,status,incident_id,data) VALUES (?,?,?,?,?,?,?,?,?)",
                            (now, trace_id, str(user_id or "")[:128], kind, source, level, status, incident_id, safe_data))
                if now - self._last_cleanup > 60:
                    cutoff = now - self.retention_days * 86400
                    con.execute("DELETE FROM events WHERE created<?", (cutoff,))
                    con.execute("DELETE FROM events WHERE id < COALESCE((SELECT id FROM events ORDER BY id DESC LIMIT 1 OFFSET ?),0)", (self.max_events - 1,))
                    con.execute("DELETE FROM incidents WHERE last_seen<?", (cutoff,))
                    con.execute("DELETE FROM alert_outbox WHERE created<?", (cutoff,))
                    self._last_cleanup = now
            stored = True
            self._write_line({"created": datetime.fromtimestamp(now, timezone.utc).isoformat(),
                "request_id": trace_id, "user_id": user_id, "kind": kind, "source": source,
                "level": level, "status": status, "incident_id": incident_id, "data": json.loads(safe_data)})
        except (OSError, sqlite3.Error, ValueError):
            self._fallback()
        return incident_id if stored else None

    def heartbeat(self, component, data=None):
        try:
            with self.connection() as con:
                con.execute("INSERT OR REPLACE INTO heartbeats VALUES (?,?,?)",
                            (component, time.time(), encoded(data or {})))
            return True
        except (OSError, sqlite3.Error):
            self._fallback()
            return False

    def operation_started(self, trace_id, feature, operation, seconds):
        try:
            with self.connection() as con:
                now = time.time()
                con.execute("INSERT OR REPLACE INTO active_operations VALUES (?,?,?,?,?,?,?)",
                    (trace_id, os.getpid(), now, now + seconds, feature, operation, user_id_context.get()))
        except (OSError, sqlite3.Error):
            self._fallback()

    def operation_finished(self, trace_id):
        try:
            with self.connection() as con:
                con.execute("DELETE FROM active_operations WHERE id=?", (trace_id,))
        except (OSError, sqlite3.Error):
            self._fallback()

    def recover(self, incident_id, *, source, operation, impact=""):
        """A real observed recovery closes one incident and queues one notice."""
        try:
            with self.connection() as con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
                if not row or row["state"] == "resolved":
                    return
                con.execute("UPDATE incidents SET state='resolved' WHERE id=?", (incident_id,))
                notified = con.execute("SELECT 1 FROM alert_outbox WHERE incident_id=? AND state='sent' LIMIT 1", (incident_id,)).fetchone()
                con.execute("UPDATE alert_outbox SET state='superseded',lease_until=0 WHERE incident_id=? AND state='pending' AND lease_until<=?", (incident_id, time.time()))
                if not notified:
                    return
                payload = encoded({"incident_id": incident_id, "request_id": row["request_id"],
                    "occurred_at": time.time(), "source": source, "code": row["code"],
                    "severity": "info", "recovered": True, "impact": impact, "notification_mode": "digest",
                    "group_key": source + ":" + row["code"] + ":recovery",
                    "action": "تم التحقق من عودة الخدمة إلى حالتها السليمة.", "occurrences": row["occurrences"]})
                con.execute("INSERT INTO alert_outbox(incident_id,payload,next_attempt,created) VALUES (?,?,?,?)",
                            (incident_id, payload, time.time() + setting("OWNER_ALERT_RECOVERY_DELAY_SECONDS", 60, 0, 3600), time.time()))
            self.event("incident.recovered", source=source, data={"operation": operation, "incident_id": incident_id})
        except (OSError, sqlite3.Error):
            self._fallback()

    def _write_line(self, value):
        with self._lock:
            if self._file_handler is None:
                path = self.path.parent / "events.jsonl"
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                os.close(descriptor)
                self._file_handler = RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5, encoding="utf-8", delay=True)
            record = logging.LogRecord("operational", logging.INFO, "", 0, encoded(value), (), None)
            self._file_handler.emit(record)
            # RotatingFileHandler creates new files according to umask.
            Path(self._file_handler.baseFilename).chmod(0o600)

    def incidents(self, *, state="", limit=50):
        with self.connection() as con:
            rows = con.execute("SELECT * FROM incidents WHERE (?='' OR state=?) ORDER BY last_seen DESC LIMIT ?",
                               (state, state, max(1, min(100, limit)))).fetchall()
            counts = {row["state"]: row["n"] for row in con.execute("SELECT state,COUNT(*) n FROM incidents GROUP BY state")}
            delivery = {row["state"]: row["n"] for row in con.execute("SELECT state,COUNT(*) n FROM alert_outbox GROUP BY state")}
        settings = external_alert_settings()
        return {"incidents": [dict(row) for row in rows], "counts": counts,
                "delivery": delivery, "external_alerts_configured": settings["configured"],
                "external_alert_channel": settings["channel"],
                "retention_days": self.retention_days}

    def events(self, *, trace_id="", incident_id="", limit=100, before=None):
        with self.connection() as con:
            rows = con.execute("""SELECT * FROM events WHERE (?='' OR request_id=?)
                AND (?='' OR incident_id=?) AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT ?""",
                (trace_id, trace_id, incident_id, incident_id, before, before, max(1, min(200, limit)))).fetchall()
        return [{**dict(row), "data": json.loads(row["data"])} for row in rows]

    def set_state(self, incident_id, state):
        with self.connection() as con:
            return con.execute("UPDATE incidents SET state=? WHERE id=?", (state, incident_id)).rowcount > 0

    def admit(self, scope, lease_seconds=180):
        """One shared half-open probe after cooldown, across web workers."""
        try:
            now = time.time()
            with self.connection() as con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute("SELECT * FROM circuits WHERE scope=?", (scope,)).fetchone()
                # A rejected payload does not mean the shared provider is down.
                # Release pauses written by older versions for these statuses.
                if row and row["last_status"] in (400, 413, 422):
                    con.execute("DELETE FROM circuits WHERE scope=?", (scope,))
                    return 0
                if row and row["open_until"] > now:
                    return math.ceil(row["open_until"] - now)
                if row and row["open_until"]:
                    con.execute("UPDATE circuits SET open_until=? WHERE scope=?", (now + lease_seconds, scope))
            return 0
        except (OSError, sqlite3.Error):
            self._fallback()
            return 0

    def provider_failed(self, scope, status, wait=None):
        if status in (400, 413, 422):
            return
        try:
            with self.connection() as con:
                con.execute("BEGIN IMMEDIATE")
                row = con.execute("SELECT failures FROM circuits WHERE scope=?", (scope,)).fetchone()
                failures = (row[0] if row else 0) + 1
                if status in (401, 402, 403, 404):
                    cooldown = 300
                elif status == 429:
                    cooldown = max(1, wait if wait is not None else 30)
                else:
                    cooldown = 30 if failures >= 3 else 0
                con.execute("INSERT OR REPLACE INTO circuits VALUES (?,?,?,?)",
                    (scope, failures, time.time() + cooldown if cooldown else 0, status))
        except (OSError, sqlite3.Error):
            self._fallback()

    def provider_succeeded(self, scope):
        try:
            with self.connection() as con:
                con.execute("DELETE FROM circuits WHERE scope=?", (scope,))
        except (OSError, sqlite3.Error):
            self._fallback()


_monitors = {}
_monitor_lock = threading.Lock()


def get_monitor():
    path = os.environ.get("OBSERVABILITY_DB", str(Path(__file__).resolve().parent / ".runtime/observability/events.sqlite3"))
    with _monitor_lock:
        if path not in _monitors:
            _monitors[path] = Monitor(path)
        return _monitors[path]


class OperationalLogHandler(logging.Handler):
    """Capture Python application logs without recursively logging storage errors."""
    _active = threading.local()

    def emit(self, record):
        if getattr(self._active, "busy", False):
            return
        self._active.busy = True
        try:
            data = {"operation": record.funcName, "message": record.getMessage(),
                    "logger": record.name, "file": Path(record.pathname).name, "line": record.lineno}
            if record.exc_info and record.exc_info[1]:
                data["exception"] = exception_frames(record.exc_info[1])
            get_monitor().event("python.log", source=record.name, level=record.levelname.lower(),
                code="logged_exception" if record.exc_info else ("logged_warning" if record.levelno < logging.ERROR else "logged_error"),
                problem=record.levelno >= logging.WARNING, data=data)
        except Exception:
            sys.stderr.write("Operational log capture failed.\n")
        finally:
            self._active.busy = False


def install_logging():
    root = logging.getLogger()
    if not any(isinstance(handler, OperationalLogHandler) for handler in root.handlers):
        root.addHandler(OperationalLogHandler())
    if root.level > logging.INFO:
        root.setLevel(logging.INFO)
