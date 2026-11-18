"""Flask request tracing and the owner's private operations API."""
import time
import uuid
import json
import os
import tempfile
import threading
from pathlib import Path

from flask import g, jsonify, request
from werkzeug.exceptions import HTTPException

from observability import (
    exception_frames, get_monitor, install_logging, public_message,
    request_id_context, user_id_context,
)
from monitoring_catalog import feature_for

_HEAVY_SLOTS = threading.BoundedSemaphore(12)


def observe_user(user):
    if user:
        g.observability_user = user
        user_id_context.set(str(user.get("id") or ""))


def is_owner(user, owner_email):
    return bool(user and user.get("is_admin") and
                str(user.get("email") or "").strip().casefold() == owner_email.strip().casefold())


def _request_body():
    # Never buffer an upload, binary stream, or a potentially huge request just
    # for diagnostics. Flask still enforces its normal request-size limit.
    if request.path.startswith("/api/auth/") or request.path in {"/api/signup", "/api/client-error"}:
        return {"omitted": "authentication body"}
    if request.path.startswith("/api/resumes"):
        return {"omitted": "private resume data", "content_type": request.mimetype,
                "bytes": request.content_length}
    if request.is_json and request.content_length is not None and request.content_length <= 48_000:
        return request.get_json(silent=True)
    return {"content_type": request.mimetype, "bytes": request.content_length,
            "omitted": "upload, large, streaming or non-JSON body"}


def _response_body(response):
    if request.path.startswith("/api/admin/observability"):
        return {"omitted": "diagnostic API response (avoid recursive log copies)"}
    if response.is_streamed or response.direct_passthrough:
        return {"omitted": "stream or file", "content_type": response.mimetype}
    if request.path.startswith("/api/resumes"):
        metadata = {"omitted": "private resume data", "content_type": response.mimetype,
                    "bytes": response.calculate_content_length()}
        if response.is_json and (response.calculate_content_length() or 0) <= 48_000:
            value = response.get_json(silent=True)
            if isinstance(value, dict):
                metadata.update({"code": value.get("code", ""), "error": bool(value.get("error"))})
        return metadata
    if response.is_json and response.calculate_content_length() <= 48_000:
        return response.get_json(silent=True)
    return {"omitted": "large or non-JSON response", "content_type": response.mimetype,
            "bytes": response.calculate_content_length()}


