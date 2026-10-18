"""
market_taxonomy.py - Unified Multi-Sector Skills, Certifications & Modality Taxonomy

Single Source of Truth for:
1. UNIFIED_CERTIFICATIONS: 52 professional certifications & licenses across 18+ sectors
   (Saudi & global), including eligibility criteria (min_years_exp, is_license_gate).
2. UNIFIED_SKILL_TAXONOMY: Metadata, sector classification, and learnability for skills.
3. ROLE_FAMILIES: 18+ professional role families, adjacent pivot paths, and seniority bands.
4. Token-Window Modality & Negation Classifier: Prevents negation bleed across compound clauses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

# ─────────────────────────────────────────────────────────────────────────────
# 1. Modality & Negation Regular Expressions
# ─────────────────────────────────────────────────────────────────────────────

# Contrastive / Clause boundary delimiters
CLAUSE_BOUNDARY_RE = re.compile(
    r"(?:[\n\r;•▪◦\t؛\(\)]|[.!?]\s+|[،,]\s*(?:while|whereas|but|however|although|though|except|yet|unless|في حين|بينما|و?لكن|إلا أن|مع أن|غير أن|باستثناء)\s*|\s+(?:و?بينما|في حين|إلا أن|و?لكن|غير أن|باستثناء|while|whereas|but|however|although|though|except|unless)\s+)",
    re.IGNORECASE | re.UNICODE,
)


# Negation patterns
NEGATION_WINDOW_RE = re.compile(
    r"\b(?:not\s+(?:required|necessary|needed|mandatory|essential|a\s+must)|"
    r"no\s+(?:\w+\s+){0,3}(?:required|necessary|needed)|"
    r"(?:do(?:es)?\s+not|don't|doesn't)\s+(?:need|require)|"
    r"without\s+(?:\w+\s+){0,2}(?:experience|certification|certificate)|"
    r"neither\s+required|not\s+a\s+must|"
    r"غير\s+(?:مطلوب|مشروط|لازم|إلزامي|ضروري)|"
    r"لا\s+(?:يشترط|يشترطون|نحتاج|يلزم|يتطلب)|"
    r"ليس\s+(?:مطلوباً|مطلوب|إلزامياً|إلزامي|ضرورياً)|"
    r"معفى\s+من|بدون\s+(?:اشتراط|حاجة|ضرورة))\b",
    re.IGNORECASE | re.UNICODE,
)

# Hard gate patterns (strict qualification blockers / statutory licenses)
HARD_GATE_RE = re.compile(
    r"\b(?:must\s+hold\s+valid|mandatory\s+(?:license|licence|certification|certificate)|"
    r"(?:is\s+)?strictly\s+mandatory|statutory\s+requirement|prerequisite\s+to\s+practice|licensed\s+by|"
    r"شرط\s+(?:أساسي|إلزامي|قاطع|أصيل)|"
    r"ترخيص\s+(?:مهني\s+سارٍ|مهني\s+ساري|سارٍ|ساري|معتمد)|"
    r"زمالة\s+(?:معتمدة|سارية|إلزامية)|"
    r"لا\s+يُقبل\s+الطلب\s+بدون|يشترط\s+وجود\s+ترخيص|تسجيل\s+مهني\s+سارٍ)\b",
    re.IGNORECASE | re.UNICODE,
)

# Required patterns
REQUIRED_RE = re.compile(
    r"\b(?:require[ds]?|must\s+have|must\s+possess|mandatory|essential|prerequisite|"
    r"minimum\s+qualifications?|requirements?|need(?:s|ed)?|demanded|"
    r"مطلوب|يشترط|إلزام|الزام|متطلب\s+أساسي|متطلبات\s+أساسية|ضروري)\b",
    re.IGNORECASE | re.UNICODE,
)

# Preferred / Differentiator patterns
PREFERRED_RE = re.compile(
    r"\b(?:preferred|desirable|desired|nice[- ]to[- ]have|a\s+plus|an\s+advantage|bonus|"
    r"optional|ideally|beneficial|asset|considered\s+an\s+advantage|"
    r"يفضل|يُفضل|ميزة\s+إضافية|ميزة\s+اضافية|أفضلية|اختياري|محبذ)\b",
    re.IGNORECASE | re.UNICODE,
)


def split_into_semantic_clauses(text: str) -> list[tuple[int, int, str]]:
    """
    Split text into semantically cohesive clauses with character span boundaries (start, end, clause_text).
    Splits on punctuation, newlines, bullet points, and contrastive conjunctions.
    """
    if not text:
        return []
    spans = []
    last_end = 0
    for match in CLAUSE_BOUNDARY_RE.finditer(text):
        start = match.start()
        if start > last_end:
            clause = text[last_end:start].strip()
            if clause:
                spans.append((last_end, start, clause))
        last_end = match.end()
    if last_end < len(text):
        clause = text[last_end:].strip()
        if clause:
            spans.append((last_end, len(text), clause))
    return spans


def classify_token_window_modality(
    text: str, match_span: tuple[int, int], window_words: int = 6
) -> tuple[str, str]:
    """
    Classifies whether a matched entity at match_span=(start, end) is:
      - 'hard_gate'
      - 'required'
      - 'preferred'
      - 'not_required'
      - 'unspecified'
    using a localized token-window that prevents negation/modality bleed across compound clauses.
    """
    match_start, match_end = match_span
    # 1. Identify containing clause using fast localized boundary search
    chunk_start = max(0, match_start - 300)
    chunk_end = min(len(text), match_end + 300)

    left_chunk = text[chunk_start:match_start]
    right_chunk = text[match_end:chunk_end]

    left_matches = list(CLAUSE_BOUNDARY_RE.finditer(left_chunk))
    if left_matches:
        last_left = left_matches[-1]
        if re.search(r"\b(?:not\s+only|ليس\s+فقط)\b", text[chunk_start:last_left.start()], re.I):
            earlier_matches = left_matches[:-1]
            left_bound = chunk_start + earlier_matches[-1].end() if earlier_matches else chunk_start
        else:
            left_bound = chunk_start + last_left.end()
    else:
        left_bound = chunk_start

    right_match = CLAUSE_BOUNDARY_RE.search(right_chunk)
    if right_match and re.search(r"\b(?:not\s+only|ليس\s+فقط)\b", text[left_bound:match_end + right_match.start()], re.I):
        # Correlative clause (not only ... but ...): extend past the 'but' delimiter
        next_chunk = right_chunk[right_match.end():]
        second_match = CLAUSE_BOUNDARY_RE.search(next_chunk)
        right_bound = match_end + right_match.end() + (second_match.start() if second_match else len(next_chunk))
    else:
        right_bound = match_end + right_match.start() if right_match else chunk_end

    clause = text[left_bound:right_bound].strip()
    if not clause:
        clause = text[match_start:match_end]



    # 2. Extract localized token window around the match
    # Words immediately preceding and succeeding the match within the clause
    pre_text = text[max(left_bound, match_start - 120) : match_start]
    post_text = text[match_end : min(right_bound, match_end + 120)]

    pre_words = [w for w in pre_text.split() if w]
    post_words = [w for w in post_text.split() if w]

    local_pre = " ".join(pre_words[-window_words:])
    local_post = " ".join(post_words[:window_words])
    local_window = f"{local_pre} __ENTITY__ {local_post}".strip()

    # 3. Check for Negation in the localized window or immediate clause
    has_not_only = bool(re.search(r"\b(?:not\s+only|ليس\s+فقط)\b", local_window, re.I))
    if not has_not_only and (NEGATION_WINDOW_RE.search(local_window) or NEGATION_WINDOW_RE.search(clause)):
        entity_pos = local_window.find("__ENTITY__")
        req_in_window = list(REQUIRED_RE.finditer(local_window))
        pref_in_window = list(PREFERRED_RE.finditer(local_window))
        neg_in_window = list(NEGATION_WINDOW_RE.finditer(local_window))

        # Check if an explicit positive requirement marker is closer to entity than the negation
        if neg_in_window:
            neg_spans = [(m.start(), m.end()) for m in neg_in_window]
            true_pos_matches = [
                m for m in (req_in_window + pref_in_window)
                if not any(ns <= m.start() and m.end() <= ne for ns, ne in neg_spans)
            ]
            if true_pos_matches:
                closest_neg_dist = min(abs(m.start() - entity_pos) for m in neg_in_window)
                closest_pos_dist = min(abs(m.start() - entity_pos) for m in true_pos_matches)
                # If a true positive indicator is strictly closer to entity than negation, let positive prevail
                if closest_pos_dist < closest_neg_dist:
                    pass
                else:
                    return "not_required", clause[:280]
            else:
                return "not_required", clause[:280]
        elif NEGATION_WINDOW_RE.search(clause):
            positives = REQUIRED_RE.findall(local_window) + PREFERRED_RE.findall(local_window)
            if not positives:
                return "not_required", clause[:280]

    # 4. Check for Hard Gate
    if HARD_GATE_RE.search(local_window) or HARD_GATE_RE.search(clause):
        return "hard_gate", clause[:280]

    # 5. Check for Required vs Preferred in local window first, then clause
    req_in_window = list(REQUIRED_RE.finditer(local_window))
    pref_in_window = list(PREFERRED_RE.finditer(local_window))

    if req_in_window or pref_in_window:
        # Distance to match position (__ENTITY__)
        entity_pos = local_window.find("__ENTITY__")
        candidates: list[tuple[int, str]] = []
        for r in req_in_window:
            dist = abs(r.start() - entity_pos)
            candidates.append((dist, "required"))
        for p in pref_in_window:
            dist = abs(p.start() - entity_pos)
            # If "preferred" is preceded by "not only", it's not simply preferred
            if has_not_only and "not only" in local_window.lower() and "required" in local_window.lower():
                candidates.append((dist + 999, "preferred"))
            else:
                candidates.append((dist, "preferred"))
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1], clause[:280]

    # 6. Check clause-level required / preferred if no local indicator found
    req_in_clause = list(REQUIRED_RE.finditer(clause))
    pref_in_clause = list(PREFERRED_RE.finditer(clause))
    if req_in_clause or pref_in_clause:
        rel_pos = match_start - left_bound
        candidates = []
        for r in req_in_clause:
            candidates.append((abs(r.start() - rel_pos), "required"))
        for p in pref_in_clause:
            candidates.append((abs(p.start() - rel_pos), "preferred"))
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1], clause[:280]

    # 7. Check preceding heading lines (up to 15 lines back, e.g. "Requirements:", "المهارات المطلوبة:")
    previous_lines = text[max(0, left_bound - 900) : left_bound].splitlines()
    for line in reversed(previous_lines[-15:]):
        line_clean = line.strip()
        if 0 < len(line_clean) <= 100:
            if NEGATION_WINDOW_RE.search(line_clean):
                return "not_required", clause[:280]
            if HARD_GATE_RE.search(line_clean):
                return "hard_gate", clause[:280]
            if PREFERRED_RE.search(line_clean):
                return "preferred", clause[:280]
            if REQUIRED_RE.search(line_clean):
                return "required", clause[:280]

    return "unspecified", clause[:280]


# ─────────────────────────────────────────────────────────────────────────────
# 2. 52 Professional Certifications Taxonomy (Saudi, Regional & Global)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class CertificationSpec:
    canonical: str
    title_ar: str
    title_en: str
    sectors: Tuple[str, ...]
    is_license_gate: bool
    min_years_exp: int
    prep_weeks_estimate: int
    pattern: str


CERTIFICATIONS_CATALOG: Dict[str, CertificationSpec] = {
    # ── المحاسبة والمالية (Accounting & Finance) ──
    "SOCPA": CertificationSpec(
        canonical="SOCPA",
        title_ar="زمالة الهيئة السعودية للمراجعين والمحاسبين (سوكبا)",
        title_en="Saudi Organization for Chartered and Professional Accountants Fellowship",
        sectors=("accounting_finance", "accounting", "finance"),
        is_license_gate=True,
        min_years_exp=0,
        prep_weeks_estimate=24,
        pattern=r"\bSOCPA\b|زمالة\s+الهيئة\s+السعودية\s+للمراجعين|سوكبا|شهادة\s+سوكبا",
    ),
    "CPA": CertificationSpec(
        canonical="CPA",
        title_ar="محاسب قانوني معتمد",
        title_en="Certified Public Accountant",
        sectors=("accounting_finance", "accounting", "finance"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=20,
        pattern=r"\bCPA\b|Certified\s+Public\s+Accountant|محاسب\s+قانوني\s+معتمد",
    ),
    "CFA": CertificationSpec(
        canonical="CFA",
        title_ar="محلل مالي معتمد",
        title_en="Chartered Financial Analyst",
        sectors=("accounting_finance", "finance", "investment"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=26,
        pattern=r"\bCFA\b(?:\s+Level\s+[123])?|Chartered\s+Financial\s+Analyst|محلل\s+مالي\s+معتمد",
    ),
    "CMA": CertificationSpec(
        canonical="CMA",
        title_ar="محاسب إداري معتمد",
        title_en="Certified Management Accountant",
        sectors=("accounting_finance", "accounting", "finance"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=16,
        pattern=r"\bCMA\b|Certified\s+Management\s+Accountant|محاسب\s+إداري\s+معتمد",
    ),
    "ACCA": CertificationSpec(
        canonical="ACCA",
        title_ar="جمعية المحاسبين القانونيين المعتمدين",
        title_en="Association of Chartered Certified Accountants",
        sectors=("accounting_finance", "accounting", "finance"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=30,
        pattern=r"\bACCA\b|Association\s+of\s+Chartered\s+Certified\s+Accountants",
    ),
    "CIA": CertificationSpec(
        canonical="CIA",
        title_ar="مدقق داخلي معتمد",
        title_en="Certified Internal Auditor",
        sectors=("accounting_finance", "accounting", "legal_compliance", "governance"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=16,
        pattern=r"\bCIA\b(?!\s+(?:officer|agency))|Certified\s+Internal\s+Auditor|مدقق\s+داخلي\s+معتمد",
    ),
    "CISA": CertificationSpec(
        canonical="CISA",
        title_ar="مدقق نظم معلومات معتمد",
        title_en="Certified Information Systems Auditor",
        sectors=("accounting_finance", "accounting", "cybersecurity", "it_systems"),
        is_license_gate=False,
        min_years_exp=3,
        prep_weeks_estimate=14,
        pattern=r"\bCISA\b|Certified\s+Information\s+Systems\s+Auditor|مدقق\s+نظم\s+المعلومات\s+المعتمد",
    ),
    "CIMA": CertificationSpec(
        canonical="CIMA",
        title_ar="معهد المحاسبين الإداريين المعتمدين",
        title_en="Chartered Institute of Management Accountants",
        sectors=("accounting_finance", "accounting", "finance"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=20,
        pattern=r"\bCIMA\b|Chartered\s+Institute\s+of\s+Management\s+Accountants",
    ),

    # ── اختبارات اللغة والكفايات (Language & Aptitude Gates) ──
    "STEP": CertificationSpec(
        canonical="STEP",
        title_ar="اختبار كفايات اللغة الإنجليزية (قياس)",
        title_en="Standardized Test of English Proficiency",
        sectors=("general", "government", "graduate", "education"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"\bSTEP\s+(?:exam|test|score|certificate|certification|proficiency)\b|(?:exam|test|score|qiyas)\s+STEP\b|اختبار\s+ستيب|كفايات\s+اللغة\s+الإنجليزي[ةه]|درجة\s+ستيب|شهادة\s+ستيب",
    ),
    "IELTS": CertificationSpec(
        canonical="IELTS",
        title_ar="شهادة أيلتس الدولية للغة الإنجليزية",
        title_en="International English Language Testing System",
        sectors=("general", "graduate", "education"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=8,
        pattern=r"\bIELTS\b(?:\s+band|\s+score)?|شهادة\s+أيلتس|اختبار\s+الايلتس",
    ),
    "TOEFL": CertificationSpec(
        canonical="TOEFL",
        title_ar="شهادة توفل للغة الإنجليزية",
        title_en="Test of English as a Foreign Language",
        sectors=("general", "graduate", "education"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=8,
        pattern=r"\bTOEFL\b|اختبار\s+توفل|شهادة\s+توفل",
    ),

    # ── إدارة المشاريع والعمليات الرشيقة (Project & Agile Management) ──
    "PMP": CertificationSpec(
        canonical="PMP",
        title_ar="محترف إدارة المشاريع",
        title_en="Project Management Professional",
        sectors=("project_management", "operations_supplychain", "engineering_construction", "tech"),
        is_license_gate=False,
        min_years_exp=3,
        prep_weeks_estimate=12,
        pattern=r"\bPMP\b|Project\s+Management\s+Professional|محترف\s+إدارة\s+المشاريع|شهادة\s+مدير\s+مشاريع\s+محترف|مدير\s+مشاريع\s+محترف|إدارة\s+المشاريع\s+الاحترافية",
    ),
    "CAPM": CertificationSpec(
        canonical="CAPM",
        title_ar="مساعد معتمد في إدارة المشاريع",
        title_en="Certified Associate in Project Management",
        sectors=("project_management", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=6,
        pattern=r"\bCAPM\b|Certified\s+Associate\s+in\s+Project\s+Management",
    ),
    "PMI-ACP": CertificationSpec(
        canonical="PMI-ACP",
        title_ar="ممارس معتمد للنهج الرشيق من معهد إدارة المشاريع",
        title_en="PMI Agile Certified Practitioner",
        sectors=("project_management", "software_engineering"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=8,
        pattern=r"\bPMI[- ]ACP\b|PMI\s+Agile\s+Certified\s+Practitioner",
    ),
    "PMI-RMP": CertificationSpec(
        canonical="PMI-RMP",
        title_ar="محترف إدارة المخاطر من معهد إدارة المشاريع",
        title_en="PMI Risk Management Professional",
        sectors=("project_management", "legal_compliance"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=10,
        pattern=r"\bPMI[- ]RMP\b|Risk\s+Management\s+Professional",
    ),
    "PRINCE2": CertificationSpec(
        canonical="PRINCE2",
        title_ar="منهجية برنس2 لإدارة المشاريع",
        title_en="Projects in Controlled Environments",
        sectors=("project_management", "it_systems"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=6,
        pattern=r"\bPRINCE2\b(?:\s+(?:Foundation|Practitioner))?|منهجية\s+برنس\s*2",
    ),
    "Scrum Master": CertificationSpec(
        canonical="Scrum Master",
        title_ar="مدير سكروم معتمد (CSM / PSM)",
        title_en="Certified ScrumMaster / Professional Scrum Master",
        sectors=("software_engineering", "project_management", "product_management"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"\b(?:CSM|PSM(?:\s*[I1-3])?)\b|Certified\s+Scrum\s*Master|Professional\s+Scrum\s+Master|سكروم\s+ماستر",
    ),
    "CBAP": CertificationSpec(
        canonical="CBAP",
        title_ar="محترف معتمد في تحليل الأعمال (IIBA)",
        title_en="Certified Business Analysis Professional",
        sectors=("data_ai", "product_management", "it_systems", "project_management"),
        is_license_gate=False,
        min_years_exp=5,
        prep_weeks_estimate=16,
        pattern=r"\bCBAP\b|Certified\s+Business\s+Analysis\s+Professional|شهادة\s+سيباب",
    ),

    # ── السلامة والصحة المهنية والبيئة (HSE & Engineering) ──
    "NEBOSH": CertificationSpec(
        canonical="NEBOSH",
        title_ar="شهادة نيبوش الدولية في السلامة والصحة المهنية",
        title_en="National Examination Board in Occupational Safety and Health",
        sectors=("health_safety_environment",),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=10,
        pattern=r"\bNEBOSH\b(?:\s+(?:IGC|National|International))?|شهادة\s+نيبوش|نيبوش",
    ),
    "OSHA": CertificationSpec(
        canonical="OSHA",
        title_ar="شهادة السلامة والصحة المهنية أوشا",
        title_en="Occupational Safety and Health Administration Certification",
        sectors=("health_safety_environment", "engineering_construction"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"\bOSHA\b(?:\s+(?:10|30|trainer|certified))?|شهادة\s+أوشا|اوشا\s+30|اوشا\s+10",
    ),
    "IOSH": CertificationSpec(
        canonical="IOSH",
        title_ar="معهد السلامة والصحة المهنية البريطاني",
        title_en="Institution of Occupational Safety and Health",
        sectors=("health_safety_environment",),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=3,
        pattern=r"\bIOSH\b(?:\s+(?:Managing\s+Safely|Working\s+Safely))?|شهادة\s+أيوش",
    ),
    "LEED": CertificationSpec(
        canonical="LEED",
        title_ar="شهادة الريادة في الطاقة والتصميم البيئي",
        title_en="Leadership in Energy and Environmental Design",
        sectors=("engineering_construction", "health_safety_environment"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=8,
        pattern=r"\bLEED\b(?:\s+(?:GA|AP|Green\s+Associate|Accredited\s+Professional))?|شهادة\s+ليد",
    ),

    # ── الموارد البشرية والتدريب (Human Resources & Talent) ──
    "SHRM": CertificationSpec(
        canonical="SHRM",
        title_ar="شهادة معهد إدارة الموارد البشرية (SHRM-CP / SHRM-SCP)",
        title_en="Society for Human Resource Management Certified Professional",
        sectors=("hr_recruitment",),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=12,
        pattern=r"\bSHRM[- ]?(?:CP|SCP)?\b|Society\s+for\s+Human\s+Resource\s+Management|شهادة\s+شيرم",
    ),
    "CIPD": CertificationSpec(
        canonical="CIPD",
        title_ar="المعهد المعتمد للأفراد والتنمية (CIPD Level 3/5/7)",
        title_en="Chartered Institute of Personnel and Development",
        sectors=("hr_recruitment",),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=16,
        pattern=r"\bCIPD\b(?:\s+Level\s+[357])?|Chartered\s+Institute\s+of\s+Personnel|شهادة\s+سيبد",
    ),
    "PHR": CertificationSpec(
        canonical="PHR",
        title_ar="محترف في الموارد البشرية (HRCI)",
        title_en="Professional in Human Resources (HRCI)",
        sectors=("hr_recruitment",),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"\b(?:PHR|SPHR|aPHR|PHRi)\b|Professional\s+in\s+Human\s+Resources",
    ),

    # ── الحوسبة السحابية (Cloud Architecture & Engineering) ──
    "AWS Solutions Architect": CertificationSpec(
        canonical="AWS Solutions Architect",
        title_ar="مهندس حلول سحابية معتمد من أمازون (AWS SAA)",
        title_en="AWS Certified Solutions Architect",
        sectors=("cloud_devops", "software_engineering", "it_systems"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"AWS\s+Certified\s+Solutions?\s+Architect|\b(?:SAA[- ]?C0[1-9]|SAP[- ]?C0[1-9])\b|AWS\s+Solutions\s+Architect",
    ),
    "AWS Developer": CertificationSpec(
        canonical="AWS Developer",
        title_ar="مطور معتمد من أمازون ويب سيرفيسز",
        title_en="AWS Certified Developer Associate",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=8,
        pattern=r"AWS\s+Certified\s+Developer|\bDVA[- ]?C0[1-9]\b",
    ),
    "AWS Cloud Practitioner": CertificationSpec(
        canonical="AWS Cloud Practitioner",
        title_ar="ممارس سحابي معتمد من أمازون (AWS CLF)",
        title_en="AWS Certified Cloud Practitioner",
        sectors=("cloud_devops", "it_systems", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"AWS\s+Certified\s+Cloud\s+Practitioner|\bCLF[- ]?C0[1-9]\b",
    ),
    "Azure Fundamentals (AZ-900)": CertificationSpec(
        canonical="Azure Fundamentals (AZ-900)",
        title_ar="أساسيات مايكروسوفت أزور",
        title_en="Microsoft Certified: Azure Fundamentals (AZ-900)",
        sectors=("cloud_devops", "it_systems", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=3,
        pattern=r"\bAZ[- ]?900\b|Azure\s+Fundamentals",
    ),
    "Azure Administrator (AZ-104)": CertificationSpec(
        canonical="Azure Administrator (AZ-104)",
        title_ar="مسؤول نظم مايكروسوفت أزور معتمد",
        title_en="Microsoft Certified: Azure Administrator Associate",
        sectors=("cloud_devops", "it_systems"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"\bAZ[- ]?104\b|Azure\s+Administrator(?:\s+Associate)?",
    ),
    "Azure Solutions Architect (AZ-305)": CertificationSpec(
        canonical="Azure Solutions Architect (AZ-305)",
        title_ar="خبير حلول مايكروسوفت أزور المعمارية",
        title_en="Microsoft Certified: Azure Solutions Architect Expert",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=12,
        pattern=r"\bAZ[- ]?305\b|Azure\s+Solutions\s+Architect",
    ),
    "GCP Cloud Engineer": CertificationSpec(
        canonical="GCP Cloud Engineer",
        title_ar="مهندس سحابي معتمد من جوجل كلاود",
        title_en="Google Cloud Certified Associate Cloud Engineer",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=8,
        pattern=r"Google\s+Cloud\s+(?:Certified\s+)?(?:Associate\s+)?Cloud\s+Engineer|\bACE\s+GCP\b",
    ),
    "GCP Cloud Architect": CertificationSpec(
        canonical="GCP Cloud Architect",
        title_ar="خبير حلول معمارية معتمد من جوجل كلاود",
        title_en="Google Cloud Certified Professional Cloud Architect",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=12,
        pattern=r"Google\s+Cloud\s+(?:Certified\s+)?Professional\s+Cloud\s+Architect|\bGCP\s+PCA\b",
    ),

    # ── هندسة المنصات والديف أوبس (DevOps & Containers) ──
    "CKA": CertificationSpec(
        canonical="CKA",
        title_ar="مسؤول كوبرنيتس معتمد",
        title_en="Certified Kubernetes Administrator",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=8,
        pattern=r"\bCKA\b|Certified\s+Kubernetes\s+Administrator",
    ),
    "CKAD": CertificationSpec(
        canonical="CKAD",
        title_ar="مطور تطبيقات كوبرنيتس معتمد",
        title_en="Certified Kubernetes Application Developer",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=6,
        pattern=r"\bCKAD\b|Certified\s+Kubernetes\s+Application\s+Developer",
    ),
    "Terraform Associate": CertificationSpec(
        canonical="Terraform Associate",
        title_ar="شهادة معتمد تيرافورم في البنية كشفرة",
        title_en="HashiCorp Certified: Terraform Associate",
        sectors=("cloud_devops", "software_engineering"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=5,
        pattern=r"Terraform\s+Associate|HashiCorp\s+Certified\s*:\s*Terraform",
    ),

    # ── الأمن السيبراني والشبكات (Cybersecurity & Networks) ──
    "CISSP": CertificationSpec(
        canonical="CISSP",
        title_ar="محترف أمن نظم معلومات معتمد",
        title_en="Certified Information Systems Security Professional",
        sectors=("cybersecurity", "it_systems"),
        is_license_gate=False,
        min_years_exp=5,
        prep_weeks_estimate=20,
        pattern=r"\bCISSP\b|Certified\s+Information\s+Systems\s+Security\s+Professional",
    ),
    "Security+": CertificationSpec(
        canonical="Security+",
        title_ar="كومبتيا سيكيورتي بلس",
        title_en="CompTIA Security+",
        sectors=("cybersecurity", "it_systems", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=8,
        pattern=r"(?:CompTIA\s+)?Security\s*\+|\bSec\s*\+",
    ),
    "Network+": CertificationSpec(
        canonical="Network+",
        title_ar="كومبتيا نتورك بلس",
        title_en="CompTIA Network+",
        sectors=("it_systems", "cybersecurity", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=6,
        pattern=r"(?:CompTIA\s+)?Network\s*\+|\bNet\s*\+",
    ),
    "CEH": CertificationSpec(
        canonical="CEH",
        title_ar="هاكر أخلاقي معتمد",
        title_en="Certified Ethical Hacker",
        sectors=("cybersecurity",),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"\bCEH\b|Certified\s+Ethical\s+Hacker",
    ),
    "CCNA": CertificationSpec(
        canonical="CCNA",
        title_ar="مساعد شبكات سيسكو معتمد",
        title_en="Cisco Certified Network Associate",
        sectors=("it_systems", "cybersecurity"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=10,
        pattern=r"\bCCNA\b|Cisco\s+Certified\s+Network\s+Associate",
    ),
    "CCNP": CertificationSpec(
        canonical="CCNP",
        title_ar="محترف شبكات سيسكو معتمد",
        title_en="Cisco Certified Network Professional",
        sectors=("it_systems", "cybersecurity"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=16,
        pattern=r"\bCCNP\b|Cisco\s+Certified\s+Network\s+Professional",
    ),
    "OSCP": CertificationSpec(
        canonical="OSCP",
        title_ar="محترف معتمد في اختبار الاختراق",
        title_en="Offensive Security Certified Professional",
        sectors=("cybersecurity",),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=18,
        pattern=r"\bOSCP\b|Offensive\s+Security\s+Certified\s+Professional",
    ),

    # ── حوكمة تقنية المعلومات وإدارة الخدمات (IT Governance & Service) ──
    "ITIL": CertificationSpec(
        canonical="ITIL",
        title_ar="إدارة خدمات تقنية المعلومات (آيتل)",
        title_en="Information Technology Infrastructure Library",
        sectors=("it_systems", "project_management", "operations_supplychain"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"\bITIL\b(?:\s+(?:[vV]?\d\s+)?(?:Foundation|Practitioner|Managing|certified|certification|certificate))?|شهادة\s+آيتل|ايتل",
    ),
    "COBIT": CertificationSpec(
        canonical="COBIT",
        title_ar="أهداف التحكم في المعلومات والتقنيات المرتبطة بها",
        title_en="Control Objectives for Information and Related Technologies",
        sectors=("it_systems", "legal_compliance"),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=6,
        pattern=r"\bCOBIT\b(?:\s+(?:5|2019))?|شهادة\s+كوبت",
    ),
    "Six Sigma": CertificationSpec(
        canonical="Six Sigma",
        title_ar="حزام ستة سيجما (أخضر / أسود)",
        title_en="Six Sigma (Green / Black Belt)",
        sectors=("operations_supplychain", "engineering_construction", "project_management"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"Six\s+Sigma(?:\s+(?:Green|Black|Yellow)\s+Belt)?|Lean\s+Six\s+Sigma|حزام\s+ستة\s+سيجما|لين\s+ستة\s+سيجما",
    ),

    # ── البيانات والذكاء الاصطناعي (Data & Analytics) ──
    "Power BI Data Analyst (PL-300)": CertificationSpec(
        canonical="Power BI Data Analyst (PL-300)",
        title_ar="محلل بيانات معتمد لمايكروسوفت باور بي آي",
        title_en="Microsoft Certified: Power BI Data Analyst Associate (PL-300)",
        sectors=("data_ai", "accounting", "operations_supplychain"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=6,
        pattern=r"\bPL[- ]?300\b|Power\s+BI\s+Data\s+Analyst|DA[- ]?100",
    ),
    "Azure Data Fundamentals (DP-900)": CertificationSpec(
        canonical="Azure Data Fundamentals (DP-900)",
        title_ar="أساسيات بيانات مايكروسوفت أزور",
        title_en="Microsoft Certified: Azure Data Fundamentals",
        sectors=("data_ai", "cloud_devops", "graduate"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=3,
        pattern=r"\bDP[- ]?900\b|Azure\s+Data\s+Fundamentals",
    ),
    "Azure Data Engineer (DP-203)": CertificationSpec(
        canonical="Azure Data Engineer (DP-203)",
        title_ar="مهندس بيانات مايكروسوفت أزور معتمد",
        title_en="Microsoft Certified: Azure Data Engineer Associate (DP-203)",
        sectors=("data_ai", "cloud_devops"),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=10,
        pattern=r"\bDP[- ]?203\b|Azure\s+Data\s+Engineer",
    ),
    "Tableau Desktop Specialist": CertificationSpec(
        canonical="Tableau Desktop Specialist",
        title_ar="أخصائي تابلوه المعتمد لسطح المكتب",
        title_en="Tableau Desktop Specialist",
        sectors=("data_ai", "marketing_growth"),
        is_license_gate=False,
        min_years_exp=0,
        prep_weeks_estimate=5,
        pattern=r"Tableau\s+(?:Desktop\s+)?Specialist|Tableau\s+Certified",
    ),

    # ── سلاسل الإمداد واللوجستيات (Supply Chain & Logistics) ──
    "CSCP": CertificationSpec(
        canonical="CSCP",
        title_ar="محترف معتمد في سلاسل الإمداد (APICS)",
        title_en="Certified Supply Chain Professional (APICS)",
        sectors=("operations_supplychain",),
        is_license_gate=False,
        min_years_exp=2,
        prep_weeks_estimate=14,
        pattern=r"\bCSCP\b|Certified\s+Supply\s+Chain\s+Professional",
    ),
    "CPIM": CertificationSpec(
        canonical="CPIM",
        title_ar="معتمد في إدارة الإنتاج والمخزون (APICS)",
        title_en="Certified in Planning and Inventory Management",
        sectors=("operations_supplychain",),
        is_license_gate=False,
        min_years_exp=1,
        prep_weeks_estimate=12,
        pattern=r"\bCPIM\b|Certified\s+in\s+Planning\s+and\s+Inventory\s+Management",
    ),

    # ── التراخيص النظامية السعودية الإلزامية (Saudi Statutory Licenses) ──
    "SCFHS": CertificationSpec(
        canonical="SCFHS",
        title_ar="تصنيف الهيئة السعودية للتخصصات الصحية",
        title_en="Saudi Commission for Health Specialties License",
        sectors=("healthcare_medical",),
        is_license_gate=True,
        min_years_exp=0,
        prep_weeks_estimate=8,
        pattern=r"\bSCFHS\b|الهيئة\s+السعودية\s+للتخصصات\s+الصحية|تصنيف\s+صحي|ترخيص\s+مزاولة\s+المهنة\s+الصحية",
    ),
    "SCE": CertificationSpec(
        canonical="SCE",
        title_ar="الاعتماد المهني للهيئة السعودية للمهندسين",
        title_en="Saudi Council of Engineers Professional Accreditation",
        sectors=("engineering_construction",),
        is_license_gate=True,
        min_years_exp=0,
        prep_weeks_estimate=4,
        pattern=r"\bSCE\b|الهيئة\s+السعودية\s+للمهندسين|اعتماد\s+المهندسين|عضوية\s+الهيئة\s+السعودية\s+للمهندسين",
    ),
    "Saudi Bar License": CertificationSpec(
        canonical="Saudi Bar License",
        title_ar="رخصة المحاماة (وزارة العدل / الهيئة السعودية للمحامين)",
        title_en="Saudi Bar License / Ministry of Justice Advocacy License",
        sectors=("legal_compliance",),
        is_license_gate=True,
        min_years_exp=0,
        prep_weeks_estimate=12,
        pattern=r"رخصة\s+محاماة|رخصة\s+المحاماة|الهيئة\s+السعودية\s+للمحامين|\bSaudi\s+Bar(?:\s+License)?\b|ترخيص\s+مزاولة\s+مهنة\s+المحاماة",
    ),
}

# Pre-compiled mapping for fast lookup
CERTIFICATION_COMPILED_PATTERNS: Dict[str, re.Pattern] = {
    name: re.compile(spec.pattern, re.IGNORECASE | re.UNICODE)
    for name, spec in CERTIFICATIONS_CATALOG.items()
}


# ─────────────────────────────────────────────────────────────────────────────
# 3. 18+ Role Families & Bridges Definition
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RoleFamilySpec:
    canonical: str
    name_ar: str
    name_en: str
    adjacent_families: Tuple[str, ...]
    common_roles: Tuple[str, ...]
    core_skills: Tuple[str, ...]


ROLE_FAMILIES_CATALOG: Dict[str, RoleFamilySpec] = {
    "accounting_finance": RoleFamilySpec(
        canonical="accounting_finance",
        name_ar="المحاسبة والمالية والاستثمار",
        name_en="Accounting, Finance & Investment",
        adjacent_families=("operations_supplychain", "legal_compliance", "data_ai"),
        common_roles=(
            "accountant", "senior accountant", "financial analyst", "internal auditor",
            "tax specialist", "finance manager", "controller", "treasury analyst",
            "محاسب", "محاسب عام", "محاسب مالي", "مدقق داخلي", "محلل مالي", "مدير مالي",
        ),
        core_skills=("ifrs", "vat", "socpa", "financial-reporting", "excel", "erp", "budgeting", "auditing"),
    ),
    "software_engineering": RoleFamilySpec(
        canonical="software_engineering",
        name_ar="هندسة البرمجيات والتطوير",
        name_en="Software Engineering & Development",
        adjacent_families=("data_ai", "cloud_devops", "product_management"),
        common_roles=(
            "software engineer", "frontend developer", "backend developer", "full stack developer",
            "mobile developer", "lead engineer", "tech lead",
            "مهندس برمجيات", "مطور برمجيات", "مطور ويب", "مطور فرونت اند", "مطور باك اند",
        ),
        core_skills=("python", "javascript", "typescript", "react", "sql", "git", "rest-api", "docker"),
    ),
    "data_ai": RoleFamilySpec(
        canonical="data_ai",
        name_ar="علوم البيانات والذكاء الاصطناعي وتحليل الأعمال",
        name_en="Data Science, AI & Business Intelligence",
        adjacent_families=("software_engineering", "accounting_finance", "product_management"),
        common_roles=(
            "data analyst", "data scientist", "data engineer", "bi developer", "ml engineer",
            "machine learning engineer", "artificial intelligence engineer", "business intelligence analyst",
            "محلل بيانات", "عالم بيانات", "مهندس بيانات", "محلل ذكاء أعمال", "مهندس تعلم آلي", "مهندس ذكاء اصطناعي",
        ),
        core_skills=("python", "sql", "power-bi", "tableau", "machine-learning", "statistics", "data-modeling"),
    ),
    "cloud_devops": RoleFamilySpec(
        canonical="cloud_devops",
        name_ar="الحوسبة السحابية وهندسة المنصات (DevOps)",
        name_en="Cloud Architecture & DevOps Engineering",
        adjacent_families=("software_engineering", "cybersecurity", "it_systems"),
        common_roles=(
            "devops engineer", "cloud architect", "site reliability engineer", "platform engineer",
            "مهندس ديف اوبس", "مهندس سحابي", "مهندس استقرار الأنظمة",
        ),
        core_skills=("aws", "azure", "kubernetes", "docker", "terraform", "ci-cd", "linux"),
    ),
    "cybersecurity": RoleFamilySpec(
        canonical="cybersecurity",
        name_ar="الأمن السيبراني وحماية المعلومات",
        name_en="Cybersecurity & Information Security",
        adjacent_families=("it_systems", "cloud_devops", "legal_compliance"),
        common_roles=(
            "security analyst", "soc analyst", "penetration tester", "security engineer", "ciso",
            "محلل أمن سيبراني", "مهندس أمن معلومات", "مختبر اختراق",
        ),
        core_skills=("cissp", "network-security", "soc", "siem", "vulnerability-assessment", "compliance"),
    ),
    "project_management": RoleFamilySpec(
        canonical="project_management",
        name_ar="إدارة المشاريع والبرامج ومكاتب PMO",
        name_en="Project & Program Management (PMO)",
        adjacent_families=("product_management", "operations_supplychain", "engineering_construction"),
        common_roles=(
            "project manager", "pmo analyst", "project coordinator", "scrum master", "program manager",
            "مدير مشروع", "منسق مشاريع", "أخصائي مكتب إدارة المشاريع", "مدير برامج",
        ),
        core_skills=("pmp", "agile", "scrum", "risk-management", "stakeholder-management", "budgeting"),
    ),
    "hr_recruitment": RoleFamilySpec(
        canonical="hr_recruitment",
        name_ar="الموارد البشرية واستقطاب المواهب",
        name_en="Human Resources & Talent Acquisition",
        adjacent_families=("operations_supplychain", "legal_compliance"),
        common_roles=(
            "hr specialist", "talent acquisition specialist", "hr generalist", "hr manager",
            "أخصائي موارد بشرية", "مسؤول توظيف", "أخصائي شؤون موظفين", "مدير موارد بشرية",
        ),
        core_skills=("recruitment", "talent-acquisition", "payroll", "labor-law", "shrm", "onboarding"),
    ),
    "health_safety_environment": RoleFamilySpec(
        canonical="health_safety_environment",
        name_ar="السلامة والصحة المهنية والبيئة (HSE)",
        name_en="Health, Safety & Environment (HSE)",
        adjacent_families=("engineering_construction", "operations_supplychain"),
        common_roles=(
            "hse officer", "safety engineer", "hse manager", "environmental specialist",
            "مسؤول سلامة وصحة مهنية", "مهندس سلامة", "أخصائي بيئة وسلامة", "مدير سلامة",
        ),
        core_skills=("nebosh", "osha", "risk-assessment", "incident-investigation", "iso-45001"),
    ),
    "operations_supplychain": RoleFamilySpec(
        canonical="operations_supplychain",
        name_ar="العمليات وسلاسل الإمداد واللوجستيات",
        name_en="Operations, Supply Chain & Logistics",
        adjacent_families=("project_management", "accounting_finance"),
        common_roles=(
            "supply chain specialist", "logistics coordinator", "procurement specialist", "operations manager",
            "أخصائي سلاسل إمداد", "منسق لوجستي", "أخصائي مشتريات", "مدير عمليات",
        ),
        core_skills=("procurement", "inventory-management", "logistics", "erp", "sap", "negotiation"),
    ),
    "marketing_growth": RoleFamilySpec(
        canonical="marketing_growth",
        name_ar="التسويق الرقمي والنمو والعلامة التجارية",
        name_en="Digital Marketing, Growth & Branding",
        adjacent_families=("product_management", "sales_business_dev", "design_creative"),
        common_roles=(
            "marketing specialist", "digital marketing manager", "growth marketer", "seo specialist",
            "content strategist", "marketing manager", "digital marketing specialist", "marketing executive",
            "أخصائي تسويق", "مدير تسويق", "مسؤول تسويق رقمي", "أخصائي نمو", "أخصائي تسويق رقمي",
        ),
        core_skills=("seo", "sem", "google-analytics", "social-media-marketing", "content-marketing", "copywriting", "campaign-management"),
    ),
    "legal_compliance": RoleFamilySpec(
        canonical="legal_compliance",
        name_ar="الشؤون القانونية والامتثال والحوكمة",
        name_en="Legal, Regulatory Compliance & Governance",
        adjacent_families=("accounting_finance", "hr_recruitment", "cybersecurity"),
        common_roles=(
            "legal counsel", "corporate counsel", "compliance officer", "legal specialist", "governance specialist",
            "corporate legal counsel", "legal advisor", "lawyer", "مستشار قانوني", "أخصائي امتثال", "محامي شركات", "أخصائي حوكمة", "محامي",
        ),
        core_skills=("compliance", "corporate-law", "contracts", "governance", "regulatory-affairs", "labor-law", "gdpr", "legal-research"),
    ),
    "product_management": RoleFamilySpec(
        canonical="product_management",
        name_ar="إدارة المنتجات الرقمية والابتكار",
        name_en="Product Management & Innovation",
        adjacent_families=("software_engineering", "project_management", "data_ai", "marketing_growth"),
        common_roles=(
            "product manager", "associate product manager", "senior product manager", "product owner", "head of product",
            "مدير منتج", "مالك منتج", "أخصائي منتجات",
        ),
        core_skills=("product-strategy", "user-research", "wireframing", "agile", "roadmapping", "kpis", "a-b-testing"),
    ),
    "engineering_construction": RoleFamilySpec(
        canonical="engineering_construction",
        name_ar="الهندسة المدنية والمعمارية والإنشاءات",
        name_en="Civil, Architectural & Construction Engineering",
        adjacent_families=("health_safety_environment", "project_management", "operations_supplychain"),
        common_roles=(
            "civil engineer", "mechanical engineer", "electrical engineer", "architect", "structural engineer", "site engineer",
            "مهندس مدني", "مهندس معماري", "مهندس ميكانيكا", "مهندس كهرباء", "مهندس موقع",
        ),
        core_skills=("autocad", "revit", "bcl", "structural-analysis", "site-supervision", "mep", "leed", "pmp"),
    ),
    "it_systems": RoleFamilySpec(
        canonical="it_systems",
        name_ar="أنظمة تقنية المعلومات والدعم الفني والشبكات",
        name_en="IT Infrastructure, Systems Administration & Support",
        adjacent_families=("cloud_devops", "cybersecurity", "software_engineering"),
        common_roles=(
            "system administrator", "network administrator", "it support specialist", "helpdesk specialist",
            "it coordinator", "it specialist", "it manager",
            "مسؤول نظم", "مسؤول شبكات", "دعم فني", "أخصائي تقنية معلومات", "فني حاسب", "مدير تقنية معلومات",
        ),
        core_skills=("active-directory", "windows-server", "linux", "cisco", "ccna", "networking", "itil", "troubleshooting"),
    ),
    "design_creative": RoleFamilySpec(
        canonical="design_creative",
        name_ar="التصميم الإبداعي وتجربة وواجهة المستخدم (UI/UX)",
        name_en="Design, Creative Arts & UI/UX",
        adjacent_families=("product_management", "software_engineering", "marketing_growth"),
        common_roles=(
            "ui designer", "ux designer", "product designer", "graphic designer", "art director", "motion designer", "ui/ux designer",
            "مصمم واجهات", "مصمم تجربة مستخدم", "مصمم جرافيك", "مخرج فني", "مصمم موشن",
        ),
        core_skills=("figma", "adobe-photoshop", "adobe-illustrator", "ui-ux", "wireframing", "prototyping", "design-systems"),
    ),
    "sales_business_dev": RoleFamilySpec(
        canonical="sales_business_dev",
        name_ar="المبيعات وتطوير الأعمال وإدارة الحسابات",
        name_en="Sales, Business Development & Account Management",
        adjacent_families=("marketing_growth", "operations_supplychain", "accounting_finance"),
        common_roles=(
            "sales manager", "business development specialist", "account executive", "account manager", "sales representative", "sales specialist",
            "مدير مبيعات", "مسؤول تطوير أعمال", "مسؤول مبيعات", "مدير حسابات", "أخصائي مبيعات",
        ),
        core_skills=("sales", "b2b", "negotiation", "crm", "salesforce", "lead-generation", "pipeline-management"),
    ),
    "education_training": RoleFamilySpec(
        canonical="education_training",
        name_ar="التعليم والتدريب وتصميم المناهج",
        name_en="Education, Academic Teaching & Instructional Design",
        adjacent_families=("hr_recruitment", "design_creative"),
        common_roles=(
            "instructor", "trainer", "teacher", "instructional designer", "lecturer", "academic coordinator",
            "معلم", "مدرب", "أستاذ جامعي", "مصمم تعليمي", "منسق أكاديمي",
        ),
        core_skills=("curriculum-development", "instructional-design", "training-delivery", "assessment", "e-learning", "lms"),
    ),
    "healthcare_medical": RoleFamilySpec(
        canonical="healthcare_medical",
        name_ar="الرعاية الصحية والتمريض والعلوم الطبية",
        name_en="Healthcare, Nursing & Medical Sciences",
        adjacent_families=("health_safety_environment", "education_training"),
        common_roles=(
            "nurse", "medical lab technologist", "pharmacist", "clinical specialist", "healthcare quality specialist",
            "ممرض", "أخصائي مختبر", "صيدلي", "أخصائي جودة صحية",
        ),
        core_skills=("patient-care", "infection-control", "pharmacology", "clinical-research", "healthcare-quality", "bls"),
    ),
}


# ─────────────────────────────────────────────────────────────────────────────
# 4. Helper extraction functions for unified pipeline
# ─────────────────────────────────────────────────────────────────────────────

def extract_certifications_from_text(text: str) -> list[dict[str, Any]]:
    """
    Extracts all recognized professional certifications from text with localized modality.
    Returns: list of dicts: {'canonical', 'title_ar', 'title_en', 'status', 'is_license_gate', 'snippet'}
    """
    if not text:
        return []
    results = []
    seen = set()
    for name, pattern in CERTIFICATION_COMPILED_PATTERNS.items():
        spec = CERTIFICATIONS_CATALOG[name]
        for match in pattern.finditer(text):
            if spec.canonical in seen:
                continue
            status, snippet = classify_token_window_modality(text, (match.start(), match.end()))
            if spec.is_license_gate and status in ("required", "hard_gate"):
                status = "hard_gate"
            results.append({
                "canonical": spec.canonical,
                "title_ar": spec.title_ar,
                "title_en": spec.title_en,
                "status": status,
                "is_license_gate": spec.is_license_gate,
                "min_years_exp": spec.min_years_exp,
                "prep_weeks_estimate": spec.prep_weeks_estimate,
                "snippet": snippet,
                "sectors": list(spec.sectors),
            })
            seen.add(spec.canonical)
            break
    return results


def resolve_role_family(role_text: str) -> Optional[RoleFamilySpec]:
    """Resolves a role title/query to its canonical role family using strict word boundaries."""
    if not role_text:
        return None
    role_norm = role_text.lower().strip()

    # 1. Exact match check against family keys and common roles
    for family_key, spec in ROLE_FAMILIES_CATALOG.items():
        if role_norm == family_key:
            return spec
        for role_alias in spec.common_roles:
            if role_norm == role_alias.lower().strip():
                return spec

    # 2. Match acronyms / short standalone titles with word boundaries
    short_acronym_map = {
        "it": "it_systems",
        "ai": "data_ai",
        "bi": "data_ai",
        "hr": "hr_recruitment",
        "hse": "health_safety_environment",
        "pmo": "project_management",
        "qa": "software_engineering",
        "ui": "design_creative",
        "ux": "design_creative",
        "ui/ux": "design_creative",
        "devops": "cloud_devops",
    }
    tokens = set(re.findall(r"[\w/]+", role_norm))
    for acr, fam_key in short_acronym_map.items():
        if acr in tokens:
            return ROLE_FAMILIES_CATALOG.get(fam_key)

    # 3. Match multi-word alias in role_norm with word boundaries
    for family_key, spec in ROLE_FAMILIES_CATALOG.items():
        for role_alias in spec.common_roles:
            alias_clean = role_alias.lower().strip()
            pat = r"(?<![\w\u0600-\u06FF])" + re.escape(alias_clean) + r"(?![\w\u0600-\u06FF])"
            if re.search(pat, role_norm):
                return spec

    # 4. If role_norm itself is a recognized multi-character word (>= 4 chars), match as word in alias
    if len(role_norm) >= 4:
        pat_norm = r"(?<![\w\u0600-\u06FF])" + re.escape(role_norm) + r"(?![\w\u0600-\u06FF])"
        for family_key, spec in ROLE_FAMILIES_CATALOG.items():
            for role_alias in spec.common_roles:
                if re.search(pat_norm, role_alias.lower()):
                    return spec

    # 5. Token overlap matching for composite role queries
    query_tokens = set(re.findall(r"[\w]+", role_norm))
    best_spec = None
    best_overlap = 0
    for family_key, spec in ROLE_FAMILIES_CATALOG.items():
        family_tokens = set(re.findall(r"[\w]+", family_key))
        for role_alias in spec.common_roles:
            family_tokens.update(re.findall(r"[\w]+", role_alias.lower()))
        for skill in spec.core_skills:
            family_tokens.update(re.findall(r"[\w]+", skill.lower()))
        overlap = len(query_tokens.intersection(family_tokens))
        if overlap > best_overlap and overlap >= 2:
            best_overlap = overlap
            best_spec = spec
    if best_spec:
        return best_spec

    return None


# ─────────────────────────────────────────────────────────────────────────────
# 5. Unified Skills Taxonomy & Arabic Translations
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SkillTaxonomySpec:
    canonical: str
    sector: str
    skill_type: str  # 'domain', 'tool', 'soft', 'methodology'
    learnability: str  # 'fast_learnable', 'moderate', 'deep_experiential'
    aliases_ar: Tuple[str, ...] = ()
    aliases_en: Tuple[str, ...] = ()


ARABIC_SKILL_TRANSLATIONS: Dict[str, str] = {
    "بايثون": "python",
    "جافا": "java",
    "جافاسكريبت": "javascript",
    "تايب سكريبت": "typescript",
    "رياكت": "react",
    "انغولار": "angular",
    "فيو": "vue",
    "دوكر": "docker",
    "كوبرنيتس": "kubernetes",
    "سيكوال": "sql",
    "اس كيو ال": "sql",
    "إس كيو إل": "sql",
    "اس كيو إل": "sql",
    "إس كيو ال": "sql",
    "قواعد بيانات sql": "sql",
    "قواعد بيانات سيكوال": "sql",
    "بوستجريس": "postgresql",
    "ماي سيكوال": "mysql",
    "اوراكل": "oracle",
    "ميكروسيرفس": "microservices",
    "الخدمات المصغرة": "microservices",
    "جيت": "git",
    "لينكس": "linux",
    "اكسل": "excel",
    "إكسل": "excel",
    "سوكبا": "socpa",
    "شيرم": "shrm",
    "نيبوش": "nebosh",
    "اوشا": "osha",
    "باور بي آي": "power-bi",
    "باور بي اي": "power-bi",
    "تابلوه": "tableau",
    "سيلزفورس": "salesforce",
    "ساب": "sap",
    "فيجما": "figma",
    "فوتوشوب": "adobe-photoshop",
    "اليستريتور": "adobe-illustrator",
    "اوتوكاد": "autocad",
    "ريفت": "revit",
    "ادارة المشاريع": "project-management",
    "إدارة المشاريع": "project-management",
    "تحليل البيانات": "data-analysis",
    "ذكاء الاعمال": "business-intelligence",
    "ذكاء الأعمال": "business-intelligence",
    "الامن السيبراني": "cybersecurity",
    "الأمن السيبراني": "cybersecurity",
    "سلاسل الامداد": "supply-chain",
    "سلاسل الإمداد": "supply-chain",
    "الموارد البشرية": "human-resources",
    "التسويق الرقمي": "digital-marketing",
    "تحسين محركات البحث": "seo",
    "ادارة المخاطر": "risk-management",
    "إدارة المخاطر": "risk-management",
    "تعلم الالة": "machine-learning",
    "تعلم الآلة": "machine-learning",
    "التعلم الآلي": "machine-learning",
    "الذكاء الاصطناعي": "artificial-intelligence",
    "الحوسبة السحابية": "cloud-computing",
    "نمذجة البيانات": "data-modeling",
    "النمذجة البيانية": "data-modeling",
    "إحصاء": "statistics",
    "احصاء": "statistics",
    "التحليل الإحصائي": "statistics",
    "تحليل إحصائي": "statistics",
    "تابلو": "tableau",
    "سيسكو": "cisco",
}

UNIFIED_SKILL_TAXONOMY: Dict[str, SkillTaxonomySpec] = {
    # Software & Cloud
    "cisco": SkillTaxonomySpec("cisco", "it_systems", "tool", "fast_learnable", ("سيسكو", "السيسكو")),
    "python": SkillTaxonomySpec("python", "software_engineering", "tool", "fast_learnable", ("بايثون",)),
    "javascript": SkillTaxonomySpec("javascript", "software_engineering", "tool", "fast_learnable", ("جافاسكريبت",)),
    "typescript": SkillTaxonomySpec("typescript", "software_engineering", "tool", "fast_learnable", ("تايب سكريبت",)),
    "react": SkillTaxonomySpec("react", "software_engineering", "tool", "fast_learnable", ("رياكت",)),
    "docker": SkillTaxonomySpec("docker", "cloud_devops", "tool", "fast_learnable", ("دوكر",)),
    "kubernetes": SkillTaxonomySpec("kubernetes", "cloud_devops", "tool", "moderate", ("كوبرنيتس",)),
    "microservices": SkillTaxonomySpec("microservices", "software_engineering", "methodology", "moderate", ("الخدمات المصغرة", "ميكروسيرفس")),
    "git": SkillTaxonomySpec("git", "software_engineering", "tool", "fast_learnable", ("جيت",)),
    "sql": SkillTaxonomySpec("sql", "data_ai", "tool", "fast_learnable", ("سيكوال",)),
    "postgresql": SkillTaxonomySpec("postgresql", "data_ai", "tool", "fast_learnable", ("بوستجريس",)),
    "aws": SkillTaxonomySpec("aws", "cloud_devops", "tool", "moderate"),
    "azure": SkillTaxonomySpec("azure", "cloud_devops", "tool", "moderate"),
    "terraform": SkillTaxonomySpec("terraform", "cloud_devops", "tool", "fast_learnable"),
    "linux": SkillTaxonomySpec("linux", "it_systems", "tool", "fast_learnable", ("لينكس",)),
    # Accounting & Finance
    "ifrs": SkillTaxonomySpec("ifrs", "accounting_finance", "domain", "moderate", ("معايير المحاسبة الدولية", "ايفرس")),
    "vat": SkillTaxonomySpec("vat", "accounting_finance", "domain", "fast_learnable", ("ضريبة القيمة المضافة", "فاط")),
    "socpa": SkillTaxonomySpec("socpa", "accounting_finance", "domain", "deep_experiential", ("سوكبا", "زمالة الهيئة")),
    "financial-reporting": SkillTaxonomySpec("financial-reporting", "accounting_finance", "domain", "deep_experiential", ("التقارير المالية",)),
    "excel": SkillTaxonomySpec("excel", "accounting_finance", "tool", "fast_learnable", ("اكسل", "إكسل")),
    "erp": SkillTaxonomySpec("erp", "operations_supplychain", "tool", "moderate", ("أنظمة تخطيط الموارد",)),
    "sap": SkillTaxonomySpec("sap", "operations_supplychain", "tool", "moderate", ("ساب",)),
    "budgeting": SkillTaxonomySpec("budgeting", "accounting_finance", "domain", "moderate", ("الموازنات", "إعداد الموازنة")),
    "auditing": SkillTaxonomySpec("auditing", "accounting_finance", "domain", "deep_experiential", ("التدقيق", "المراجعة الداخلية")),
    # Data & Analytics
    "power-bi": SkillTaxonomySpec("power-bi", "data_ai", "tool", "fast_learnable", ("باور بي آي", "باور بي اي")),
    "tableau": SkillTaxonomySpec("tableau", "data_ai", "tool", "fast_learnable", ("تابلوه", "تابلو")),
    "machine-learning": SkillTaxonomySpec("machine-learning", "data_ai", "domain", "deep_experiential", ("تعلم الآلي", "تعلم آلي", "التعلم الآلي", "تعلم الآلة")),
    "data-analysis": SkillTaxonomySpec("data-analysis", "data_ai", "domain", "moderate", ("تحليل البيانات",)),
    "data-modeling": SkillTaxonomySpec("data-modeling", "data_ai", "domain", "moderate", ("نمذجة البيانات", "النمذجة البيانية")),
    "statistics": SkillTaxonomySpec("statistics", "data_ai", "domain", "moderate", ("الإحصاء", "إحصاء", "احصاء", "التحليل الإحصائي", "تحليل إحصائي")),
    # Project & HR
    "agile": SkillTaxonomySpec("agile", "project_management", "methodology", "fast_learnable", ("أجايل", "المنهجية الرشيقة")),
    "scrum": SkillTaxonomySpec("scrum", "project_management", "methodology", "fast_learnable", ("سكروم",)),
    "pmp": SkillTaxonomySpec("pmp", "project_management", "domain", "deep_experiential", ("إدارة المشاريع الاحترافية",)),
    "risk-management": SkillTaxonomySpec("risk-management", "project_management", "domain", "moderate", ("إدارة المخاطر",)),
    "recruitment": SkillTaxonomySpec("recruitment", "hr_recruitment", "domain", "moderate", ("التوظيف", "استقطاب الكفاءات")),
    "talent-acquisition": SkillTaxonomySpec("talent-acquisition", "hr_recruitment", "domain", "moderate", ("استقطاب المواهب",)),
    "labor-law": SkillTaxonomySpec("labor-law", "hr_recruitment", "domain", "fast_learnable", ("نظام العمل السعودي", "قانون العمل")),
    "onboarding": SkillTaxonomySpec("onboarding", "hr_recruitment", "methodology", "fast_learnable", ("تأهيل الموظفين الجدد",)),
    # HSE & Operations
    "nebosh": SkillTaxonomySpec("nebosh", "health_safety_environment", "domain", "deep_experiential", ("نيبوش",)),
    "osha": SkillTaxonomySpec("osha", "health_safety_environment", "domain", "moderate", ("أوشا",)),
    "risk-assessment": SkillTaxonomySpec("risk-assessment", "health_safety_environment", "methodology", "fast_learnable", ("تقييم المخاطر",)),
    "incident-investigation": SkillTaxonomySpec("incident-investigation", "health_safety_environment", "domain", "moderate", ("التحقيق في الحوادث",)),
    "procurement": SkillTaxonomySpec("procurement", "operations_supplychain", "domain", "moderate", ("المشتريات",)),
    "inventory-management": SkillTaxonomySpec("inventory-management", "operations_supplychain", "domain", "moderate", ("إدارة المخزون",)),
    "logistics": SkillTaxonomySpec("logistics", "operations_supplychain", "domain", "moderate", ("اللوجستيات",)),
    # Marketing, Design & Legal
    "seo": SkillTaxonomySpec("seo", "marketing_growth", "tool", "fast_learnable", ("تحسين محركات البحث",)),
    "content-marketing": SkillTaxonomySpec("content-marketing", "marketing_growth", "domain", "fast_learnable", ("التسويق بالمحتوى",)),
    "social-media-marketing": SkillTaxonomySpec("social-media-marketing", "marketing_growth", "domain", "fast_learnable", ("التسويق عبر منصات التواصل",)),
    "compliance": SkillTaxonomySpec("compliance", "legal_compliance", "domain", "deep_experiential", ("الامتثال التنظيمي",)),
    "corporate-law": SkillTaxonomySpec("corporate-law", "legal_compliance", "domain", "deep_experiential", ("قانون الشركات",)),
    "figma": SkillTaxonomySpec("figma", "design_creative", "tool", "fast_learnable", ("فيجما",)),
    "adobe-photoshop": SkillTaxonomySpec("adobe-photoshop", "design_creative", "tool", "fast_learnable", ("فوتوشوب",)),
    "ui-ux": SkillTaxonomySpec("ui-ux", "design_creative", "domain", "moderate", ("واجهة وتجربة المستخدم",)),
    "sales": SkillTaxonomySpec("sales", "sales_business_dev", "domain", "moderate", ("المبيعات",)),
    "crm": SkillTaxonomySpec("crm", "sales_business_dev", "tool", "fast_learnable", ("أنظمة إدارة العملاء",)),
}

UNIFIED_SKILL_ALIASES: Dict[str, SkillTaxonomySpec] = {spec.canonical: spec for spec in UNIFIED_SKILL_TAXONOMY.values()}


def _normalize_arabic_skill_key(text: str) -> str:
    """Normalizes Arabic text by standardizing alef/hamza forms, taa marbuta,
    and removing diacritics / tatweel."""
    if not text:
        return ""
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)
    t = re.sub(r"[إأآٱ]", "ا", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"ى", "ي", t)
    return t.strip()


_ARABIC_SKILL_LOOKUP: Dict[str, str] = {}
for _k, _v in ARABIC_SKILL_TRANSLATIONS.items():
    _ck = _k.strip().lower()
    _norm_k = _normalize_arabic_skill_key(_ck)
    _ARABIC_SKILL_LOOKUP[_ck] = _v
    _ARABIC_SKILL_LOOKUP[_norm_k] = _v
    if _norm_k.startswith("ال") and len(_norm_k) > 3:
        _ARABIC_SKILL_LOOKUP[_norm_k[2:]] = _v
    else:
        _ARABIC_SKILL_LOOKUP["ال" + _norm_k] = _v

for _spec in UNIFIED_SKILL_TAXONOMY.values():
    for _alias_ar in _spec.aliases_ar:
        _ca = _alias_ar.strip().lower()
        _norm_a = _normalize_arabic_skill_key(_ca)
        _ARABIC_SKILL_LOOKUP[_ca] = _spec.canonical
        _ARABIC_SKILL_LOOKUP[_norm_a] = _spec.canonical
        if _norm_a.startswith("ال") and len(_norm_a) > 3:
            _ARABIC_SKILL_LOOKUP[_norm_a[2:]] = _spec.canonical
        else:
            _ARABIC_SKILL_LOOKUP["ال" + _norm_a] = _spec.canonical


def normalize_skill_slug(s: str) -> str:
    """Normalizes an Arabic or English skill string into a canonical taxonomy slug.
    Translates Arabic skills via ARABIC_SKILL_LOOKUP (handling definite article 'ال',
    hamza normalization, and aliases), invokes canonical_skill,
    and replaces spaces with hyphens to match UNIFIED_SKILL_TAXONOMY keys.
    """
    if not s or not isinstance(s, str):
        return ""
    clean = s.strip().lower()
    if clean in ARABIC_SKILL_TRANSLATIONS:
        clean = ARABIC_SKILL_TRANSLATIONS[clean]
    elif clean in _ARABIC_SKILL_LOOKUP:
        clean = _ARABIC_SKILL_LOOKUP[clean]
    else:
        norm_ar = _normalize_arabic_skill_key(clean)
        if norm_ar in _ARABIC_SKILL_LOOKUP:
            clean = _ARABIC_SKILL_LOOKUP[norm_ar]
        elif norm_ar.startswith("ال") and len(norm_ar) > 3 and norm_ar[2:] in _ARABIC_SKILL_LOOKUP:
            clean = _ARABIC_SKILL_LOOKUP[norm_ar[2:]]
        elif clean.startswith("ال") and len(clean) > 3 and clean[2:] in ARABIC_SKILL_TRANSLATIONS:
            clean = ARABIC_SKILL_TRANSLATIONS[clean[2:]]
    try:
        from cv_parser import canonical_skill
        clean = canonical_skill(clean)
    except Exception:
        pass
    slug = re.sub(r"[\s_]+", "-", clean.strip())
    if slug in UNIFIED_SKILL_TAXONOMY:
        return slug
    clean_no_hyphen = slug.replace("-", "")
    for k in UNIFIED_SKILL_TAXONOMY:
        if k == slug or k.replace("-", "") == clean_no_hyphen:
            return k
    return slug


def normalize_certification_name(raw_name: str) -> Optional[str]:
    """Matches a raw certification string against CERTIFICATION_COMPILED_PATTERNS.
    Returns canonical name if matched, else None.
    """
    if not raw_name or not isinstance(raw_name, str):
        return None
    raw_clean = raw_name.strip()
    if not raw_clean:
        return None
    for name, pattern in CERTIFICATION_COMPILED_PATTERNS.items():
        if pattern.search(raw_clean):
            return name
    return None



