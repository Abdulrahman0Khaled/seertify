"""Fail-closed admission using reviewed account-specific free-use evidence.

This validates an operator-reviewed authorization artifact; it does not turn
public free-tier marketing or a delayed billing report into account evidence.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import stat

SERVICES = frozenset({"document_ocr", "document_extraction", "document_properties",
                      "vision_image", "vision_ocr", "language", "translation", "speech"})


def _utc(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Timezone required")
    return result.astimezone(timezone.utc)


def decision(service, period, used, units=1, *, path=None, now=None):
    denied = {"allowed": False, "reason": "account_evidence_missing"}
    try:
        now = now or datetime.now(timezone.utc)
        if (service not in SERVICES or period != now.strftime("%Y-%m")
                or type(used) is not int or used < 0 or type(units) is not int or units <= 0):
            return {**denied, "reason": "invalid_usage"}
        path = Path(path or os.environ.get("OCI_FREE_EVIDENCE_FILE",
                    str(Path(__file__).resolve().parent / "oracle-free-evidence.json")))
        if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
            return {**denied, "reason": "unsafe_evidence_file"}
        if path.stat().st_size > 1_000_000:
            return denied
        data = json.loads(path.read_text())
        if (data.get("version") != 1 or data.get("region") != "me-jeddah-1"
                or data.get("period") != period or data.get("scope") != "tenancy"):
            return {**denied, "reason": "evidence_scope_mismatch"}
        reviewed = _utc(data["reviewed_at"])
        expires = _utc(data["expires_at"])
        if not reviewed <= now < expires or (expires-reviewed).total_seconds() > 86400:
            return {**denied, "reason": "account_evidence_expired"}
        entry = data["services"][service]
        if (entry.get("shared_usage_bounded") is not True
                or entry.get("exclusive_guard_admission") is not True
                or not re.fullmatch(r"B[0-9]{5,}", entry.get("sku", ""))
                or not entry.get("billing_unit")):
            return {**denied, "reason": "shared_usage_unverified"}
        for source_name in ("account_rate_card", "shared_usage_bound"):
            source = entry[source_name]
            evidence = Path(source["path"])
            if (not evidence.is_absolute() or evidence.is_symlink()
                    or not evidence.is_file() or evidence.stat().st_size > 10_000_000):
                return denied
            if hashlib.sha256(evidence.read_bytes()).hexdigest() != source["sha256"]:
                return {**denied, "reason": "evidence_integrity_failed"}
        free, baseline, shared = (entry["free_units"], entry["guard_used_at_review"],
                                  entry["shared_used_upper_bound"])
        if (any(type(n) is not int or n < 0 for n in (free, baseline, shared))
                or free == 0 or used < baseline):
            return {**denied, "reason": "baseline_unverified"}
        bound = shared + (used-baseline) + units
        if bound > free * 9 // 10:
            return {**denied, "reason": "shared_free_allowance_exhausted"}
        return {"allowed": True, "reason": "reviewed_account_evidence",
                "projected_shared_upper_bound": bound, "safe_limit": free*9//10}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return denied
