"""Independent, read-mostly checks for the running platform (no paid AI calls).

The host must be running. Web-process crashes, a stopped delivery worker and
unavailable event storage can still be reported by this separate process.
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

from app_config import load_environment
from observability import encoded, get_monitor, scrub, setting
from telegram_alerts import TelegramDeliveryError, send_alert
from alert_policy import delivery_policy, notification_batch
from market_status import last_success_timestamp


ROOT = Path(__file__).resolve().parent
SERVICES = ("ai-job-search.service", "ai-job-search-alerts.service", "keycloak.service", "cloudflared-tunnel.service")


def save_private_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as output:
            temporary = Path(output.name)
            os.fchmod(output.fileno(), 0o600)
            output.write(json.dumps(scrub(value), ensure_ascii=False, allow_nan=False))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def service_snapshot():
    result = subprocess.run(["systemctl", "show", *SERVICES, "warp-svc.service", "market-sweep.service", "market-sweep.timer",
        "-p", "Id", "-p", "ActiveState", "-p", "SubState", "-p", "NRestarts", "-p", "MainPID",
        "-p", "Result", "-p", "ExecMainStatus", "-p", "ExecMainStartTimestamp", "-p", "ExecMainExitTimestamp"],
        capture_output=True, text=True, timeout=3, check=False)
    if result.returncode != 0:
        raise OSError("Service manager is unavailable")
    entries = {}
    for block in result.stdout.strip().split("\n\n"):
        values = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if values.get("Id"):
            entries[values["Id"]] = values
    return entries


def http_probe(url, *, get=None):
    started = time.monotonic()
    try:
        with (get or requests.get)(url, timeout=(2, 3), allow_redirects=False, stream=True) as response:
            blob = bytearray()
            for chunk in response.iter_content(chunk_size=4096):
                blob.extend(chunk)
                if len(blob) > 65_536 or time.monotonic() - started > 4:
                    return False, {"reason": "response_limit"}
            data = json.loads(blob)
            ok = response.status_code == 200 and isinstance(data, dict)
            if "/health/" in url:
                ok = ok and data.get("status") == "ok"
            else:
                ok = ok and bool(data.get("issuer") and data.get("jwks_uri") and data.get("token_endpoint"))
            return ok, {"status": response.status_code, "duration_ms": round((time.monotonic() - started) * 1000)}
    except (requests.RequestException, ValueError):
        return False, {"reason": "unavailable", "duration_ms": round((time.monotonic() - started) * 1000)}


def database_probe(path, *, budget_seconds=10):
    path = Path(path)
    if not path.is_file():
        return False, {"reason": "missing"}
    started = time.monotonic()
    try:
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1) as con:
            con.set_progress_handler(lambda: int(time.monotonic() - started > budget_seconds), 10000)
            rows = con.execute("PRAGMA quick_check(1)").fetchmany(2)
            ok = rows == [("ok",)]
        return ok, {"result": "ok" if ok else "integrity_failure"}
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", None)
        if code == sqlite3.SQLITE_INTERRUPT:
            reason = "integrity_check_timeout"
        elif code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            reason = "database_busy"
        else:
            reason = "database_read_failure"
        return False, {"reason": reason}
    except OSError:
        return False, {"reason": "database_read_failure"}


def resource_snapshot(path):
    stat = os.statvfs(path)
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        name, _, amount = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            memory[name] = int(amount.split()[0])
    cores = max(1, len(os.sched_getaffinity(0)))
    return {"disk_percent": round(100 * (1 - stat.f_bavail / max(1, stat.f_blocks)), 1),
            "disk_free_bytes": stat.f_bavail * stat.f_frsize,
            "inode_percent": round(100 * (1 - stat.f_favail / max(1, stat.f_files)), 1) if stat.f_files else 0,
            "memory_percent": round(100 * (1 - memory["MemAvailable"] / max(1, memory["MemTotal"])), 1),
            "load_per_core": round(os.getloadavg()[0] / cores, 2)}


class Watchdog:
    def __init__(self, monitor=None, state_path=None, *, clock=None, direct_send=None):
        self.monitor = monitor or get_monitor()
        self.path = Path(state_path or os.environ.get("WATCHDOG_STATE_FILE", ROOT / ".runtime/watchdog/status.json"))
        self.now = clock or time.time
        self.direct_send = direct_send or send_alert
        try:
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.state, dict) or not isinstance(self.state.get("checks"), dict):
                raise ValueError()
        except (OSError, ValueError):
            self.state = {"checks": {}, "services": {}, "started": self.now()}
        self.state.setdefault("services", {})
        self.last_deep_check = 0

    def check(self, key, healthy, *, data=None, severity="error", impact, action, direct=False, after=1):
        now = self.now()
        previous = self.state["checks"].get(key, {})
        was_down = previous.get("healthy") is False
        successes = previous.get("successes", 0) + 1 if healthy else 0
        confirmed = healthy and (not was_down or successes >= setting("WATCHDOG_RECOVERY_SAMPLES", 2, 1, 5))
        failures = 0 if healthy else previous.get("failures", 0) + 1
        down = (not healthy and failures >= after) or (was_down and healthy and not confirmed)
        entry = {"healthy": not down, "checked": now, "failures": failures, "successes": successes, "severity": severity,
                 "data": scrub(data or {}), "impact": impact, "action": action,
                 "incident_id": previous.get("incident_id"), "last_alert": previous.get("last_alert", 0)}
        repeat = delivery_policy("watchdog", key, None, severity).repeat
        if down and not healthy and (not was_down or previous.get("severity", severity) != severity or now - previous.get("last_alert", 0) >= repeat):
            incident = self.monitor.event("health.failure", source="watchdog", code=key,
                level=severity, problem=True, action=action, impact=impact, notify=not direct,
                data={"operation": key, "measurements": data or {}})
            entry.update(incident_id=incident, last_alert=now)
            if direct or not incident:
                self._emergency(key, entry, severity)
        elif confirmed and was_down:
            self.state.setdefault("emergency_pending", {}).pop(key, None)
            if previous.get("incident_id"):
                self.monitor.recover(previous["incident_id"], source="watchdog", operation=key, impact=impact)
            if key in self.state.get("emergency_notified", {}):
                self._emergency(key, entry, "info", recovered=True)
        self.state["checks"][key] = entry
        return not down

    def _emergency(self, key, entry, severity, recovered=False):
        pending = self.state.setdefault("emergency_pending", {})
        pending[key] = {"source": "watchdog", "code": key, "severity": severity,
            "action": entry["action"], "impact": entry["impact"], "recovered": recovered,
            "occurred_at": self.now(), "incident_id": entry.get("incident_id"), "request_id": "watchdog"}
        self.flush_emergencies()

    def flush_emergencies(self):
        pending = self.state.setdefault("emergency_pending", {})
        if not pending:
            return
        if self.now() < self.state.get("emergency_retry_after", 0):
            return
        keys = list(pending)[:30]
        try:
            self.direct_send(notification_batch([pending[key] for key in keys]))
        except TelegramDeliveryError as error:
            self.state["emergency_retry_after"] = self.now() + max(error.wait or 0, 60)
            self.state["emergency_delivery"] = {"state": "failed", "status": error.status, "checked": self.now()}
        else:
            notified = self.state.setdefault("emergency_notified", {})
            for key in keys:
                if pending[key].get("recovered"):
                    notified.pop(key, None)
                else:
                    notified[key] = self.now()
                pending.pop(key, None)
            self.state["emergency_retry_after"] = self.now() + setting("OWNER_ALERT_URGENT_MIN_SECONDS", 60, 15, 3600)
            self.state["emergency_delivery"] = {"state": "sent", "checked": self.now()}

    def check_services(self, snapshot):
        self.check("services:inspection", True, impact="فحص الخدمات", action="تحقق من توفر systemd وصلاحية قراءة حالة الخدمات.")
        for service in SERVICES:
            value = snapshot.get(service, {})
            self.check("service:" + service, value.get("ActiveState") == "active",
                data={key: value.get(key) for key in ("ActiveState", "SubState", "Result", "NRestarts", "ExecMainStatus")},
                severity="critical", impact="الخدمة: " + service,
                action="تحقق من حالة الخدمة وسجل systemd؛ سياسة إعادة التشغيل التلقائي مفعّلة للخدمات المستمرة.",
                direct=service == "ai-job-search-alerts.service")
            previous = self.state["services"].get(service)
            restarts = int(value.get("NRestarts") or 0)
            if previous and restarts > previous.get("restarts", 0):
                self.monitor.event("service.restarted", source="watchdog", code="SERVICE_RESTARTED",
                    problem=True, level="error", impact="الخدمة: " + service,
                    action="أعادت systemd تشغيل الخدمة؛ راجع سبب الخروج أو نفاد الذاكرة قبل تكراره.",
                    data={"operation": service, "restart_delta": restarts - previous["restarts"], "result": value.get("Result")})
            self.state["services"][service] = {"restarts": restarts, "pid": value.get("MainPID")}
        if os.environ.get("PORTAL_PROXY_ENABLED", "false").lower() in ("1", "true", "yes"):
            proxy_service = snapshot.get("warp-svc.service", {})
            self.check("service:warp-svc.service", proxy_service.get("ActiveState") == "active",
                severity="warning", after=2, data={"state": proxy_service.get("ActiveState")},
                impact="اتصال المصادر التي تستخدم البروكسي المحلي",
                action="تحقق من warp-svc ووضع Local Proxy؛ لا تغيّر توجيه الخادم أو DNS العام.")
        timer = snapshot.get("market-sweep.timer", {})
        self.check("market:timer", timer.get("ActiveState") == "active", severity="error",
            impact="انتظام تحديث الفرص والأرشيف", action="فعّل مؤقت market-sweep.timer وتحقق من موعد الجولة المقبلة.")
        job = snapshot.get("market-sweep.service", {})
        self.check("market:last_exit", job.get("Result", "success") in ("success", ""),
            data={"result": job.get("Result"), "exit_status": job.get("ExecMainStatus")},
            impact="السحب المجدول", action="راجع سجل الجولة؛ قد يكون السبب مهلة المصدر أو فشل حفظ الأرشيف.")

    def check_storage_and_work(self):
        try:
            if not self.monitor.heartbeat("watchdog_storage_probe"):
                raise OSError("Operational storage is not writable")
            with self.monitor.connection() as con:
                beats = {row["component"]: dict(row) for row in con.execute("SELECT * FROM heartbeats")}
                operations = [dict(row) for row in con.execute("SELECT * FROM active_operations LIMIT 200")]
                queue = con.execute("SELECT MIN(next_attempt) oldest,COUNT(*) n FROM alert_outbox WHERE state='pending' AND next_attempt<=?", (self.now(),)).fetchone()
                failed = con.execute("SELECT COUNT(*) FROM alert_outbox WHERE state='failed' AND created>?", (self.now() - 86400,)).fetchone()[0]
            self.check("storage:observability", True, impact="السجلات والتنبيهات", action="راجع قاعدة السجلات وصلاحياتها ومساحة القرص.")
        except (OSError, sqlite3.Error):
            self.check("storage:observability", False, severity="critical", direct=True,
                impact="السجلات وطابور التنبيهات", action="قاعدة المراقبة غير متاحة؛ افحص القرص والصلاحيات والأقفال قبل أي إصلاح.")
            return
        beat = beats.get("owner_alerts")
        age = self.now() - beat["updated"] if beat else self.now() - self.state.get("started", self.now())
        self.check("delivery:heartbeat", age < 120, data={"age_seconds": round(age)}, direct=True,
            severity="critical", impact="سرعة تسليم تنبيهات المالك", action="راجع عامل ai-job-search-alerts.service؛ المراقب يعمل مستقلاً عنه.")
        oldest = self.now() - queue["oldest"] if queue["oldest"] else 0
        self.check("delivery:backlog", oldest < 300, data={"pending": queue["n"], "oldest_seconds": round(oldest)},
            impact="تأخر تنبيهات المالك", action="راجع حالة قناة الإرسال وحدود تيليجرام؛ الرسائل محفوظة في الطابور.")
        self.check("delivery:failed", failed == 0, data={"failed_last_day": failed}, severity="error",
            impact="تنبيهات تعذّر تسليمها", action="راجع سبب رفض قناة التنبيه والتوكن وحظر البوت؛ لا تغيّر المستلم تلقائياً.")
        overdue = [row for row in operations if row["deadline"] < self.now()]
        self.check("requests:stalled", not overdue, data={"count": len(overdue), "features": sorted({row["feature"] for row in overdue})},
            impact="الطلبات التي تجاوزت مهلة وظيفتها", action="راجع الرقم المرجعي والاعتماد المتعطل. لا تكرر كتابة أو توليداً مدفوعاً قد تم تنفيذه بالفعل.")
        for row in operations:
            if not Path(f"/proc/{row['pid']}").exists():
                self.monitor.event("operation.abandoned", source="watchdog", code="OPERATION_ABANDONED", problem=True,
                    request_id=row["id"], impact="الطلب الجاري وقت توقف العملية", action="تحقق من النتيجة المحفوظة قبل إعادة العملية؛ قد تبقى تكلفة المزود محجوزة.",
                    data={"operation": row["operation"], "feature": row["feature"]})
                with self.monitor.connection() as con:
                    con.execute("DELETE FROM active_operations WHERE id=?", (row["id"],))
        sweep = beats.get("market_sweep")
        report = {}
        if sweep:
            try:
                report = json.loads(sweep["data"])
                if not isinstance(report, dict):
                    raise ValueError()
                self.check("market:heartbeat_format", True, impact="متابعة جولة السحب", action="راجع سلامة سجل تقدم الجولة.")
            except (ValueError, TypeError):
                report = {}
                self.check("market:heartbeat_format", False, impact="متابعة جولة السحب", action="راجع سلامة سجل تقدم الجولة.")
            stamp = last_success_timestamp(report)
        else:
            stamp = 0
        # A new heartbeat must not hide the previous completed round, including
        # during the first run after introducing heartbeat monitoring.
        if not stamp:
            try:
                saved = json.loads((ROOT / "runtime/market_sweep_last.json").read_text())
                stamp = last_success_timestamp(saved)
                if not sweep and isinstance(saved, dict):
                    report = saved
            except (OSError, ValueError, KeyError):
                stamp = 0
        max_age = setting("WATCHDOG_SWEEP_MAX_AGE_HOURS", 30, 2, 168) * 3600
        self.check("market:freshness", bool(stamp) and self.now() - stamp < max_age,
            data={"last_success": stamp, "max_age_hours": max_age / 3600},
            impact="حداثة الفرص والتوصيات", action="تحقق من نجاح الجولة اليومية؛ وجود وظائف قديمة في الأرشيف لا يعني أن السحب ما زال يعمل.")
        if report.get("state") == "running" and sweep:
            self.check("market:progress", self.now() - sweep["updated"] < 300,
                impact="جولة سحب الفرص", action="الجولة لا تحرز تقدماً؛ راجع المصدر الجاري ومهلة الخدمة.")
        elif report.get("state"):
            self.check("market:progress", report["state"] != "failed", impact="جولة سحب الفرص",
                action="راجع فشل الجولة أو التخزين؛ لا تعتبر الجولة ناجحة إذا فشلت جميع مصادرها.")

    def cycle(self):
        try:
            self.check_services(service_snapshot())
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            self.check("services:inspection", False, impact="فحص الخدمات", action="تحقق من توفر systemd وصلاحية قراءة حالة الخدمات.", data={"type": type(error).__name__})
        base = os.environ.get("WATCHDOG_APP_URL", "http://127.0.0.1:" + os.environ.get("PORT", "5000")).rstrip("/")
        for name in ("live", "ready"):
            ok, detail = http_probe(base + "/health/" + name)
            self.check("http:" + name, ok, data=detail, severity="critical", after=2,
                impact="استجابة تطبيق الويب" if name == "live" else "استعداد التخزين والسجلات",
                action="افحص عملية التطبيق إذا غاب رد الحيوية؛ افحص التخزين عند فشل الاستعداد. لا تعِد تشغيل الخدمة مراراً بسبب قرص ممتلئ.")
        identity = os.environ.get("KEYCLOAK_URL", "http://127.0.0.1:8080").rstrip("/") + "/realms/" + quote(os.environ.get("KEYCLOAK_REALM", "ai-job-search"), safe="") + "/.well-known/openid-configuration"
        ok, detail = http_probe(identity)
        self.check("identity:discovery", ok, data=detail, after=2, impact="الدخول وتجديد الجلسات", action="راجع خدمة Keycloak والاتصال واسم realm؛ لا تُلغِ التحقق من الهوية.")
        try:
            values = resource_snapshot(ROOT)
            self.check("resources:inspection", True, impact="فحص موارد السيرفر", action="راجع قراءة /proc ومسار التخزين.")
            self.state["resources"] = values
            for name, threshold, after in (("disk_percent", 90, 1), ("inode_percent", 95, 1), ("memory_percent", 92, 2), ("load_per_core", 2, 6)):
                self.check("resources:" + name, values[name] < threshold, data={"value": values[name], "threshold": threshold},
                    severity="critical" if name == "disk_percent" and values[name] >= 97 else "warning", after=after,
                    impact="قدرة السيرفر على معالجة الطلبات والحفظ", action="راجع مصدر استهلاك المورد؛ لا تحذف بيانات المستخدمين أو تعِد تشغيل الخدمات جماعياً تلقائياً.")
            self.check("resources:disk_free", values["disk_free_bytes"] > 256 * 1024 * 1024,
                severity="critical", data={"free_bytes": values["disk_free_bytes"]}, impact="الرفع والكتابة وقواعد البيانات",
                action="المساحة الحرة شديدة الانخفاض؛ حرر سجلات أو وسّع التخزين بعد مراجعتها. لا تحذف السير أو قواعد البيانات تلقائياً.")
        except (OSError, ValueError, KeyError):
            self.check("resources:inspection", False, impact="فحص موارد السيرفر", action="راجع قراءة /proc ومسار التخزين.")
        try:
            self.check_storage_and_work()
            self.check("storage:inspection", True, impact="فحص التخزين والمهام", action="راجع السجلات والأقفال وسلامة سجلات متابعة المهام.")
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.check("storage:inspection", False, severity="critical", direct=True,
                impact="فحص التخزين والمهام", action="راجع السجلات والأقفال وسلامة سجلات متابعة المهام.")
        if self.now() - self.last_deep_check >= 300:
            self.check("dependencies:search_cli", bool(shutil.which("bun")) and all(
                (ROOT / ".agents/skills" / (name + "-search") / "cli/src/cli.ts").is_file()
                for name in ("freehire", "linkedin", "jobindex", "jobnet", "jobdanmark", "jobbank")),
                impact="سحب الفرص عبر أدوات البحث", action="تحقق من تثبيت Bun وملفات بوابات البحث؛ لا تعطل بقية وظائف المنصة.")
            assets = ("horizon-platform.js", "horizon-platform.css", "utilities.css", "owner-monitoring.js", "platform-diagnostics.js")
            self.check("dependencies:assets", all((ROOT / "static/ui" / name).is_file() for name in assets),
                impact="الواجهة ولوحة المراقبة", action="راجع ملفات إصدار الواجهة والأصول المحلية.")
            provider = os.environ.get("AI_PROVIDER", "").strip().lower()
            if provider not in ("gemini", "openrouter"):
                try:
                    provider = json.loads((ROOT / ".runtime/ai_provider.json").read_text()).get("provider")
                except (OSError, ValueError):
                    provider = "gemini" if os.environ.get("GEMINI_API_KEY") else "openrouter"
            try:
                from ai_service import AIConfig
                config = AIConfig.from_env(provider=provider)
                configured = bool(config.api_key)
            except Exception:
                configured = False
            self.check("configuration:ai", configured, impact="وظائف الذكاء الاصطناعي",
                action="راجع إعدادات المزود والمفتاح وحدود الميزانية. هذا الفحص لا يرسل طلباً مدفوعاً للنموذج.")
            for name, path in (("archive", Path(os.environ.get("JOB_ARCHIVE_DB", ROOT / "job_archive.sqlite3"))), ("market", Path(os.environ.get("MARKET_DB", ROOT / ".runtime/market_corpus.sqlite3"))),
                               ("career", Path(os.environ.get("CAREER_INTELLIGENCE_DB", ROOT / ".runtime/career_intelligence.sqlite3"))), ("events", self.monitor.path)):
                ok, detail = database_probe(path)
                delayed = detail.get("reason") in {"integrity_check_timeout", "database_busy"}
                self.check("database:" + name, ok, data=detail, severity="warning" if delayed else "critical", impact="بيانات المكوّن: " + name,
                    action=("لم يكتمل فحص SQLite ضمن المهلة أو بسبب قفل؛ راجع الحمل وأعد الفحص. هذه النتيجة لا تثبت تلف البيانات."
                            if delayed else "فحص SQLite للقراءة فقط لم ينجح؛ راجع القرص والقفل والنسخ الاحتياطية. لا تنفذ إصلاحاً متلفاً تلقائياً."))
            public_url = os.environ.get("WATCHDOG_PUBLIC_URL", "").strip().rstrip("/")
            if not public_url:
                try:
                    with (ROOT / "tunnel.log").open("rb") as tunnel:
                        tunnel.seek(max(0, (ROOT / "tunnel.log").stat().st_size - 65536))
                        urls = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", tunnel.read().decode("utf-8", errors="replace"))
                        public_url = urls[-1] if urls else ""
                except OSError:
                    pass
            if public_url and urlsplit(public_url).scheme == "https" and not urlsplit(public_url).username:
                ok, detail = http_probe(public_url + "/health/live")
                self.check("http:public", ok, data=detail, after=2, impact="وصول المستخدمين عبر النفق العام",
                    action="تحقق من عنوان النفق وCloudflare وDNS؛ قد يعمل التطبيق محلياً مع تعطل الوصول العام.")
            self.last_deep_check = self.now()
        self.check("watchdog:cycle", True, impact="تنفيذ فحص المراقبة", action="راجع سجل خدمة المراقب.")
        self.flush_emergencies()
        self.state["updated"] = self.now()
        self.monitor.heartbeat("system_watchdog", {"checks": len(self.state["checks"])})
        try:
            save_private_json(self.path, self.state)
            if "watchdog:state_write" in self.state["checks"]:
                self.check("watchdog:state_write", True, impact="حفظ حالة المراقب", action="افحص مساحة القرص وصلاحيات مجلد المراقبة.")
        except OSError:
            self.check("watchdog:state_write", False, direct=True, severity="critical",
                impact="حفظ حالة المراقب", action="افحص مساحة القرص وصلاحيات مجلد المراقبة.")
        return self.state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    load_environment(ROOT / ".env")
    watchdog = Watchdog()
    watchdog.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (watchdog.path.parent / "watchdog.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("The watchdog is already running")
        while True:
            started = time.monotonic()
            try:
                watchdog.cycle()
            except Exception as error:
                watchdog.check("watchdog:cycle", False, severity="critical", direct=True,
                    data={"type": type(error).__name__}, impact="تنفيذ فحص المراقبة",
                    action="توقف جزء من فحص المراقبة؛ راجع سجل خدمة المراقب.")
            if args.once:
                print(json.dumps({"checks": len(watchdog.state["checks"]), "failed": sum(not c["healthy"] for c in watchdog.state["checks"].values())}))
                return
            time.sleep(max(1, setting("WATCHDOG_INTERVAL_SECONDS", 15, 5, 60) - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
