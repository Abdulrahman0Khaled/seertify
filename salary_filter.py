"""Salary preferences with explicit currency and period; unknowns stay visible."""
import math
import re

_PERIODS = {"month": "month", "monthly": "month", "شهري": "month",
            "year": "year", "yearly": "year", "annual": "year", "annually": "year", "سنوي": "year",
            "week": "week", "weekly": "week", "hour": "hour", "hourly": "hour", "day": "day", "daily": "day"}
_FACTORS = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


def normalize_salary(value):
    if value is None or value == "":
        return None
    if not isinstance(value, dict):
        value = {"amount": value, "currency": "SAR", "period": "month"}
    amount = value.get("amount")
    if isinstance(amount, bool):
        raise ValueError("Salary amount must be a nonnegative number")
    try:
        amount = float(amount)
    except (TypeError, ValueError) as exc:
        raise ValueError("Salary amount must be a nonnegative number") from exc
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("Salary amount must be a nonnegative number")
    currency = str(value.get("currency") or "").upper().strip()
    period = _PERIODS.get(str(value.get("period") or "").lower().strip())
    if not re.fullmatch(r"[A-Z]{3}", currency) or not period:
        raise ValueError("Salary requires a three-letter currency and a supported period")
    return {"amount": amount, "currency": currency, "period": period}


def salary_value(job):
    value = job.get("salary")
    if isinstance(value, dict):
        value = dict(value)
        value["amount"] = value.get("max", value.get("amount", value.get("min")))
    else:
        amount = job.get("salary_max", job.get("salary_min"))
        currency, period = job.get("salary_currency"), job.get("salary_period")
        if isinstance(value, str):
            numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", value)
            amount = max(float(n.replace(",", "")) for n in numbers) if numbers else amount
            cur = re.search(r"\b[A-Z]{3}\b", value)
            currency = currency or (cur.group() if cur else None)
            for alias, canonical in _PERIODS.items():
                if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", value.lower()):
                    period = period or canonical
                    break
        elif isinstance(value, (int, float)):
            amount = value
        value = {"amount": amount, "currency": currency, "period": period}
    try:
        return normalize_salary(value)
    except ValueError:
        return None


def salary_matches(job, minimum):
    actual = salary_value(job)
    if not actual or not minimum or actual["currency"] != minimum["currency"]:
        return True
    return actual["amount"] * _FACTORS[actual["period"]] >= minimum["amount"] * _FACTORS[minimum["period"]]
