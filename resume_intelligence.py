"""Deterministic resume quality, job matching, and conservative rewrite checks."""
from __future__ import annotations

import re
from collections import Counter
from copy import deepcopy
from datetime import date

from cv_parser import canonical_skill, extract_skills
from market_taxonomy import ARABIC_SKILL_TRANSLATIONS, CERTIFICATIONS_CATALOG

_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:%|٪|x|users?|clients?|projects?|years?|سنوات|مستخدم|عميل|مشروع)?", re.I)
_LEADERSHIP = re.compile(r"\b(?:led|managed|directed|owned|founded|supervised|architected|headed)\b|(?:قاد|أدار|أشرف|أسس|ترأس)", re.I)
_OUTCOME_ESCALATION = re.compile(r"\b(?:improved|increased|reduced|optimized|transformed|boosted|accelerated|streamlined|delivered|achieved|generated)\b|(?:حسّن|زاد|خفض|طور|رفع|حقق|عزز)", re.I)
_CERT_TERMS = tuple(sorted({str(getattr(v, "canonical", k)) for k, v in CERTIFICATIONS_CATALOG.items()}, key=len, reverse=True))


def _text(doc):
    bits = []
    basics = doc.get("basics") or {}
    bits += [basics.get("summary", ""), basics.get("label", "")]
    for key in ("work", "education", "certificates", "skills", "projects", "languages", "sections"):
        bits += [str(item) for item in doc.get(key, [])]
    return " ".join(bits).casefold()


def _requirements(job):
    if not isinstance(job, dict):
        return {"skills": [], "certificates": [], "required": [], "preferred": [], "uncategorized": [], "years": [], "title": "", "company": ""}
    text = "\n".join(str(job.get(k) or "") for k in ("title", "description", "requirements", "skills"))
    skills = list(extract_skills(text))
    certs = [name for name in _CERT_TERMS if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I)]
    required_cues = re.compile(r"\b(required|must|required to|minimum|mandatory)\b|(?:مطلوب|إلزامي|شرط أساسي|يشترط)", re.I)
    preferred_cues = re.compile(r"\b(preferred|preferable|nice to have|bonus|desirable)\b|(?:يفضل|ميزة إضافية|مرغوب)", re.I)
    required, preferred, unknown = [], [], []
    for line in text.splitlines():
        line_terms = list(extract_skills(line))
        line_terms.extend(name for name in _CERT_TERMS if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", line, re.I))
        bucket = required if required_cues.search(line) else preferred if preferred_cues.search(line) else unknown
        for term in line_terms:
            if term not in bucket:
                bucket.append(term)
    years = [int(v) for v in re.findall(r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?|سنوات|سنة)", text, re.I)]
    return {"skills": skills, "certificates": certs, "required": required, "preferred": preferred,
            "uncategorized": unknown, "years": sorted(set(years)),
            "title": str(job.get("title") or ""), "company": str(job.get("company") or "")}


def _confirmed_text(doc):
    leaves = {}
    def visit(value, path=""):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"evidence", "schema_version", "language", "section_order"}:
                    continue
                visit(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, f"{path}.{i}")
        elif isinstance(value, str):
            leaves[path] = value
    visit(doc)
    entries = {item.get("field_path"): item for item in doc.get("evidence", []) if isinstance(item, dict)}
    # Include explicitly supplied/verified fields only. Unproven imported fields
    # may be viewed by the user, but cannot be presented as matching evidence.
    allowed = {"verified", "user_supplied"}
    pieces = []
    for key in ("basics", "work", "education", "certificates", "skills", "projects", "languages", "sections"):
        value = doc.get(key)
        if isinstance(value, dict):
            for field, val in value.items():
                path = f"basics.{field}"
                evidence = entries.get(path)
                if isinstance(val, str) and evidence and evidence.get("status") in allowed and evidence.get("original_text") == leaves.get(path):
                    pieces.append(val)
        elif isinstance(value, list):
            for i, entity in enumerate(value):
                if isinstance(entity, dict):
                    for field, val in entity.items():
                        path = f"{key}.{i}.{field}"
                        evidence = entries.get(path)
                        if isinstance(val, str) and evidence and evidence.get("status") in allowed and evidence.get("original_text") == leaves.get(path):
                            pieces.append(val)
                        elif isinstance(val, list):
                            for j, leaf in enumerate(val):
                                path = f"{key}.{i}.{field}.{j}"
                                evidence = entries.get(path)
                                if isinstance(leaf, str) and evidence and evidence.get("status") in allowed and evidence.get("original_text") == leaves.get(path):
                                    pieces.append(leaf)
    return " ".join(pieces).casefold()


def _confirmed_field_values(doc):
    """Current field values whose provenance still exactly matches the value."""
    leaves = {}
    def visit(value, path=""):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"evidence", "schema_version", "language", "section_order"}:
                    continue
                visit(child, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, f"{path}.{i}")
        elif isinstance(value, str):
            leaves[path] = value
    visit(doc)
    out = []
    for evidence in doc.get("evidence", []):
        if not isinstance(evidence, dict) or evidence.get("status") not in {"verified", "user_supplied"}:
            continue
        path, value = evidence.get("field_path"), leaves.get(evidence.get("field_path"))
        if isinstance(value, str) and value and evidence.get("original_text") == value:
            out.append((path, value))
    return out


