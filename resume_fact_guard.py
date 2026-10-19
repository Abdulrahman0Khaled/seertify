"""Deterministic, bounded fact review helpers for resume data and rewrites.

These checks can identify source alignment and suspicious changes. They cannot
establish that a source is true or that two sentences mean the same thing.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict


_MAX_FIELDS = 150
_MAX_ISSUES = 200
_NUM = re.compile(r"(?<!\w)([0-9٠-٩۰-۹]+(?:[.,٫][0-9٠-٩۰-۹]+)?)\s*(%|٪|x\b|users?\b|clients?\b|projects?\b|years?\b|سنوات|سنة|مستخدم(?:ين)?|عميل|مشروع)?", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19|20)[0-9٠-٩۰-۹]{2}(?!\d)")
_NEGATION = re.compile(r"\b(?:no|not|never|without|lack(?:s|ing)?|don't|do not|does not|did not|لم|لا|ليس|بدون|غير)\b", re.I)
_IN_PROGRESS = re.compile(r"\b(?:in progress|preparing|pursuing|studying|candidate|working toward|not yet earned)\b|(?:قيد التقدم|قيد التحضير|قيد الدراسة|أستعد|لم أحصل|جارٍ التحضير)", re.I)
_DEGREES = re.compile(r"\b(?:ph\.?d\.?|doctorate|master(?:'s)?|mba|bachelor(?:'s)?|associate(?:'s)?|degree|diploma)\b|(?:دكتوراه|ماجستير|بكالوريوس|دبلوم)", re.I)
_CREDENTIALS = re.compile(r"\b(?:PMP|CPA|CFA|CISSP|AWS Certified\s+[\w -]+|Google Certified\s+[\w -]+|Microsoft Certified\s+[\w -]+)\b", re.I)
_CLAIM_LEVEL = re.compile(r"\b(?:senior|principal|chief|executive|expert|advanced|fluent|native|certified|proficient|خبير|متقدم|طليق|قيادي|مدير|أول|معتمد|متمكن)\b", re.I)
_EXPERIENCE = re.compile(r"\b(?:\d{1,2}|[٠-٩۰-۹]{1,2})\s*\+?\s*(?:years?|yrs?|سنوات|سنة)\s+(?:of\s+)?experience\b|(?:خبرة\s+(?:لا تقل عن\s+)?\d{1,2}\s*(?:سنوات|سنة))", re.I)


def _norm(value):
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    text = text.replace("٪", "%")
    return " ".join(text.casefold().split())


def _document(document):
    if hasattr(document, "model_dump"):
        return document.model_dump(mode="python")
    return document if isinstance(document, dict) else {}


def _phrase_in_text(phrase, text):
    """Find a normalized phrase with Unicode word boundaries."""
    return bool(phrase and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.UNICODE))


def _iter_review_fields(doc):
    basics = doc.get("basics") if isinstance(doc.get("basics"), dict) else {}
    if basics.get("name"):
        yield "basics.name", basics["name"], "identity"
    for i, item in enumerate(doc.get("work", []) if isinstance(doc.get("work"), list) else []):
        if not isinstance(item, dict):
            continue
        for key, category in (("name", "work_employer"), ("position", "work_title"), ("startDate", "date"), ("endDate", "date")):
            if item.get(key):
                yield f"work.{i}.{key}", item[key], category
    for i, item in enumerate(doc.get("education", []) if isinstance(doc.get("education"), list) else []):
        if not isinstance(item, dict):
            continue
        for key, category in (("studyType", "education_degree"), ("institution", "education_institution"), ("startDate", "date"), ("endDate", "date")):
            if item.get(key):
                yield f"education.{i}.{key}", item[key], category
    for i, item in enumerate(doc.get("certificates", []) if isinstance(doc.get("certificates"), list) else []):
        if not isinstance(item, dict):
            continue
        for key, category in (("name", "certificate_name"), ("issuer", "certificate_issuer"), ("date", "date"), ("expiryDate", "date")):
            if item.get(key):
                yield f"certificates.{i}.{key}", item[key], category
    for key in ("experience_years", "years_experience", "total_experience_years"):
        if doc.get(key) not in (None, ""):
            yield key, doc[key], "experience"
        if basics.get(key) not in (None, ""):
            yield f"basics.{key}", basics[key], "experience"
    # Experience duration can also be stated in the summary; expose only the
    # containing field path, never copy the potentially sensitive text.
    if basics.get("summary") and _EXPERIENCE.search(str(basics["summary"])):
        yield "basics.summary", basics["summary"], "experience"


def review_professional_facts(document, source_texts=()):
    """Review selected facts for source alignment, conflicts, and date issues.

    ``source_texts`` must be server-controlled persisted source text. A match
    means only that the value occurs there; it never means that it is true.
    """
    doc = _document(document)
    if isinstance(source_texts, str):
        source_texts = (source_texts,)
    sources = [normalized for s in source_texts if isinstance(s, str)
               if (normalized := _norm(s))][:40]
    evidence = doc.get("evidence", []) if isinstance(doc.get("evidence"), list) else []
    by_path = defaultdict(list)
    for entry in evidence[:1000]:
        if isinstance(entry, dict) and isinstance(entry.get("field_path"), str):
            by_path[entry["field_path"]].append(entry)
    fields, issues = [], []
    issue_count = 0

    def add_issue(code, path):
        nonlocal issue_count
        issue_count += 1
        if len(issues) < _MAX_ISSUES:
            issues.append({"code": code, "field_path": path})

    field_count = 0
    for path, value, category in _iter_review_fields(doc):
        field_count += 1
        normalized = _norm(value)
        matching_sources = any(_phrase_in_text(normalized, src) for src in sources)
        records = by_path.get(path, [])
        evidence_values = {_norm(e.get("original_text")) for e in records if e.get("original_text")}
        conflict = len(evidence_values) > 1 or any(e.get("status") == "conflicting" for e in records)
        current_records = [e for e in records if e.get("original_text") and _norm(e.get("original_text")) == normalized]
        exact_current = bool(current_records)
        confirmed = any(e.get("status") == "verified" for e in current_records)
        status = "conflicting" if conflict else "user_confirmed" if confirmed else "source_supported" if matching_sources else "human_review_required"
        if len(fields) < _MAX_FIELDS:
            fields.append({"field_path": path, "category": category, "status": status,
                           "source_aligned": bool(matching_sources), "evidence_current": bool(exact_current),
                           "factual_truth_verified": False})
        if conflict:
            add_issue("conflicting_evidence", path)
        elif not records:
            add_issue("missing_evidence", path)
        elif not exact_current:
            add_issue("stale_evidence", path)
        if normalized and not matching_sources and sources:
            add_issue("not_found_in_sources", path)
        if category in {"education_degree", "certificate_name"} and records and _IN_PROGRESS.search(normalized) and any(e.get("status") == "verified" for e in records):
            add_issue("credential_qualification_needs_review", path)

    # Reuse the canonical date parser lazily to avoid a module import cycle.
    try:
        from resume_intelligence import _date_issues, _date_key
        for x in _date_issues(doc):
            add_issue(x["code"], x["field_path"])
        certs = doc.get("certificates", []) if isinstance(doc.get("certificates"), list) else []
        for i, cert in enumerate(certs[:80]):
            if not isinstance(cert, dict):
                continue
            for key in ("date", "expiryDate"):
                value = cert.get(key, "")
                if value and _date_key(value) is None:
                    add_issue("malformed_date", f"certificates.{i}.{key}")
            awarded, expiry = _date_key(cert.get("date", "")), _date_key(cert.get("expiryDate", ""))
            if isinstance(awarded, tuple) and isinstance(expiry, tuple) and expiry < awarded:
                add_issue("end_before_start", f"certificates.{i}.expiryDate")
    except (ImportError, TypeError, AttributeError):
        pass
    fields_truncated = field_count > _MAX_FIELDS
    issues_truncated = issue_count > _MAX_ISSUES
    return {"fields": fields, "issues": issues, "field_count": field_count, "issue_count": issue_count,
            "fields_returned": len(fields), "issues_returned": len(issues),
            "truncation": {"fields": fields_truncated, "issues": issues_truncated},
            "factual_truth_verified": False, "source_alignment_is_not_truth": True,
            "requires_human_review": bool(field_count or issue_count)}


def professional_fact_blockers(document):
    """Return bounded, safe blockers for verification gates.

    The result scans the full canonical collection limits and is independent of
    the shorter human-facing review report. It identifies structural problems;
    it does not establish whether any resume statement is true.
    """
    doc = _document(document)
    date_doc = {"language": doc.get("language", "en")}
    collection_limits = {"work": 80, "education": 50, "projects": 80, "certificates": 80}
    for collection, limit in collection_limits.items():
        values = doc.get(collection, [])
        date_doc[collection] = [item for item in values[:limit] if isinstance(item, dict)] if isinstance(values, list) else []
    blockers = []
    seen = set()

    def add(code, path):
        item = (code, path)
        if item not in seen:
            seen.add(item)
            blockers.append({"code": code, "field_path": path})

    try:
        from resume_intelligence import _date_issues, _date_key
        for issue in _date_issues(date_doc):
            add(issue["code"], issue["field_path"])
        for i, cert in enumerate(date_doc["certificates"]):
            for key in ("date", "expiryDate"):
                value = cert.get(key, "")
                if value and _date_key(value) is None:
                    add("malformed_date", f"certificates.{i}.{key}")
            awarded, expiry = _date_key(cert.get("date", "")), _date_key(cert.get("expiryDate", ""))
            if isinstance(awarded, tuple) and isinstance(expiry, tuple) and expiry < awarded:
                add("end_before_start", f"certificates.{i}.expiryDate")
    except (ImportError, TypeError, AttributeError):
        pass

    entries = doc.get("evidence", []) if isinstance(doc.get("evidence"), list) else []
    by_path = defaultdict(list)
    for entry in entries[:1500]:
        if isinstance(entry, dict) and isinstance(entry.get("field_path"), str):
            by_path[entry["field_path"]].append(entry)
    for path, records in by_path.items():
        values = {_norm(record.get("original_text")) for record in records if record.get("original_text")}
        if len(values) > 1 or any(record.get("status") == "conflicting" for record in records):
            add("conflicting_evidence", path)
    return blockers


def _numeric_facts(text):
    facts = []
    norm = _norm(text)
    for match in _NUM.finditer(norm):
        number = match.group(1).replace(",", ".").replace("٫", ".")
        unit = (match.group(2) or "").casefold().replace("٪", "%")
        context = norm[max(0, match.start() - 48):min(len(norm), match.end() + 48)]
        context = re.sub(r"\s+", " ", context).strip()
        facts.append((number, unit, context))
    return facts


def _date_facts(text):
    norm = _norm(text)
    return set(_YEAR.findall(norm))


def _credential_facts(text):
    return {m.group(0).casefold() for m in list(_DEGREES.finditer(text)) + list(_CREDENTIALS.finditer(text))}


def compare_rewrite_facts(original, proposed, protected_facts=()):
    """Report syntactically detectable rewrite fact changes; never proves safety."""
    if not isinstance(original, str) or not isinstance(proposed, str):
        return {"accepted": False, "issues": ["invalid_input"], "added_facts": [], "removed_facts": [], "changed_facts": [], "semantic_proof": False, "requires_human_review": True}
    protected = [str(x) for x in protected_facts if isinstance(x, str) and x.strip()][:80]
    issues, added, removed, changed = [], [], [], []
    before_nums, after_nums = _numeric_facts(original), _numeric_facts(proposed)
    before_counts, after_counts = Counter(fact[:2] for fact in before_nums), Counter(fact[:2] for fact in after_nums)
    if before_counts != after_counts:
        issues.append("numeric_fact_changed")
        added.extend({"kind": "numeric", "value": n, "unit": u} for (n, u), count in (after_counts-before_counts).items() for _ in range(count))
        removed.extend({"kind": "numeric", "value": n, "unit": u} for (n, u), count in (before_counts-after_counts).items() for _ in range(count))
    # Same number and unit attached to a different nearby metric is a swap,
    # even though a number-only check would appear to pass.
    for fact in after_nums:
        candidates = [old for old in before_nums if old[:2] == fact[:2]]
        if candidates and all(old[2] != fact[2] for old in candidates):
            changed.append({"kind": "numeric_context", "value": fact[0], "unit": fact[1]})
            issues.append("numeric_context_changed")
    if _date_facts(original) != _date_facts(proposed):
        issues.append("date_fact_changed")
        added.extend({"kind": "date", "value": x} for x in sorted(_date_facts(proposed) - _date_facts(original)))
        removed.extend({"kind": "date", "value": x} for x in sorted(_date_facts(original) - _date_facts(proposed)))
    old_creds, new_creds = _credential_facts(original), _credential_facts(proposed)
    if set(_CLAIM_LEVEL.findall(_norm(proposed))) - set(_CLAIM_LEVEL.findall(_norm(original))):
        issues.append("unsupported_proficiency_or_seniority")
        changed.append({"kind": "claim_level"})
    if new_creds - old_creds:
        issues.append("qualification_added")
        added.extend({"kind": "qualification", "value": x} for x in sorted(new_creds - old_creds))
    if old_creds - new_creds:
        issues.append("qualification_removed")
        removed.extend({"kind": "qualification", "value": x} for x in sorted(old_creds - new_creds))
    if (bool(_IN_PROGRESS.search(original)) != bool(_IN_PROGRESS.search(proposed)) and old_creds & new_creds):
        changed.append({"kind": "qualification_status"})
        issues.append("qualification_status_changed")
    if (bool(_NEGATION.search(original)) != bool(_NEGATION.search(proposed)) and
            set(re.findall(r"[\w\u0600-\u06ff]+", _norm(original))) & set(re.findall(r"[\w\u0600-\u06ff]+", _norm(proposed)))):
        changed.append({"kind": "polarity"})
        issues.append("polarity_changed")
    old_norm, new_norm = _norm(original), _norm(proposed)
    for fact in protected:
        key = _norm(fact)
        if key and not _phrase_in_text(key, old_norm) and _phrase_in_text(key, new_norm):
            added.append({"kind": "protected_fact"})
            issues.append("protected_fact_added")
        elif key and _phrase_in_text(key, old_norm) and not _phrase_in_text(key, new_norm):
            removed.append({"kind": "protected_fact"})
            issues.append("protected_fact_removed")
    issues = sorted(set(issues))
    return {"accepted": not issues, "issues": issues, "added_facts": added[:80], "removed_facts": removed[:80],
            "changed_facts": changed[:80], "semantic_proof": False, "requires_human_review": True}
