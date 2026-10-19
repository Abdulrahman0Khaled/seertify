"""Report a degraded feature even when its deterministic fallback succeeds."""
import re
from monitoring_catalog import feature_for
from observability import exception_frames, get_monitor


SOURCE_CODES = {401: "SOURCE_UNAUTHORIZED", 402: "SOURCE_USAGE_LIMIT", 403: "SOURCE_FORBIDDEN",
                404: "SOURCE_NOT_FOUND", 408: "SOURCE_TIMEOUT", 429: "SOURCE_RATE_LIMITED",
                503: "SOURCE_UNAVAILABLE", 504: "SOURCE_TIMEOUT"}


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
    if result["code"] == "SOURCE_ERROR":
        result["code"] = SOURCE_CODES.get(result.get("status"), "SOURCE_ERROR")
    if result["code"] == "SOURCE_PROXY_UNAVAILABLE":
        result["action"] = "تحقق من warp-svc والبروكسي المحلي؛ استعادة الاتصال لا تتطلب تغيير توجيه الخادم أو DNS."
    elif result["code"] == "SOURCE_FORBIDDEN":
        result["action"] = "المصدر يرفض الجلب المباشر أو يعرض تحققاً أمنياً؛ لا تعتبر صفحة التحقق نتائج وظائف."
    elif result["code"] in ("SOURCE_RESPONSE_INVALID", "SOURCE_SCHEMA_CHANGED"):
        result["action"] = "تحقق من تغير بنية صفحات المصدر أو واجهة البحث العامة؛ لا تسجل الرد غير المقروء كبحث فارغ ناجح."
    if public:
        result["message"] = "تعذّر جلب بعض الفرص حالياً. يمكنك المحاولة لاحقاً أو التواصل مع مدير المنصة للمساعدة."
        result.pop("action", None)
    return result