_SKILL_NEGATION = re.compile(r"\b(?:no|not|never|without|lack(?:s|ing)?|don't|do not|does not|haven't|hasn't|unable to|learning|studying|beginner in)\b|(?:لا أملك|ليس لدي|لم أستخدم|لا أمتلك|لا خبرة|غير ملم|قيد التعلم|أتعلم)", re.I)
_SKILL_POST_NEGATION = re.compile(r"\b(?:no|without|lack of)\s+(?:(?:prior|professional|practical|commercial|work)\s+)?experience\b|\bnot\s+(?:my\s+)?skill\b|(?:بدون خبرة|بلا خبرة|لا خبرة)", re.I)
_CERT_NOT_HELD = re.compile(r"\b(?:preparing|preparation|in progress|candidate|studying|pursuing|working toward|not yet|expired)\b|(?:قيد التحضير|أستعد|جارٍ التحضير|قيد الدراسة|لم أحصل|منتهية)", re.I)


def _skill_match(path, text, skill):
    canonical = canonical_skill(skill).casefold()
    if path.startswith("skills."):
        # A user-confirmed dedicated skill field is direct evidence, subject to
        # explicit negation/learning qualifiers in the field value.
        candidate_text = text
    else:
        candidate_text = text
    matches = [canonical]
    matches.extend(alias for alias, target in ARABIC_SKILL_TRANSLATIONS.items()
                   if canonical_skill(target).casefold() == canonical)
    normalized = {canonical_skill(name).casefold() for name in extract_skills(text)}
    found = canonical in normalized or any(_contains_term(text.casefold(), alias.casefold()) for alias in matches)
    if not found:
        return False
    for match in re.finditer(r"|".join(re.escape(x) for x in matches if x), candidate_text, re.I):
        before = candidate_text[max(0, match.start() - 100):match.start()]
        after = candidate_text[match.end():min(len(candidate_text), match.end() + 50)]
        if _SKILL_NEGATION.search(before) or _SKILL_POST_NEGATION.search(after) or re.match(r"\W*(?:not used|not experienced|absent|غير مستخدم|لا أستخدم)", after, re.I):
            continue
        return True
    return False


def _certificate_held(doc, cert):
    canonical = canonical_skill(cert).casefold()
    for path, value in _confirmed_field_values(doc):
        if not re.fullmatch(r"certificates\.\d+\.name", path):
            continue
        if _CERT_NOT_HELD.search(value):
            continue
        if _contains_term(value.casefold(), cert.casefold()) or canonical_skill(value).casefold() == canonical:
            return True
    return False


