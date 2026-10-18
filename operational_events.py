"""Report a degraded feature even when its deterministic fallback succeeds."""
import re
from monitoring_catalog import feature_for
from observability import exception_frames, get_monitor


def degraded(operation, error=None, *, feature="", code="FEATURE_DEGRADED", impact="", action="", status=None):
    spec = feature_for(operation) if operation.startswith("/") else None
    return get_monitor().event("feature.degraded", source=feature or (spec.key if spec else "application"),
        code=code, status=status, problem=True, level="warning", action=action or (spec.action if spec else "راجع الحادثة وسجل الطلب؛ البديل الحالي قد يفتقد بعض البيانات."),
        impact=impact or (spec.impact if spec else "جزء من العملية المطلوبة"),
        data={"operation": operation, "exception": exception_frames(error) if error else None, "fallback_used": True})


def source_warning(value, portal, *, public=False):
    if isinstance(value, dict):
        result = {**value, "portal": portal, "code": str(value.get("code") or "SOURCE_ERROR")[:80],
                "message": str(value.get("message") or "The source is temporarily unavailable.")[:500]}
    else:
        text = str(value)[:500]
        status = re.search(r"\b([45]\d\d)\b", text)
        result = {"portal": portal, "code": "SOURCE_ERROR", "message": text}
        if status:
            result["status"] = int(status.group(1))
        elif "مفتاح" in text:
            result.update(code="SOURCE_CONFIGURATION", status=503)
    if public:
        result["message"] = "تعذّر جلب بعض الفرص حالياً. يمكنك المحاولة لاحقاً أو التواصل مع مدير المنصة للمساعدة."
    return result
