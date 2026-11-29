"""Bounded PDF-to-structured-data provider transports for Resume Studio.

This module only prepares provider requests and decodes their responses. It
does not log, store, fetch, or upload document bytes to a file service.
"""
from __future__ import annotations

import base64
import json
import math
import re
from typing import Any


MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_OUTPUT_TOKENS = 8_000


def _validated_pdf(pdf_bytes: bytes) -> bytes:
    if not isinstance(pdf_bytes, bytes):
        raise _ai_error("invalid_input", "PDF input must be bytes")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise _ai_error("invalid_input", "PDF signature is invalid")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise _ai_error("upstream_payload", "PDF exceeds the 5 MB processing limit", status=413)
    return pdf_bytes


def _output_limit(config: Any, output_limit: int) -> int:
    if type(output_limit) is not int or not 1 <= output_limit <= MAX_OUTPUT_TOKENS:
        raise _ai_error("invalid_input", "Output token limit is invalid")
    configured = getattr(config, "max_output_tokens", output_limit)
    if type(configured) is int and configured > 0:
        return min(output_limit, configured)
    return output_limit


def _ai_error(code: str, message: str, *, status: int | None = None):
    from ai_service import AIError

    return AIError(code, message, status=status)


def openrouter_document_payload(config, system, prompt, schema, pdf_bytes, output_limit) -> dict:
    """Build a chat-completions payload using only native PDF model support.

    The explicit `native` parser engine prevents OpenRouter from silently
    substituting its separately billed OCR engine.
    """
    pdf_bytes = _validated_pdf(pdf_bytes)
    output_limit = _output_limit(config, output_limit)
    if not isinstance(system, str) or not isinstance(prompt, str) or not isinstance(schema, dict):
        raise _ai_error("invalid_input", "Document extraction request is invalid")

    encoded = base64.b64encode(pdf_bytes).decode("ascii")
    return {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "file", "file": {
                    "filename": "resume.pdf",
                    "file_data": f"data:application/pdf;base64,{encoded}",
                }},
                {"type": "text", "text": prompt},
            ]},
        ],
        "temperature": 0,
        "max_tokens": output_limit,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "resume_extraction",
                "strict": True,
                "schema": schema,
            },
        },
        "provider": {
            "require_parameters": True,
            "sort": "price",
            "allow_fallbacks": False,
            "data_collection": "deny",
            "max_price": {
                "prompt": config.prompt_price_per_million,
                "completion": config.completion_price_per_million,
                "request": 0,
            },
        },
        "plugins": [{"id": "file-parser", "pdf": {"engine": "native"}}],
    }


def _provider_exception(exc: Exception):
    """Map SDK HTTP status fields without exposing provider exception text."""
    from ai_service import AIError, provider_error
    if isinstance(exc, AIError):
        return exc

    response = getattr(exc, "response", None) or getattr(exc, "raw_response", None)
    candidates = (
        getattr(exc, "code", None), getattr(exc, "status_code", None),
        getattr(response, "status_code", None),
    )
    status = next((int(value) for value in candidates
                   if type(value) is int or (isinstance(value, str) and re.fullmatch(r"[45]\d\d", value))), None)
    if status is not None:
        headers = getattr(exc, "headers", None) or getattr(response, "headers", None)
        return provider_error(status, headers)
    if "timeout" in type(exc).__name__.lower():
        return AIError("network", "AI request timed out", status=504)
    return AIError("upstream_unavailable", "AI provider could not complete the request")


def _usage_or_none(interaction, config):
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return None
    prompt_tokens = getattr(usage, "total_input_tokens", None)
    output_tokens = getattr(usage, "total_output_tokens", None)
    thought_tokens = getattr(usage, "total_thought_tokens", 0)
    if (type(prompt_tokens) is not int or prompt_tokens <= 0
            or type(output_tokens) is not int or output_tokens < 0
            or (thought_tokens is not None and (type(thought_tokens) is not int or thought_tokens < 0))):
        return None
    thought_tokens = thought_tokens or 0
    prompt_rate = getattr(config, "prompt_price_per_million", None)
    output_rate = getattr(config, "completion_price_per_million", None)
    if (type(prompt_rate) not in (int, float) or not math.isfinite(prompt_rate) or prompt_rate < 0
            or type(output_rate) not in (int, float) or not math.isfinite(output_rate) or output_rate < 0):
        return None
    completion_tokens = output_tokens + thought_tokens
    estimated_cost = (prompt_tokens * prompt_rate + completion_tokens * output_rate) / 1_000_000
    return {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
            "cost": estimated_cost, "cost_is_estimate": True}


def gemini_document_call(config, system, prompt, schema, pdf_bytes, output_limit):
    """Send one inline PDF extraction call through the installed Gemini SDK.

    Returns `(parsed_json_object, usage_or_none)`. Usage cost is an estimate
    using the application's configured maximum token rates, not provider
    billing data.
    """
    pdf_bytes = _validated_pdf(pdf_bytes)
    output_limit = _output_limit(config, output_limit)
    if not isinstance(system, str) or not isinstance(prompt, str) or not isinstance(schema, dict):
        raise _ai_error("invalid_input", "Document extraction request is invalid")

    try:
        from google import genai
    except ImportError:
        raise _ai_error("configuration", "AI provider dependency is unavailable") from None

    try:
        client = genai.Client(api_key=config.api_key, http_options={
            "timeout": int(config.timeout_seconds * 1000),
            "retry_options": {"attempts": 1},
        })
        with client:
            interactions = client.interactions
            transport_config = getattr(interactions, "sdk_configuration", None)
            if transport_config is None or not hasattr(transport_config, "retry_config"):
                raise _ai_error("configuration", "OCR provider retry controls are unavailable")
            transport_config.retry_config = None
            interaction = interactions.create(
                model=config.model,
                input=[
                    {"type": "document", "data": base64.b64encode(pdf_bytes).decode("ascii"),
                     "mime_type": "application/pdf"},
                    {"type": "text", "text": prompt},
                ],
                system_instruction=system,
                response_format={"type": "text", "mime_type": "application/json", "schema": schema},
                generation_config={"temperature": 0, "max_output_tokens": output_limit,
                                   "thinking_level": "low", "thinking_summaries": "none"},
                store=False,
            )
    except Exception as exc:
        mapped = _provider_exception(exc)
        raise mapped from None

    status = getattr(interaction, "status", None)
    status = getattr(status, "value", status)
    normalized_status = str(status).casefold()
    if normalized_status == "incomplete":
        raise _ai_error("invalid_response", "AI provider returned an incomplete document response")
    if normalized_status != "completed":
        errors = getattr(interaction, "errors", None) or []
        for error in errors:
            candidate = getattr(error, "code", None)
            if type(candidate) is int and 400 <= candidate <= 599:
                from ai_service import provider_error
                raise provider_error(candidate) from None
        raise _ai_error("upstream_unavailable", "AI provider did not finish the document request")

    raw = getattr(interaction, "output_text", None)
    if not isinstance(raw, str) or not raw.strip():
        raise _ai_error("invalid_response", "AI provider returned an empty response")
    if len(raw.encode("utf-8")) > getattr(config, "max_response_bytes", 2_000_000):
        raise _ai_error("upstream_limit", "AI response exceeded its delivery limits")
    try:
        data = json.loads(raw, parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("invalid constant")))
    except (ValueError, UnicodeError):
        raise _ai_error("invalid_response", "AI provider returned an unreadable response") from None
    if not isinstance(data, dict):
        raise _ai_error("invalid_response", "AI provider returned an invalid document response")
    return data, _usage_or_none(interaction, config)