def _date_key(value):
    value = str(value or "").strip()
    if not value or re.fullmatch(r"(?:present|current|now|حتى الآن|الآن)", value, re.I):
        return "open" if value else None
    match = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", value)
    if match:
        year, month, day = int(match.group(1)), int(match.group(2) or 1), int(match.group(3) or 1)
        if year < 1900 or year > 2200:
            return None
        try:
            date(year, month, day)
        except ValueError:
            return None
        return year, month, day
    match = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{4})", value)
    if match:
        months = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                  "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
        month = months.get(match.group(1)[:3].lower())
        year = int(match.group(2))
        return (year, month, 1) if month and 1900 <= year <= 2200 else None
    return None


def _date_issues(doc):
    issues = []
    arabic = doc.get("language") == "ar"
    malformed_message = "تعذر التحقق من صيغة التاريخ؛ يرجى مراجعة التاريخ الأصلي." if arabic else "Date format could not be validated; confirm the original date."
    range_message = "تاريخ النهاية أسبق من تاريخ البداية؛ يرجى تأكيد التاريخين." if arabic else "End date is earlier than start date; confirm both dates."
    for collection in ("work", "education", "projects"):
        for index, item in enumerate(doc.get(collection, [])):
            for field in ("startDate", "endDate"):
                value = item.get(field, "")
                parsed = _date_key(value)
                if value and (parsed is None or (field == "startDate" and parsed == "open")):
                    issues.append({"code": "malformed_date", "field_path": f"{collection}.{index}.{field}",
                                   "severity": "review", "message": malformed_message})
            start, end = item.get("startDate", ""), item.get("endDate", "")
            start_key, end_key = _date_key(start), _date_key(end)
            if isinstance(start_key, tuple) and isinstance(end_key, tuple) and end_key < start_key:
                issues.append({"code": "end_before_start", "field_path": f"{collection}.{index}.endDate",
                               "severity": "review", "message": range_message})
    return issues


def _contains_term(text, term):
    term = str(term or "").strip()
    if not term:
        return False
    # Avoid false positives such as Go in Google or Java in JavaScript.
    return re.search(r"(?<![a-z0-9])" + re.escape(term.casefold()) + r"(?![a-z0-9])", text, re.I) is not None


def analyze_resume(document, job=None):
    """Return transparent content checks and evidence-bounded requirement match."""
    doc = deepcopy(document)
    evidence_fields = _confirmed_field_values(doc)
    populated = sum(bool(v) for v in (doc.get("basics") or {}).values() if isinstance(v, str))
    populated += sum(bool(x.get("position") or x.get("name")) for x in doc.get("work", []) if isinstance(x, dict))
    populated += sum(bool(x.get("name") or x.get("institution")) for key in ("education", "certificates", "projects")
                     for x in doc.get(key, []) if isinstance(x, dict))
    content_checks = [
        {"id": "contact_or_name", "passed": bool((doc.get("basics") or {}).get("name") or (doc.get("basics") or {}).get("email")), "severity": "warning"},
        {"id": "summary", "passed": bool((doc.get("basics") or {}).get("summary")), "severity": "suggestion"},
        {"id": "experience_or_projects", "passed": bool(doc.get("work") or doc.get("projects")), "severity": "suggestion"},
        {"id": "evidence_registry", "passed": bool(doc.get("evidence")), "severity": "warning"},
    ]
    result = {"content_quality": {"checks": content_checks,
                                   "populated_professional_items": populated,
                                   "score": round(sum(c["passed"] for c in content_checks) / len(content_checks) * 100),
                                   "limitations": ["Content checks do not verify factual truth."]},
              "parsability": {"status": "not_assessed", "reason": "No exported artifact was supplied",
                              "ats_score": None},
              "job_match": None, "review_issues": _date_issues(doc)}
    if job is not None:
        req = _requirements(job)
        found_skills, found_certs = [], []
        for skill in req["skills"]:
            if any(_skill_match(path, value, skill) for path, value in evidence_fields):
                found_skills.append(skill)
        for cert in req["certificates"]:
            if _certificate_held(doc, cert):
                found_certs.append(cert)
        missing_skills = [x for x in req["skills"] if x not in found_skills]
        missing_certs = [x for x in req["certificates"] if x not in found_certs]
        counts = len(found_skills) + len(found_certs)
        denom = len(req["skills"]) + len(req["certificates"])
        result["job_match"] = {"requirements": req, "supported": {"skills": found_skills, "certificates": found_certs},
                                "gaps": {"skills": missing_skills, "certificates": missing_certs,
                                         "years": req["years"]},
                                "coverage_percent": round(100 * counts / denom) if denom else None,
                                "formula": "distinct supported skill/certificate terms divided by extracted skill/certificate terms",
                                "evidence_policy": "Only verified and user_supplied field evidence is counted; years are not inferred.",
                                "guarantee": "This is a keyword/evidence comparison, not an ATS score or hiring probability."}
    return result