def install(app, *, owner_email, login_required, storage_directory=None):
    install_logging()

    def owner():
        return is_owner(getattr(g, "observability_user", None), owner_email())

    @app.before_request
    def start_trace():
        g.monitor_started = time.monotonic()
        g.monitor_request_id = uuid.uuid4().hex
        g.monitor_context_tokens = (request_id_context.set(g.monitor_request_id), user_id_context.set(""))
        g.monitor_health_probe = request.path.startswith("/health/")
        if g.monitor_health_probe:
            return
        spec = feature_for(request.path)
        g.monitor_feature = spec
        if not request.path.startswith("/static/"):
            get_monitor().operation_started(g.monitor_request_id, spec.key if spec else "unknown",
                str(request.url_rule or "unmatched_route"), spec.seconds if spec else 30)
        if spec and spec.seconds >= 100 and request.method == "POST":
            if not _HEAVY_SLOTS.acquire(blocking=False):
                return jsonify({"error": public_message(), "code": "PLATFORM_BUSY"}), 429
            g.monitor_slot = True
        g.monitor_input = _request_body()
        if not request.path.startswith("/static/"):
            get_monitor().event("http.request", source="http", data={
                "operation": str(request.url_rule or "unmatched_route"), "path": request.path[:300], "method": request.method,
                "query": request.args.to_dict(flat=False), "input": g.monitor_input})

    @app.errorhandler(Exception)
    def unexpected(error):
        from ai_service import AIError
        status = error.code if isinstance(error, HTTPException) else 500
        # More specific CV/tracker/size handlers remain registered normally.
        g.monitor_exception = exception_frames(error)
        if isinstance(error, AIError):
            status = error.status or 503
            g.monitor_exception["diagnostic"] = str(error)
        code = error.code if isinstance(error, AIError) else f"HTTP_{status}"
        payload = {"error": public_message(request.headers.get("Accept-Language", "ar"), status), "code": code}
        if isinstance(error, HTTPException):
            response = error.get_response()
            response.set_data(app.json.dumps(payload))
            response.mimetype = "application/json"
            return response
        return jsonify(payload), status

    @app.after_request
    def finish_trace(response):
        trace_id = getattr(g, "monitor_request_id", uuid.uuid4().hex)
        response.headers["X-Request-ID"] = trace_id
        if getattr(g, "monitor_health_probe", False):
            response.headers["Cache-Control"] = "no-store"
            return response
        if request.path.startswith("/api/admin/observability"):
            response.headers["Cache-Control"] = "no-store"
        if request.path.startswith("/static/") and response.status_code < 400:
            return response
        body = _response_body(response)
        incident = None
        failed_result = isinstance(body, dict) and (
            body.get("ok") is False or body.get("success") is False or bool(body.get("error")))
        if response.status_code >= 400 or failed_result:
            incident = body.get("incident_id") if isinstance(body, dict) else None
            incident = incident or get_monitor().event("http.error" if response.status_code >= 400 else "application.failure",
                source="http", status=response.status_code if response.status_code >= 400 else None,
                code=str(body.get("code", ""))[:100] if isinstance(body, dict) else "",
                problem=True, data={"operation": str(request.url_rule or "unmatched_route"), "path": request.path[:300],
                    "method": request.method, "output": body,
                    "exception": getattr(g, "monitor_exception", None)},
                action=(g.monitor_feature.action if getattr(g, "monitor_feature", None) else ""),
                impact=(g.monitor_feature.impact if getattr(g, "monitor_feature", None) else "الطلب المعني"))
            # Keep existing machine-readable fields and business validation data.
            # Provider diagnostics and stack traces belong in the owner inbox.
            if response.is_json:
                payload = response.get_json(silent=True)
                if isinstance(payload, dict):
                    payload = dict(payload)
                    if not owner():
                        safe_client_codes = {
                            "INVALID_TRACKER", "INVALID_TRACKER_STATUS", "INVALID_IDEMPOTENCY_KEY",
                            "IDEMPOTENCY_KEY_REUSED", "TRACKER_CHANGED", "TRACKER_NOT_FOUND",
                            "UNSUPPORTED_FORMAT", "TYPE_MISMATCH", "OCR_PDF_REQUIRED",
                            "REVISION_CONFLICT", "VERSION_CONFLICT", "DRAFT_CONFLICT",
                            "INVALID_REQUEST", "CROSS_SITE_REQUEST", "OCR_CHOICE_REQUIRED",
                            "INVALID_SEARCH_OPTIONS",
                        }
                        client_detail_is_safe = (400 <= response.status_code < 500 and
                                                 str(payload.get("code", "")) in safe_client_codes)
                        # Client validation and concurrency errors already contain
                        # actionable, domain-safe copy. Mask only operational and
                        # authentication failures; never expose internal diagnostics.
                        if (response.status_code >= 500 or response.status_code in (401, 403, 429)
                                or getattr(g, "monitor_exception", None)
                                or (failed_result and response.status_code < 400)
                                or (400 <= response.status_code < 500 and not client_detail_is_safe)):
                            payload["error"] = public_message(request.headers.get("Accept-Language", "ar"), response.status_code)
                            if "message" in payload:
                                payload["message"] = payload["error"]
                        for key in ("details", "detail", "traceback", "exception", "stack"):
                            payload.pop(key, None)
                    payload["request_id"] = trace_id
                    if incident:
                        payload["incident_id"] = incident
                    response.set_data(app.json.dumps(payload))
            elif request.path.startswith("/api/"):
                response.set_data(app.json.dumps({"error": public_message(), "request_id": trace_id,
                                                 "incident_id": incident}))
                response.mimetype = "application/json"
        get_monitor().event("http.response", source="http", status=response.status_code, data={
            "operation": str(request.url_rule or "unmatched_route"), "method": request.method,
            "duration_ms": round((time.monotonic() - getattr(g, "monitor_started", time.monotonic())) * 1000, 2),
            "input": getattr(g, "monitor_input", None), "output": body})
        return response

    @app.teardown_request
    def reset_trace(_error):
        tokens = getattr(g, "monitor_context_tokens", None)
        if tokens:
            if not getattr(g, "monitor_health_probe", False):
                get_monitor().operation_finished(getattr(g, "monitor_request_id", ""))
            if getattr(g, "monitor_slot", False):
                _HEAVY_SLOTS.release()
                g.monitor_slot = False
            request_id_context.reset(tokens[0])
            user_id_context.reset(tokens[1])
            g.monitor_context_tokens = None

    def denied():
        return jsonify({"error": public_message(), "code": "OWNER_REQUIRED"}), 403

    @app.get("/health/live")
    def liveness():
        return jsonify({"status": "ok"})

    @app.get("/health/ready")
    def readiness():
        directory = Path(storage_directory() if storage_directory else Path(__file__).resolve().parent / ".runtime/health")
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=directory) as probe:
                probe.write(b"ready")
                probe.flush()
                os.fsync(probe.fileno())
            with get_monitor().connection() as con:
                con.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            if not get_monitor().heartbeat("web_readiness"):
                raise OSError("Operational storage is not writable")
        except Exception:
            return jsonify({"status": "unavailable"}), 503
        return jsonify({"status": "ok"})

    @app.get("/api/admin/observability/health")
    @login_required
    def operational_health(user):
        if not is_owner(user, owner_email()):
            return denied()
        path = Path(os.environ.get("WATCHDOG_STATE_FILE", str(Path(__file__).resolve().parent / ".runtime/watchdog/status.json")))
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            snapshot = {"updated": 0, "checks": {}}
        return jsonify({"snapshot": snapshot, "stale": time.time() - snapshot.get("updated", 0) > 60})

    @app.post("/api/client-error")
    @login_required
    def client_error(user):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("code") not in ("CLIENT_SCRIPT_ERROR", "CLIENT_PROMISE_ERROR", "CLIENT_NETWORK_ERROR"):
            return jsonify({"error": public_message(), "code": "INVALID_DIAGNOSTIC"}), 400
        get_monitor().event("client.error", source="browser", code=data["code"], problem=True,
            level="warning", impact="واجهة المستخدم المعني", action="راجع ملف الواجهة والإصدار؛ تحقق من اتصال المستخدم وتوفر التطبيق.",
            data={"operation": "browser_runtime", "type": str(data.get("type", ""))[:60],
                  "asset": str(data.get("asset", ""))[:200], "line": str(data.get("line", ""))[:12]})
        return jsonify({"accepted": True}), 202

    @app.post("/api/admin/observability/delivery/retry")
    @login_required
    def retry_delivery(user):
        if not is_owner(user, owner_email()):
            return denied()
        with get_monitor().connection() as con:
            count = con.execute("UPDATE alert_outbox SET state='pending',attempts=0,next_attempt=?,lease_until=0 WHERE state='failed'",
                                (time.time(),)).rowcount
        get_monitor().event("delivery.retried", source="owner", data={"operation": "retry_delivery", "count": count})
        return jsonify({"ok": True, "requeued": count})

    @app.get("/api/admin/observability/incidents")
    @login_required
    def list_incidents(user):
        if not is_owner(user, owner_email()):
            return denied()
        state = request.args.get("state", "")
        if state not in ("", "open", "acknowledged", "resolved"):
            return jsonify({"error": "Invalid incident state"}), 400
        return jsonify(get_monitor().incidents(state=state))

    @app.get("/api/admin/observability/events")
    @login_required
    def list_events(user):
        if not is_owner(user, owner_email()):
            return denied()
        before = request.args.get("before", type=int)
        if before is not None and before < 1:
            return jsonify({"error": "Invalid event cursor"}), 400
        rows = get_monitor().events(trace_id=request.args.get("request_id", "")[:128],
            incident_id=request.args.get("incident_id", "")[:128], before=before)
        return jsonify({"events": rows, "next_before": rows[-1]["id"] if rows else None})

    @app.patch("/api/admin/observability/incidents/<incident_id>")
    @login_required
    def update_incident(incident_id, user):
        if not is_owner(user, owner_email()):
            return denied()
        payload = request.get_json(silent=True)
        state = payload.get("state") if isinstance(payload, dict) else None
        if state not in ("open", "acknowledged", "resolved"):
            return jsonify({"error": "Invalid incident state"}), 400
        if not get_monitor().set_state(incident_id, state):
            return jsonify({"error": "Incident not found"}), 404
        get_monitor().event("incident.updated", source="owner", data={
            "operation": "incident_state", "incident_id": incident_id, "state": state})
        return jsonify({"ok": True, "state": state})
