"""Diagnostic capture for explicitly authorized, synthetic-only acceptance.

No network operations here. Do not use to log real candidate conversations.
"""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from ai_service import _gemini_error_diagnostic, redact_text


def capture_rejection(directory, request, response, secrets=()):
    """Append one sanitized record; preserve earlier failures and omit headers."""
    if response.status_code < 400:
        return None
    response.read()
    try:
        remote = response.json().get("error", {})
        message = remote.get("message", "") if isinstance(remote, dict) else ""
        message = str(message)
    except (ValueError, AttributeError):
        message = "Non-JSON provider rejection"
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[redacted]")
    message = redact_text(message, limit=1500)
    try:
        body = json.loads(request.content)
    except (ValueError, TypeError):
        body = {}
    # Only structural metadata and limits. Never retain prompt values or keys.
    shape = {"body_keys": sorted(body),
             "input_utf8_bytes": len(str(body.get("input", "")).encode()),
             "system_utf8_bytes": len(str(body.get("system_instruction", "")).encode()),
             "body_sha256": hashlib.sha256(request.content).hexdigest(),
             "schema_sha256": hashlib.sha256(json.dumps(body.get("response_format", {}).get("schema", {}), sort_keys=True).encode()).hexdigest()}
    config = body.get("generation_config", {})
    shape["generation_config"] = {key: value for key, value in config.items()
        if key in {"temperature", "max_output_tokens"} and type(value) in (int, float)}
    if config.get("thinking_level") in {"low", "medium", "high"}:
        shape["generation_config"]["thinking_level"] = config["thinking_level"]
    for key in ("store", "background"):
        if type(body.get(key)) is bool:
            shape[key] = body[key]
    model = body.get("model")
    if isinstance(model, str) and re.fullmatch(r"gemini-[A-Za-z0-9_.-]{1,100}", model):
        shape["model"] = model
    record = {"synthetic_only": True, "captured_utc": datetime.now(timezone.utc).isoformat(),
              "status": response.status_code, "path": request.url.path,
              "message": message, "provider_error": _gemini_error_diagnostic(response), "request_shape": shape}
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ("provider-rejection-" + uuid.uuid4().hex + ".json")
    with target.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    target.chmod(0o600)
    return target