def tailor_document(document, job):
    """Reorder sections and entries by supported overlap; preserve every value."""
    original = deepcopy(document)
    req = _requirements(job)
    needles = [canonical_skill(x).casefold() for x in req["skills"]] + [x.casefold() for x in req["certificates"]]
    def rank(item):
        text = str(item).casefold()
        return sum(1 for word in set(needles) if word and word in text)
    before = [x.get("id") or x.get("position") or x.get("name") for x in original.get("work", [])]
    indexed = list(enumerate(original.get("work", [])))
    indexed.sort(key=lambda pair: rank(pair[1]), reverse=True)
    old_to_new = {old_index: new_index for new_index, (old_index, _) in enumerate(indexed)}
    original["work"] = [item for _, item in indexed]
    for evidence in original.get("evidence", []):
        if not isinstance(evidence, dict):
            continue
        match = re.match(r"^work\.(\d+)(\..*)$", evidence.get("field_path", ""))
        if match and int(match.group(1)) in old_to_new:
            evidence["field_path"] = f"work.{old_to_new[int(match.group(1))]}{match.group(2)}"
    before_order = list(original.get("section_order", []))
    priority = {"work": 0, "projects": 1, "skills": 2, "education": 3, "certificates": 4, "languages": 5}
    order = original.get("section_order", [])
    known = set(priority)
    original["section_order"] = sorted(order, key=lambda x: (priority.get(x, 99), order.index(x)))
    after = [x.get("id") or x.get("position") or x.get("name") for x in original.get("work", [])]
    return original, {"changes": ([{"kind": "reordered_work", "before": before, "after": after}] if before != after else []) +
                       ([{"kind": "reordered_sections", "before": before_order, "after": original["section_order"]}]
                        if before_order != original["section_order"] else []),
                       "preserved_all_content": True, "added_facts": [],
                       "explanation": "Entries were ranked by literal overlap with job requirements.",
                       "unknown_section_order_ids": sorted(set(before_order) - known)}


def suggestions(document):
    """Return review prompts; these are questions, never inserted resume claims."""
    questions = []
    for i, work in enumerate(document.get("work", [])):
        if not work.get("startDate") or not work.get("endDate"):
            questions.append({"field_path": f"work.{i}.startDate/endDate", "question": "ما تاريخا بداية هذه الخبرة ونهايتها؟" if document.get("language") == "ar" else "What were the start and end dates for this role?"})
        lines = work.get("highlights", []) + work.get("results", [])
        if lines and not any(_NUMBER.search(x) for x in lines):
            questions.append({"field_path": f"work.{i}.results", "question": "هل توجد نتيجة أو مقياس موثق يمكن إضافته؟" if document.get("language") == "ar" else "Is there a documented result or metric you can add?"})
        if not work.get("name"):
            questions.append({"field_path": f"work.{i}.name", "question": "ما اسم جهة العمل؟" if document.get("language") == "ar" else "What was the employer's name?"})
    return {"questions": questions[:30], "suggestions": [], "requires_user_confirmation": True}


