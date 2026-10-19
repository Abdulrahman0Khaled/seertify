"""Read the last verified sweep success from current and legacy reports."""
import math
from datetime import datetime


def last_success_timestamp(report):
    if not isinstance(report, dict):
        return 0
    stamp = report.get("last_success")
    if type(stamp) in (int, float) and math.isfinite(stamp) and stamp > 0:
        return stamp
    if report.get("state") in ("failed", "running") or report.get("storage_failures"):
        return 0
    if report.get("state") == "degraded" and not report.get("successful"):
        return 0
    if report.get("state") not in ("ok", "degraded") and not report.get("written"):
        return 0
    try:
        stamp = datetime.fromisoformat(report.get("completed_at") or report["ran_at"]).timestamp()
        return stamp if math.isfinite(stamp) and stamp > 0 else 0
    except (KeyError, TypeError, ValueError, OverflowError):
        return 0