def validate_rewrite(original, proposed, evidence, protected_facts=()):
    """Conservative syntactic screen; never claims to prove semantic entailment."""
    if not all(isinstance(x, str) for x in (original, proposed)) or not isinstance(evidence, list):
        return {"accepted": False, "reasons": ["invalid_input"], "semantic_proof": False}
    evidence_texts = [str(x.get("text", x.get("original_text", ""))) for x in evidence if isinstance(x, dict)]
    source_raw = " ".join([original] + evidence_texts)
    source = source_raw.casefold()
    reasons = []
    for label, pattern in (("numbers_or_metrics", _NUMBER), ("dates", _YEAR)):
        before, after, all_supported = Counter(pattern.findall(original)), Counter(pattern.findall(proposed)), Counter(pattern.findall(source_raw))
        if after - all_supported or before - after:
            reasons.append(label)
    # Do not introduce a technology/skill absent from both the original field
    # and its evidence registry. This catches lowercase names as well.
    source_skills = {canonical_skill(x).casefold() for x in extract_skills(source_raw)}
    proposed_skills = {canonical_skill(x).casefold() for x in extract_skills(proposed)}
    if proposed_skills - source_skills:
        reasons.append("unsupported_skill_or_technology")
    for cert in _CERT_TERMS:
        if re.search(r"(?<!\w)" + re.escape(cert) + r"(?!\w)", proposed, re.I) and not re.search(r"(?<!\w)" + re.escape(cert) + r"(?!\w)", source, re.I):
            reasons.append("unsupported_certification")
            break
    if _LEADERSHIP.search(proposed) and not _LEADERSHIP.search(source):
        reasons.append("leadership_escalation")
    if _OUTCOME_ESCALATION.search(proposed) and not _OUTCOME_ESCALATION.search(source):
        reasons.append("unsupported_outcome_escalation")
    # Use explicit organization cues. Keep the entity capture case-sensitive;
    # case-insensitive matching here misread ordinary technology names as entities.
    entity_cues = re.compile(
        r"(?i:\b(?:at|for|from|company|employer|organization)\s+)"
        r"([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})"
        r"|(?:شركة|مؤسسة|لدى)\s+([\u0600-\u06ffA-Z][\w\u0600-\u06ff&.'-]*(?:\s+[\u0600-\u06ffA-Z][\w\u0600-\u06ff&.'-]*){0,3})")

    def entities(text):
        result = set()
        for group in entity_cues.findall(text):
            candidate = next((part.strip() for part in group if part.strip()), "")
            if not candidate:
                continue
            # A cue such as "for Python" or "from Java" names a skill, not an employer.
            if extract_skills(candidate) or any(_contains_term(candidate.casefold(), cert.casefold()) for cert in _CERT_TERMS):
                continue
            result.add(candidate.casefold())
        return result

    source_entities = entities(source_raw)
    proposed_entities = entities(proposed)
    if proposed_entities - source_entities:
        reasons.append("possible_new_organization_or_entity")
    from resume_fact_guard import compare_rewrite_facts
    comparison = compare_rewrite_facts(original, proposed, protected_facts)
    reasons.extend(comparison["issues"])
    return {"accepted": not reasons, "reasons": sorted(set(reasons)), "fact_comparison": comparison, "semantic_proof": False,
            "requires_human_review": True, "note": "Passing this conservative screen is not semantic proof; the user must review every claim."}


def protected_resume_facts(document):
    """Names and credentials cannot be swapped into/out of a rewritten passage."""
    facts = [document.get("basics", {}).get("name", "")]
    for collection, keys in (("work", ("name", "position")), ("education", ("institution", "studyType")),
                             ("certificates", ("name", "issuer"))):
        for entry in document.get(collection, []):
            facts.extend(entry.get(key, "") for key in keys)
    return [value for value in facts if isinstance(value, str) and value.strip()]
