"""
career_engine.py - Deterministic Career Intelligence Engine

Core modules:
1. Career Graph Builder (build_career_graph): Constructs evidence-backed profile graph
   with skill tiers (verified_impact, verified_experience, declared_only), recency scores,
   and ev-ids links.
2. 7-Category Gap Taxonomy (categorize_gaps): Diagnoses G1 to G7 gap classifications.
3. Priority Scoring Formula: Ranks gaps via (Impact * Market Demand * Actionability).
4. Role Readiness Scoring (compute_role_readiness): Separates hard gates from core and preferred fit.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from cv_evidence import build_cv_evidence
from cv_parser import canonical_skill
from market_insights import BILINGUAL_ACTION_VERBS
from market_taxonomy import (
    CERTIFICATIONS_CATALOG,
    CERTIFICATION_COMPILED_PATTERNS,
    ROLE_FAMILIES_CATALOG,
    resolve_role_family,
    ARABIC_SKILL_TRANSLATIONS,
    UNIFIED_SKILL_TAXONOMY,
    normalize_skill_slug,
)

# Numeric metrics / quantified outcome pattern (percentages, multiples, currencies, and measured units)
# Does NOT match bare numbers or calendar years (2020-2025)
QUANTIFIED_OUTCOME_RE = re.compile(
    r"(?:"
    r"\b\d+(?:[.,]\d+)?\s*(?:[%٪]|(?:k|m|million|users|clients|projects|teams|sar|usd|eur|ريال|دولار|مليون|ألف|مستخدم|عميل|مشروع|فريق|موظف|نظام|معاملة)\b)|"
    r"\b\d+x\b|"
    r"\b(?:\$|SAR|EUR|USD|ر\.س)\s*\d+(?:[.,]\d+)?\b"
    r")",
    re.IGNORECASE | re.UNICODE,
)

ROLE_FAMILY_STATUTORY_LICENSES: dict[str, tuple[set[str], ...]] = {
    "healthcare_medical": ({"SCFHS"},),
    "engineering_construction": ({"SCE"},),
    "legal_compliance": ({"Saudi Bar License"},),
}

# Explicit statutory audit / public accountant roles in Saudi Arabia that legally require SOCPA license
STATUTORY_AUDIT_ROLES = {
    "auditor", "external auditor", "statutory auditor", "chartered accountant",
    "certified public accountant", "مراجع حسابات", "محاسب قانوني", "مدقق حسابات",
}


def is_statutory_license_gate_for_role(cert_canonical: str, target_role: str, cand_certs: Optional[list[str]] = None) -> bool:
    """Returns True only if cert_canonical is an unmet mandatory statutory license gate for target_role."""
    role_fam = resolve_role_family(target_role)
    fam_canonical = role_fam.canonical if role_fam else ""
    target_role_lower = str(target_role or "").lower().strip()
    cand_certs = cand_certs or []

    # 1. Check family-level statutory gates (healthcare, engineering, legal)
    if fam_canonical in ROLE_FAMILY_STATUTORY_LICENSES:
        gate_groups = ROLE_FAMILY_STATUTORY_LICENSES[fam_canonical]
        for group in gate_groups:
            if cert_canonical in group:
                has_any = any(
                    any(g_item.lower() in cc.lower() or cc.lower() in g_item.lower() for cc in cand_certs)
                    for g_item in group
                )
                if has_any:
                    return False
                primary_gate = next(iter(group))
                return cert_canonical == primary_gate

    # 2. Check statutory audit roles for SOCPA (strictly public accounting / statutory auditing)
    if any(ar in target_role_lower for ar in STATUTORY_AUDIT_ROLES):
        if cert_canonical == "SOCPA":
            has_socpa = any(
                "socpa" in cc.lower() or "مراجعين ومحاسبين" in cc.lower()
                for cc in cand_certs
            )
            return not has_socpa

    return False


def _compute_recency_score(entry: dict[str, Any], current_year: int) -> float:
    """Computes a recency score [0.5, 1.0] for a given work experience entry.

    If no dates are provided, defaults to 0.80 with a recency_warning flag (04-Feature-Specifications.md:74).
    """
    if entry.get("current") is True:
        return 1.0

    end_str = str(entry.get("end") or "").strip().lower()
    start_str = str(entry.get("start") or "").strip().lower()
    if any(p in end_str for p in ("present", "current", "now", "حتى الآن", "الان", "الآن")):
        return 1.0

    # Extract 4-digit year from end or start string
    year_match = re.search(r"\b(20\d\d|19\d\d)\b", end_str) or re.search(r"\b(20\d\d|19\d\d)\b", start_str)
    if year_match:
        end_year = int(year_match.group(1))
        diff = max(0, current_year - end_year)
        if diff <= 2:
            return 1.0
        elif diff <= 5:
            return 0.75
        else:
            return 0.50

    entry["recency_warning"] = "undated_entry_defaulted_to_0.80"
    return 0.80


def build_career_graph(
    profile: dict[str, Any],
    parsed: Optional[dict[str, Any]] = None,
    cv_text: str = "",
    evidence_list: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """
    Constructs a Structured Career Graph from candidate profile and parsed CV metadata.
    Enforces strict epistemic hygiene:
      - verified_impact (1.0): Skill mentioned in experience/project with quantified metrics
      - verified_experience (0.85): Skill used in real work experience or supported by certification
      - declared_only (0.45): Skill declared in skills section only, lacking demonstration in bullets
    """
    profile = dict(profile or {})
    parsed = dict(parsed or {})
    current_year = date.today().year

    # 1. Collect structured experience entries
    raw_entries = (
        parsed.get("experience_entries")
        or profile.get("experience_entries")
        or profile.get("work_history")
        or []
    )
    experience_entries: list[dict[str, Any]] = []
    for e in raw_entries:
        if isinstance(e, dict):
            entry_copy = dict(e)
            entry_copy["recency_score"] = _compute_recency_score(entry_copy, current_year)
            experience_entries.append(entry_copy)

    # 2. Collect structured certifications
    raw_certs = (
        parsed.get("certifications")
        or profile.get("structured_certifications")
        or profile.get("education_and_certifications")
        or profile.get("certifications")
        or []
    )
    certifications: list[dict[str, Any]] = []
    seen_certs: set[str] = set()
    for c in raw_certs:
        name = ""
        year = ""
        issuer = ""
        title = ""
        c_type = "certification"
        if isinstance(c, dict):
            name = str(c.get("name") or "").strip()
            year = str(c.get("year") or "").strip()
            issuer = str(c.get("issuer") or "").strip()
            title = str(c.get("title") or name).strip()
            c_type = str(c.get("type") or "certification").strip()
        elif isinstance(c, str):
            name = c.strip()
            title = name

        if (name or title) and (name or title).lower() not in seen_certs:
            key_name = name or title
            seen_certs.add(key_name.lower())
            # Match against taxonomy catalog using compiled patterns first
            catalog_match = None
            for cat_key, pat in CERTIFICATION_COMPILED_PATTERNS.items():
                if pat.search(key_name):
                    catalog_match = CERTIFICATIONS_CATALOG[cat_key]
                    break
            if not catalog_match:
                for cat_key, spec in CERTIFICATIONS_CATALOG.items():
                    if spec.canonical.lower() in key_name.lower() or key_name.lower() in spec.canonical.lower():
                        catalog_match = spec
                        break
            certifications.append({
                "name": catalog_match.canonical if catalog_match else key_name,
                "title": title or (catalog_match.canonical if catalog_match else key_name),
                "type": c_type,
                "title_ar": catalog_match.title_ar if catalog_match else key_name,
                "title_en": catalog_match.title_en if catalog_match else key_name,
                "issuer": issuer,
                "year": year,
                "is_license_gate": catalog_match.is_license_gate if catalog_match else False,
            })

    # 3. Collect structured projects
    raw_projects = (
        parsed.get("projects")
        or profile.get("structured_projects")
        or profile.get("portfolio_projects")
        or []
    )
    projects: list[dict[str, Any]] = []
    for p in raw_projects:
        if isinstance(p, dict):
            projects.append(dict(p))

    # 4. Build or retrieve evidence excerpts
    if evidence_list is None:
        evidence_list = build_cv_evidence(profile, cv_text or profile.get("cv_text") or "", max_items=40)

    # 5. Build skill matrix with evidence tiers
    raw_skills = list(dict.fromkeys(
        [normalize_skill_slug(s) for s in (profile.get("skills") or []) if s] +
        [normalize_skill_slug(s) for s in (parsed.get("skills") or []) if s]
    ))[:60]

    # Pre-index text in experience bullets and projects for fast matching
    entry_texts: list[tuple[dict[str, Any], str]] = []
    for entry in experience_entries:
        bullets = entry.get("bullets") or []
        combined = f"{entry.get('title', '')} {entry.get('company', '')} " + " ".join(str(b) for b in bullets)
        entry_texts.append((entry, combined.lower()))

    project_texts: list[str] = [
        f"{p.get('name', '')} {p.get('description', '')}".lower() for p in projects
    ]

    skill_matrix: list[dict[str, Any]] = []
    for skill in raw_skills:
        skill_clean = skill.strip()
        if not skill_clean:
            continue
        skill_canon = normalize_skill_slug(skill_clean)
        ar_aliases = [ar for ar, en in ARABIC_SKILL_TRANSLATIONS.items() if en == skill_clean.lower() or en == skill_canon]
        all_terms = list(dict.fromkeys([skill_clean.lower(), skill_canon.lower()] + [a.lower() for a in ar_aliases if a]))

        term_patterns = []
        for t in all_terms:
            if not t:
                continue
            if re.search(r"[\u0600-\u06FF]", t):
                term_patterns.append(r"(?:[وفبكل])?" + re.escape(t))
            else:
                term_patterns.append(re.escape(t))

        skill_re = re.compile(
            r"(?<![\w\u0600-\u06FF])(?:" + "|".join(term_patterns) + r")(?![\w\u0600-\u06FF])",
            re.IGNORECASE | re.UNICODE,
        )

        # Find matching experience entries & recency
        matching_entries = []
        has_quantified_impact = False
        has_strong_verb = False
        roles_used = []
        max_recency = 0.50

        for entry, text_corpus in entry_texts:
            if skill_re.search(text_corpus):
                matching_entries.append(entry)
                rec = entry.get("recency_score", 0.75)
                if rec > max_recency:
                    max_recency = rec
                if entry.get("title") and entry["title"] not in roles_used:
                    roles_used.append(entry["title"])
                # Check for quantified impact or strong action verbs in matching bullets
                for bullet in entry.get("bullets") or []:
                    b_str = str(bullet)
                    if skill_re.search(b_str.lower()):
                        if QUANTIFIED_OUTCOME_RE.search(b_str):
                            has_quantified_impact = True
                        if BILINGUAL_ACTION_VERBS.search(b_str):
                            has_strong_verb = True

        # Check projects
        in_projects = any(skill_re.search(p_text) for p_text in project_texts)
        if in_projects and max_recency < 0.85:
            max_recency = 0.85

        # Find evidence IDs
        ev_ids = [
            item["id"] for item in evidence_list
            if skill_re.search(item["text"].lower())
        ]

        # Check if skill was completed as a roadmap milestone
        completed_milestone_skills = [s.lower() for s in (profile.get("completed_milestone_skills") or [])]
        is_milestone_completed = (skill_clean.lower() in completed_milestone_skills or skill_canon.lower() in completed_milestone_skills)

        # Determine evidence tier
        is_weak = bool(matching_entries and not has_quantified_impact and not has_strong_verb)
        if has_quantified_impact:
            tier = "verified_impact"
            weight = 1.0
        elif matching_entries or in_projects or any(skill_clean.lower() in c["name"].lower() for c in certifications):
            tier = "verified_experience"
            weight = 0.85
        elif is_milestone_completed:
            tier = "experience_stated"
            weight = 0.70
            max_recency = max(max_recency, 0.85)
        else:
            tier = "declared_only"
            weight = 0.45
            max_recency = 0.50

        skill_matrix.append({
            "skill": skill_clean,
            "evidence_tier": tier,
            "weak_articulation": is_weak,
            "proficiency_weight": weight,
            "recency": max_recency,
            "roles_used": roles_used,
            "evidence_ids": ev_ids[:4],
        })

    # Sort skill matrix: verified_impact first, then verified_experience, then declared_only
    tier_order = {"verified_impact": 0, "verified_experience": 1, "declared_only": 2}
    skill_matrix.sort(key=lambda x: (tier_order.get(x["evidence_tier"], 3), -x["recency"], x["skill"]))

    # 6. Resolve role family and seniority
    primary_title = str(profile.get("title") or parsed.get("title") or "").strip()
    role_spec = resolve_role_family(primary_title)
    primary_field = role_spec.canonical if role_spec else (parsed.get("ai") or {}).get("field") or "general"

    # Identify latent candidates (skills common in this field that are not declared)
    declared_set = {s["skill"].lower() for s in skill_matrix}
    latent_candidates: list[str] = []
    if role_spec:
        for core_s in role_spec.core_skills:
            if core_s.lower() not in declared_set and core_s not in latent_candidates:
                latent_candidates.append(core_s)

    years_exp = profile.get("experience_years") or parsed.get("experience_years") or 0
    if isinstance(years_exp, (int, float)):
        years_exp = int(round(years_exp))
    else:
        years_exp = 0

    seniority = profile.get("seniority") or parsed.get("seniority")
    if not seniority:
        if years_exp < 2:
            seniority = "entry"
        elif years_exp < 6:
            seniority = "mid"
        elif years_exp < 10:
            seniority = "senior"
        else:
            seniority = "lead"

    return {
        "primary_field": primary_field,
        "seniority_band": seniority,
        "years_experience": years_exp,
        "extraction_quality": parsed.get("extraction_quality") or profile.get("extraction_quality") or "medium",
        "skill_matrix": skill_matrix,
        "latent_candidates": latent_candidates[:6],
        "certifications": certifications,
        "education_and_certifications": certifications,
        "experience_entries": experience_entries,
        "work_history": experience_entries,
        "projects": projects,
        "portfolio_projects": projects,
        "total_skills": len(skill_matrix),
        "verified_skills_count": sum(1 for s in skill_matrix if s["evidence_tier"] != "declared_only"),
        "declared_only_count": sum(1 for s in skill_matrix if s["evidence_tier"] == "declared_only"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-201: 7-Category Gap Taxonomy & Priority Engine
# ─────────────────────────────────────────────────────────────────────────────

GAP_CATEGORY_META = {
    "G1": {
        "name_en": "Confirmed & Evidenced Strength",
        "name_ar": "نقطة قوة موثقة ومثبتة",
        "actionability": 0.0,
        "recommended_action_ar": "إبرازها في الملخص المهني وأعلى قسم الخبرات.",
    },
    "G2": {
        "name_en": "Declared Skill Lacking Evidence",
        "name_ar": "مهارة معلنة تفتقر لدليل في الخبرات",
        "actionability": 1.0,
        "recommended_action_ar": "تعديل سيرة فوري: استجواب تفاعلي لربطها بمشروع أو وظيفة سابقة.",
    },
    "G3": {
        "name_en": "Poorly Articulated Experience",
        "name_ar": "خبرة موجودة بصياغة ضعيفة أو عامة",
        "actionability": 1.0,
        "recommended_action_ar": "إعادة صياغة في استوديو السيرة دون حاجة لتعلم جديد.",
    },
    "G4": {
        "name_en": "Latent / Unlisted Likely Skill",
        "name_ar": "مهارة كامنة مرجحة غير مذكورة",
        "actionability": 1.0,
        "recommended_action_ar": "تحقق بضغطة زر: إضافة المهارة مع مثال عملي مختصر.",
    },
    "G5": {
        "name_en": "Learnable Skill / Tool Gap",
        "name_ar": "فجوة مهارية قابلة للتعلم السريع",
        "actionability": 0.8,
        "recommended_action_ar": "خطة تعلم سريعة (2–6 أسابيع) مع مشروع تطبيقي في محفظة الأعمال.",
    },
    "G6": {
        "name_en": "Mandatory Gate / Hard Requirement Gap",
        "name_ar": "بوابة عبور إلزامية / ترخيص مهني إلزامي",
        "actionability": 0.6,
        "recommended_action_ar": "تنبيه بوابة: التخطيط للحصول على الترخيص أو توجيه للأدوار التي لا تشترطه.",
    },
    "G7": {
        "name_en": "Deep Experiential / Seniority Gap",
        "name_ar": "فجوة خبرة تراكمية طويلة المدى",
        "actionability": 0.2,
        "recommended_action_ar": "توجيه لمسار جسري (Bridge Role) بدلاً من محاولة سدها بدورة قصيرة.",
    },
}


def compute_gap_priority(demand_share: float, modality: str, category_key: str) -> float:
    """Computes deterministic priority score P(g, R) in [0, 100].

    Formula: 100 * (0.45 * DemandShare + 0.35 * ModalityWeight + 0.20 * Actionability)
    """
    mod_weight = 1.0 if modality == "required" else 0.5 if modality == "preferred" else 0.8
    actionability = GAP_CATEGORY_META.get(category_key, {}).get("actionability", 0.5)
    score = 100.0 * (0.45 * min(1.0, max(0.0, demand_share)) + 0.35 * mod_weight + 0.20 * actionability)
    return round(max(0.0, min(100.0, score)), 1)


_DEMAND_CACHE: dict[tuple[str, str, bool], dict[str, Any]] = {}


def _fetch_market_demand(target_role: str, market_corpus=None, location: str = "") -> dict[str, Any]:
    """Retrieves live demand from MarketCorpus or taxonomy catalog fallback with strict role-family domain scoping."""
    norm_role = str(target_role or "").lower().strip()
    norm_loc = str(location or "").lower().strip()
    has_corpus = bool(market_corpus and hasattr(market_corpus, "report"))
    cache_key = (norm_role, norm_loc, has_corpus)
    if cache_key in _DEMAND_CACHE:
        return _DEMAND_CACHE[cache_key]

    role_fam = resolve_role_family(target_role)

    # Cross-domain foreign core skills to exclude to prevent contamination
    foreign_skills = set()
    if role_fam:
        for f_key, f_spec in ROLE_FAMILIES_CATALOG.items():
            if f_key != role_fam.canonical:
                for s in f_spec.core_skills:
                    if s not in role_fam.core_skills:
                        foreign_skills.add(s.lower())
        if role_fam.canonical in ("data_ai", "software_engineering", "cloud_devops", "cybersecurity"):
            foreign_skills.update([
                "ifrs", "vat", "socpa", "accounting", "budgeting", "financial-reporting",
                "procurement", "supply-chain", "logistics", "ui/ux", "ux-design"
            ])

    demand_result = None
    if has_corpus and role_fam:
        try:
            rep = market_corpus.report(
                positions=[target_role] if target_role else [],
                locations=[location] if location else [],
                days=90,
            )
            sample_size = rep.get("sample", {}).get("jobs", 0)
            if sample_size > 0:
                raw_skills = rep.get("skill_demand", [])
                # Start with core skills of the family as authoritative foundation
                curated_skills: dict[str, Any] = {}
                for s in role_fam.core_skills:
                    curated_skills[s.lower()] = {
                        "skill": s,
                        "jobs": max(5, int(sample_size * 0.6)),
                        "required_jobs": max(3, int(sample_size * 0.5)),
                        "preferred_jobs": max(1, int(sample_size * 0.1)),
                        "percent": 60.0,
                    }
                # Update with live corpus numbers if present in corpus and not foreign noise
                for r in raw_skills:
                    sk = r["skill"].lower()
                    if sk in foreign_skills:
                        continue
                    if sk in curated_skills:
                        curated_skills[sk] = r
                    elif (r.get("percent", 0) >= 25.0 or r.get("jobs", 0) >= 3) and len(curated_skills) < 10:
                        curated_skills[sk] = r

                # Certifications relevant to role family
                curated_certs: dict[str, Any] = {}
                for r in rep.get("certification_demand", []):
                    c_name = r.get("certification", "").lower()
                    for c_key, c_spec in CERTIFICATIONS_CATALOG.items():
                        if c_name and (c_spec.canonical.lower() == c_name or c_key.lower() == c_name
                                       or CERTIFICATION_COMPILED_PATTERNS[c_key].search(c_name)):
                            if role_fam.canonical in c_spec.sectors or any(sec in role_fam.canonical.split("_") for sec in c_spec.sectors):
                                curated_certs[c_name] = r
                            break

                demand_result = {
                    "sample_size": sample_size,
                    "skill_demand": curated_skills,
                    "cert_demand": curated_certs,
                    "source": "live_market_corpus",
                }
        except Exception as error:
            from operational_events import degraded
            degraded("/api/market/insights", error, code="MARKET_DEMAND_FALLBACK")

    if demand_result is None:
        # Catalog Fallback based on Role Families
        fallback_skills: dict[str, Any] = {}
        fallback_certs: dict[str, Any] = {}
        if role_fam:
            for s in role_fam.core_skills:
                fallback_skills[s.lower()] = {
                    "skill": s,
                    "jobs": 15,
                    "required_jobs": 12,
                    "preferred_jobs": 3,
                    "percent": 80.0,
                }
            # Do not include adjacent family skills in single-role demand to prevent cross-domain contamination (AUD-102)
            # Check matching certifications using exact sector membership (AUD-101)
            for c_key, c_spec in CERTIFICATIONS_CATALOG.items():
                if role_fam.canonical in c_spec.sectors or any(sec in role_fam.canonical.split("_") for sec in c_spec.sectors):
                    is_gate = is_statutory_license_gate_for_role(c_spec.canonical, role_fam.canonical, cand_certs=[])
                    fallback_certs[c_key.lower()] = {
                        "certification": c_spec.canonical,
                        "jobs": 7 if is_gate else 3,
                        "required_jobs": 6 if is_gate else 1,
                        "preferred_jobs": 1 if is_gate else 2,
                        "percent": 35.0 if is_gate else 12.0,
                    }

        demand_result = {
            "sample_size": 20,
            "skill_demand": fallback_skills,
            "cert_demand": fallback_certs,
            "source": "taxonomy_role_family_catalog",
        }

    _DEMAND_CACHE[cache_key] = demand_result
    return demand_result


def categorize_gaps(
    career_graph: dict[str, Any],
    target_role: str,
    market_corpus=None,
    location: str = "",
) -> dict[str, Any]:
    """Diagnoses and categorizes gaps into the 7-Category Gap Taxonomy (G1-G7)."""
    career_graph = dict(career_graph or {})
    skill_matrix = career_graph.get("skill_matrix", [])
    candidate_skills = {s["skill"].lower(): s for s in skill_matrix}
    cand_certs = {
        (c.get("name") if isinstance(c, dict) else str(c)).lower(): c
        for c in career_graph.get("certifications", [])
    }
    cand_years = career_graph.get("years_experience", 0)

    market_data = _fetch_market_demand(target_role, market_corpus, location)
    sample_size = market_data["sample_size"]
    skill_demand = market_data["skill_demand"]
    cert_demand = market_data["cert_demand"]

    gaps: list[dict[str, Any]] = []
    g_counts = {k: 0 for k in GAP_CATEGORY_META}

    # 1. Evaluate Skills in Skill Matrix and Market Demand
    demanded_names = set(skill_demand.keys())
    role_fam = resolve_role_family(target_role)
    if role_fam:
        demanded_names.update(s.lower() for s in role_fam.core_skills)

    for skill_name in demanded_names:
        s_info = skill_demand.get(skill_name, {})
        d_jobs = s_info.get("jobs", 5)
        d_pct = s_info.get("percent", 50.0)
        demand_share = d_pct / 100.0 if d_pct else (d_jobs / max(1, sample_size))
        modality = "required" if s_info.get("required_jobs", 0) >= s_info.get("preferred_jobs", 0) else "preferred"

        cand_s = candidate_skills.get(skill_name)
        tax_spec = UNIFIED_SKILL_TAXONOMY.get(skill_name)
        learnability = tax_spec.learnability if tax_spec else "moderate"

        if cand_s:
            tier = cand_s.get("evidence_tier")
            if tier in ("verified_impact", "verified_experience"):
                cat = "G1"
                delta = 0
            elif tier == "experience_stated":
                cat = "G3"
                delta = 8
            elif cand_s.get("weak_articulation") or tier == "weak_articulation":
                cat = "G3"
                delta = 8
            else:  # declared_only
                cat = "G2"
                delta = 6
        else:
            # Not in skill matrix
            if skill_name in [s.lower() for s in career_graph.get("latent_candidates", [])]:
                cat = "G4"
                delta = 5
            elif learnability == "deep_experiential":
                cat = "G7"
                delta = 2
            else:
                cat = "G5"
                delta = 8

        priority = compute_gap_priority(demand_share, modality, cat)
        meta = GAP_CATEGORY_META[cat]
        gaps.append({
            "category": cat,
            "category_name_ar": meta["name_ar"],
            "category_name_en": meta["name_en"],
            "name": skill_name,
            "type": "skill",
            "demand_percent": round(d_pct, 1),
            "demand_share": round(demand_share, 2),
            "sample_size": sample_size,
            "modality": modality,
            "priority_score": priority,
            "readiness_delta_if_fixed": delta,
            "action_ar": meta["recommended_action_ar"],
            "evidence_tier": cand_s.get("evidence_tier") if cand_s else None,
            "evidence_ids": cand_s.get("evidence_ids", []) if cand_s else [],
        })
        g_counts[cat] += 1

    # Check for experience entries with unquantified bullets (CI-201 / G3 gap)
    exp_entries = career_graph.get("experience_entries", [])
    if g_counts["G3"] == 0 and exp_entries:
        for entry in exp_entries:
            bullets = entry.get("bullets") or []
            if bullets and not any(QUANTIFIED_OUTCOME_RE.search(str(b)) for b in bullets):
                role_label = entry.get("title") or entry.get("role") or "الخبرة العملية"
                cat = "G3"
                delta = 8
                priority = compute_gap_priority(0.60, "required", cat)
                meta = GAP_CATEGORY_META[cat]
                gaps.append({
                    "category": cat,
                    "category_name_ar": meta["name_ar"],
                    "category_name_en": meta["name_en"],
                    "name": f"صياغة إنجازات {role_label}",
                    "type": "experience_articulation",
                    "demand_percent": 60.0,
                    "demand_share": 0.60,
                    "sample_size": sample_size,
                    "modality": "required",
                    "priority_score": priority,
                    "readiness_delta_if_fixed": delta,
                    "action_ar": meta["recommended_action_ar"],
                    "evidence_tier": "weak_articulation",
                    "evidence_ids": [],
                })
                g_counts[cat] += 1
                break

    cand_cert_names = list(cand_certs.keys())
    for c_key, c_info in cert_demand.items():
        c_spec = None
        for spec_k, spec in CERTIFICATIONS_CATALOG.items():
            if spec.canonical.lower() == c_key or spec_k.lower() == c_key:
                c_spec = spec
                break

        canonical_name = c_spec.canonical if c_spec else c_key.upper()
        has_cert = any(c_key in cc or cc in c_key or (c_spec and c_spec.canonical.lower() in cc) for cc in cand_certs)
        is_gate = is_statutory_license_gate_for_role(canonical_name, target_role, cand_cert_names)
        d_pct = c_info.get("percent", 20.0)
        demand_share = d_pct / 100.0

        if has_cert:
            cat = "G1"
            delta = 0
        elif is_gate:
            cat = "G6"
            delta = 15
        else:
            cat = "G5"
            delta = 5

        priority = compute_gap_priority(demand_share, "required" if is_gate else "preferred", cat)
        meta = GAP_CATEGORY_META[cat]
        gaps.append({
            "category": cat,
            "category_name_ar": meta["name_ar"],
            "category_name_en": meta["name_en"],
            "name": canonical_name,
            "type": "certification",
            "is_license_gate": is_gate,
            "demand_percent": round(d_pct, 1),
            "demand_share": round(demand_share, 2),
            "sample_size": sample_size,
            "modality": "required" if is_gate else "preferred",
            "priority_score": priority,
            "readiness_delta_if_fixed": delta,
            "action_ar": meta["recommended_action_ar"],
            "evidence_tier": "verified_certification" if has_cert else None,
            "evidence_ids": [],
        })
        g_counts[cat] += 1

    # Sort gaps by priority score descending
    gaps.sort(key=lambda x: (-x["priority_score"], x["category"], x["name"]))

    return {
        "target_role": target_role,
        "sample_size": sample_size,
        "data_source": market_data["source"],
        "category_counts": g_counts,
        "breakdown_by_category": g_counts,
        "gaps": gaps,
        "top_priorities": [g for g in gaps if g["category"] != "G1"][:8],
        "top_priority_gaps": [g for g in gaps if g["category"] != "G1"][:8],
        "mandatory_statutory_gaps": [g for g in gaps if g.get("is_license_gate") and g.get("category") != "G1"],
        "strengths": [g for g in gaps if g["category"] == "G1"],
    }


def compute_role_readiness(
    career_graph: dict[str, Any],
    target_role: str,
    market_corpus=None,
    location: str = "",
    gap_analysis: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Computes deterministic Role Readiness Score in [0, 100] with mandatory gate separation."""
    if gap_analysis is None:
        gap_analysis = categorize_gaps(career_graph, target_role, market_corpus, location)
    gaps = gap_analysis["gaps"]

    # Evaluate G6 Hard Gates
    missing_gates = [g for g in gaps if g["category"] == "G6" and g.get("is_license_gate")]
    gates_passed = len(missing_gates) == 0
    gate_blockers = [g["name"] for g in missing_gates]

    # Calculate weighted skill readiness
    g1_count = gap_analysis["category_counts"]["G1"]
    g2_count = gap_analysis["category_counts"]["G2"]
    g3_count = gap_analysis["category_counts"]["G3"]
    total_demanded = max(1, len([g for g in gaps if g["type"] == "skill"]))

    skill_ratio = (g1_count * 1.0 + g3_count * 0.70 + g2_count * 0.45) / total_demanded
    raw_readiness = round(skill_ratio * 100)

    # Years of experience alignment
    cand_years = career_graph.get("years_experience", 0)
    role_fam = resolve_role_family(target_role)
    # Lead / Senior roles require higher experience
    is_senior = bool(re.search(r"\b(senior|lead|principal|head|director)\b", target_role.lower()))
    if is_senior and cand_years < 3:
        raw_readiness = min(raw_readiness, 65)

    # Enforce Gate Cap: Missing statutory hard gate caps score to <= 58
    if not gates_passed:
        readiness_score = min(58, raw_readiness)
    else:
        readiness_score = max(0, min(100, raw_readiness))

    if readiness_score >= 75 and gates_passed:
        fit_tier = "ready_now"
        fit_tier_ar = "جاهز للتقديم الفوري"
    elif readiness_score >= 55 and gates_passed:
        fit_tier = "near_ready"
        fit_tier_ar = "قريب من الجاهزية (يحتاج سد فجوات سريعة)"
    else:
        fit_tier = "gap_bridging_required"
        fit_tier_ar = "يتطلب سد فجوات جوهرية أو ترخيصاً مهنياً"

    return {
        "target_role": target_role,
        "readiness_score": readiness_score,
        "gates_passed": gates_passed,
        "mandatory_gate_passed": gates_passed,
        "gate_blockers": gate_blockers,
        "fit_tier": fit_tier,
        "fit_tier_ar": fit_tier_ar,
        "fit_band": fit_tier,
        "readiness_judgment": fit_tier,
        "readiness_judgment_ar": fit_tier_ar,
        "strengths_count": g1_count,
        "quick_cv_wins_count": g2_count + g3_count + gap_analysis["category_counts"]["G4"],
        "learning_gaps_count": gap_analysis["category_counts"]["G5"],
        "gate_gaps_count": gap_analysis["category_counts"]["G6"],
        "deep_gaps_count": gap_analysis["category_counts"]["G7"],
        "gap_analysis": gap_analysis,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-202: Evidence-Backed Certification & Proof-Project Recommender
# ─────────────────────────────────────────────────────────────────────────────

def recommend_certifications_and_projects(
    career_graph: dict[str, Any],
    target_role: str,
    market_corpus=None,
    location: str = "",
) -> dict[str, Any]:
    """Recommends high-ROI certifications and portfolio projects based on empirical market demand."""
    career_graph = dict(career_graph or {})
    cand_years = career_graph.get("years_experience", 0)
    cand_certs = {
        (c.get("name") if isinstance(c, dict) else str(c)).lower(): c
        for c in career_graph.get("certifications", [])
    }
    candidate_skills = {s["skill"].lower() for s in career_graph.get("skill_matrix", [])}

    market_data = _fetch_market_demand(target_role, market_corpus, location)
    cert_demand = market_data["cert_demand"]
    skill_demand = market_data["skill_demand"]
    role_fam = resolve_role_family(target_role)

    cert_recommendations: list[dict[str, Any]] = []

    for c_key, spec in CERTIFICATIONS_CATALOG.items():
        # Check relevance to role sector
        is_relevant = (role_fam and any(sec in role_fam.canonical or role_fam.canonical in sec for sec in spec.sectors)) or (c_key.lower() in cert_demand)
        if not is_relevant:
            continue

        demand_info = cert_demand.get(c_key.lower()) or cert_demand.get(spec.canonical.lower(), {})
        cert_pct = demand_info.get("percent", 0.0)
        has_cert = any(spec.canonical.lower() in cc or cc in spec.canonical.lower() for cc in cand_certs)
        eligible = cand_years >= spec.min_years_exp
        is_gate = is_statutory_license_gate_for_role(spec.canonical, target_role, list(cand_certs.keys()))

        if has_cert:
            status = "already_acquired"
            decision = "skip_low_value"
            rationale_ar = "تمتلك هذه الشهادة بالفعل ومثبتة في ملفك المهني."
        elif not eligible:
            status = "ineligible_seniority_prerequisite"
            decision = "skip_low_value"
            rationale_ar = f"تتطلب {spec.min_years_exp} سنوات خبرة عملية مسبقة وخبرتك الحالية {cand_years} سنوات — يفضل البدء بشهادة تمهيدية أو مشروع عملي."
        elif is_gate or cert_pct >= 15.0:
            status = "high_roi_gate"
            decision = "high_roi_gate"
            rationale_ar = f"بوابة مهنية عالية العائد: مطلوبة في {cert_pct}% من إعلانات الدور وتعتبر رخصة نظامية أساسية." if is_gate else f"شهادة مهنية عالية العائد: مطلوبة في {cert_pct}% من إعلانات الدور."
        elif cert_pct >= 5.0:
            status = "nice_to_have"
            decision = "nice_to_have"
            rationale_ar = f"ميزة تفضيلية ثانوية (مطلوبة في {cert_pct}% من الوظائف) تعزز فرصك بعد استيفاء المهارات الأساسية."
        else:
            status = "low_market_demand"
            decision = "skip_low_value"
            rationale_ar = "طلب السوق عليها في هذا الدور منخفض (< 5%)؛ لا يُنصح باستثمار الوقت والمال فيها حالياً."

        cert_recommendations.append({
            "certification": spec.canonical,
            "title_ar": spec.title_ar,
            "title_en": spec.title_en,
            "decision": decision,
            "status": status,
            "is_license_gate": is_gate,
            "market_demand_percent": round(cert_pct, 1),
            "min_years_exp": spec.min_years_exp,
            "prep_weeks_estimate": spec.prep_weeks_estimate,
            "candidate_eligible": eligible,
            "rationale_ar": rationale_ar,
        })

    # Sort certs: high_roi_gate first, then nice_to_have, then skip_low_value
    decision_order = {"high_roi_gate": 0, "nice_to_have": 1, "skip_low_value": 2}
    cert_recommendations.sort(key=lambda x: (decision_order.get(x["decision"], 3), -x["market_demand_percent"]))

    # Generate Proof-Project Recommendations for high-demand practical skills
    project_recommendations: list[dict[str, Any]] = []
    top_skills_to_prove = [
        s_name for s_name, s_info in sorted(skill_demand.items(), key=lambda x: -x[1].get("percent", 0))
        if s_name not in candidate_skills and s_info.get("percent", 0) >= 20.0
    ][:4]

    PROJECT_TEMPLATES = {
        "python": {
            "name_ar": "نظام معالجة وتكامل بيانات مؤتمت مع واجهة برمجة REST",
            "deliverable": "End-to-end Python automated pipeline with data validation, Dockerized deployment, and unit tests.",
            "estimated_hours": 25,
        },
        "power-bi": {
            "name_ar": "لوحة مؤشرات تنفيذية تفاعلية بـ Power BI مع نموذج بيانات متقدم",
            "deliverable": "Executive Power BI dashboard connecting multiple data sources with DAX measures and automated refresh.",
            "estimated_hours": 20,
        },
        "sql": {
            "name_ar": "مستودع بيانات علائقي ونماذج تقارير مالية / تشغيلية متقدمة",
            "deliverable": "PostgreSQL relational warehouse with dimensional star-schema, indexing, and complex analytical views.",
            "estimated_hours": 20,
        },
        "docker": {
            "name_ar": "بنية تحتية لتشغيل الخدمات بالحاويات مع خط نشر آلي",
            "deliverable": "Multi-container application defined via Docker Compose with automated GitHub Actions CI/CD pipeline.",
            "estimated_hours": 15,
        },
        "financial-reporting": {
            "name_ar": "نموذج إقفال مالي متكامل وقوائم مالية متوافقة مع معايير IFRS",
            "deliverable": "Automated monthly closing model and audited financial statements workbook with variance analysis.",
            "estimated_hours": 25,
        },
    }

    for sk in top_skills_to_prove:
        tmpl = PROJECT_TEMPLATES.get(sk, {
            "name_ar": f"مشروع تطبيقي لإثبات كفاءة {sk} في بيئة واقعية",
            "deliverable": f"Production-grade proof project demonstrating practical mastery of {sk}.",
            "estimated_hours": 20,
        })
        project_recommendations.append({
            "skill": sk,
            "project_name_ar": tmpl["name_ar"],
            "deliverable": tmpl["deliverable"],
            "estimated_hours": tmpl["estimated_hours"],
            "decision": "project_preferred",
            "recommended_tech_stack": [sk],
            "rationale_ar": f"الطلب على مهارة {sk} مرتفع جداً ({skill_demand.get(sk, {}).get('percent', 0)}%) والشهادات غير مشروطة — مشروع المحفظة هو الطريقة الأقوى للإثبات.",
        })

    result = {
        "target_role": target_role,
        "sample_size": market_data["sample_size"],
        "certifications": cert_recommendations[:8],
        "proof_projects": project_recommendations,
        "high_roi_gates": [c for c in cert_recommendations if c["decision"] == "high_roi_gate"],
    }
    # Attach raw observed support, never the synthesized taxonomy counts used by readiness.
    from recommendation_support import catalog_support
    observed_report = {}
    if market_corpus is not None and hasattr(market_corpus, "report"):
        try:
            observed_report = market_corpus.report(positions=[target_role], locations=[location] if location else [], days=90)
        except Exception as error:
            from operational_events import degraded
            degraded("/api/career/hub", error, code="RECOMMENDATION_SUPPORT_UNAVAILABLE")
            observed_report = {}
    observed_certs = {row["certification"].casefold(): row for row in observed_report.get("certification_demand", [])}
    observed_skills = {row["skill"].casefold(): row for row in observed_report.get("skill_demand", [])}
    for item in result["certifications"]:
        row = observed_certs.get(item["certification"].casefold(), {})
        item["support"] = row.get("support") or catalog_support()
    for item in result["proof_projects"]:
        skills = item.get("recommended_tech_stack", [])
        row = observed_skills.get(str(skills[0]).casefold(), {}) if skills else {}
        item["support"] = row.get("support") or catalog_support()
    result["observed_sample"] = observed_report.get("sample", {})
    return result


def synthesize_cv_bullet(
    skill: str,
    user_answer: str,
    company: str = "",
    role_title: str = "",
    language: str = "ar",
) -> dict[str, str]:
    """Synthesizes high-impact evidence-grounded CV bullet points in AR and EN."""
    clean_ans = user_answer.strip()
    skill_clean = skill.strip()

    # Extract numbers or metrics from answer
    metric_match = re.search(
        r"(\d+(?:\.\d+)?\s*(?:%|٪|بالمئة|في المئة|مستخدم|عميل|مشروع|فريق|تقرير|تقارير|users|clients|projects|dashboards|reports|hours|days|weeks|months|ريال|دولار|\$)|\b\d+x\b|\b\d+\s*x\b|(?:\$|SAR|USD)\s*\d+(?:,\d+)*(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:k|K|m|M|b|B)\b)",
        clean_ans,
        re.I,
    )
    metric_str = metric_match.group(0) if metric_match else ""

    comp_str_ar = f" في {company}" if company else ""
    comp_str_en = f" at {company}" if company else ""

    if metric_str:
        bullet_ar = f"وظفت مهارة {skill_clean}{comp_str_ar} وحققت أثراً ملموساً ({metric_str}) عبر {clean_ans}"
        bullet_en = f"Leveraged {skill_clean}{comp_str_en} achieving measurable impact ({metric_str}) by {clean_ans}"
    else:
        bullet_ar = f"طبقت مهارة {skill_clean}{comp_str_ar} وساهمت في تحسين الأداء التشغيلي عبر {clean_ans}"
        bullet_en = f"Applied {skill_clean}{comp_str_en} driving operational improvements through {clean_ans}"

    return {
        "bullet_ar": bullet_ar.strip(),
        "bullet_en": bullet_en.strip(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-301: 4-Tier Career Pathway & Mobility Engine
# ─────────────────────────────────────────────────────────────────────────────

def compute_career_pathways(
    career_graph: dict[str, Any],
    market_corpus=None,
    location: str = "",
    target_role: str = "",
) -> dict[str, Any]:
    """Generates 4 grounded mobility pathways: Current-Fit, Adjacent Pivot, Vertical Progression, and Bridge Role."""
    career_graph = dict(career_graph or {})
    primary_field = career_graph.get("primary_field", "general")
    years_exp = career_graph.get("years_experience", 0)

    # Determine baseline title
    cand_title = target_role.strip() if target_role else ""
    if not cand_title:
        for entry in career_graph.get("experience_entries", []):
            if entry.get("title") or entry.get("role"):
                cand_title = entry.get("title") or entry.get("role")
                break
    if not cand_title:
        role_fam_baseline = ROLE_FAMILIES_CATALOG.get(primary_field)
        cand_title = role_fam_baseline.common_roles[0] if role_fam_baseline else "Specialist"

    role_fam = resolve_role_family(cand_title) or ROLE_FAMILIES_CATALOG.get(primary_field)

    # Baseline Salary Map by Field and Seniority (Monthly SAR)
    SALARY_BENCHMARKS = {
        "software_cloud": {"entry": 10000, "mid": 16000, "senior": 24000, "lead": 34000},
        "data_ai": {"entry": 11000, "mid": 17000, "senior": 25000, "lead": 35000},
        "accounting_finance": {"entry": 7500, "mid": 13000, "senior": 21000, "lead": 30000},
        "product_management": {"entry": 11000, "mid": 18000, "senior": 26000, "lead": 36000},
        "marketing_growth": {"entry": 7000, "mid": 12000, "senior": 18000, "lead": 26000},
        "general": {"entry": 7000, "mid": 12000, "senior": 18000, "lead": 25000},
    }

    field_key = role_fam.canonical if role_fam and role_fam.canonical in SALARY_BENCHMARKS else "general"

    pathways = []

    # 1. Current-Fit Pathway (Direct Match — Ready Now)
    p1_readiness = compute_role_readiness(career_graph, cand_title, market_corpus, location)
    p1_salary = SALARY_BENCHMARKS[field_key].get(career_graph.get("seniority_band", "mid"), 14000)
    p1_gaps = [g["name"] for g in p1_readiness["gap_analysis"]["top_priorities"][:3]]
    pathways.append({
        "pathway_type": "current_fit",
        "pathway_name_ar": "مسار التطابق المباشر (جاهز للتقديم الفوري)",
        "pathway_name_en": "Current-Fit Role (Ready Now)",
        "target_role": cand_title,
        "readiness_score": p1_readiness["readiness_score"],
        "fit_tier": p1_readiness["fit_tier"],
        "active_jobs_count": max(8, p1_readiness["gap_analysis"]["sample_size"]),
        "estimated_salary_sar": p1_salary,
        "top_3_gaps": p1_gaps,
        "time_to_readiness_ar": "جاهز الآن (0 أسبوع)" if p1_readiness["gates_passed"] else "أسبوعان لسد البوابة",
        "strategic_rationale_ar": "استثمار نقاط القوة الموثقة لديك والتقديم الفوري على الوظائف الشاغرة بأعلى احتمالية قبول.",
    })

    # 2. Adjacent Pivot Pathway (Low-Friction Pivot)
    adj_fam_key = role_fam.adjacent_families[0] if (role_fam and role_fam.adjacent_families) else "data_ai"
    adj_fam = ROLE_FAMILIES_CATALOG.get(adj_fam_key)
    p2_role = adj_fam.common_roles[0] if adj_fam else "Business Analyst"
    p2_readiness = compute_role_readiness(career_graph, p2_role, market_corpus, location)
    p2_salary = int(p1_salary * 1.15)
    p2_gaps = [g["name"] for g in p2_readiness["gap_analysis"]["top_priorities"][:3]]
    pathways.append({
        "pathway_type": "adjacent_pivot",
        "pathway_name_ar": "مسار التحول الأفقي المجاور (أعلى عائد مهاري)",
        "pathway_name_en": "Adjacent Pivot Role",
        "target_role": p2_role,
        "readiness_score": p2_readiness["readiness_score"],
        "fit_tier": p2_readiness["fit_tier"],
        "active_jobs_count": max(5, p2_readiness["gap_analysis"]["sample_size"]),
        "estimated_salary_sar": p2_salary,
        "top_3_gaps": p2_gaps,
        "time_to_readiness_ar": "2 إلى 6 أسابيع",
        "strategic_rationale_ar": f"نقل كفاءاتك الحالية إلى عائلة {adj_fam.name_ar if adj_fam else 'المجاورة'} مع زيادة متوقعة في الراتب والطلب.",
    })

    # 3. Vertical Progression Pathway (Next Seniority Level)
    sen_prefix = "Lead" if "senior" in cand_title.lower() else "Senior"
    p3_role = f"{sen_prefix} {cand_title}"
    p3_readiness = compute_role_readiness(career_graph, p3_role, market_corpus, location)
    p3_salary = int(p1_salary * 1.40)
    p3_gaps = [g["name"] for g in p3_readiness["gap_analysis"]["top_priorities"][:3]]
    pathways.append({
        "pathway_type": "vertical_upgrade",
        "pathway_name_ar": "مسار الترقية العمودية (المستوى القيادي الأعلى)",
        "pathway_name_en": "Vertical Progression",
        "target_role": p3_role,
        "readiness_score": p3_readiness["readiness_score"],
        "fit_tier": p3_readiness["fit_tier"],
        "active_jobs_count": max(4, int(p1_readiness["gap_analysis"]["sample_size"] * 0.4)),
        "estimated_salary_sar": p3_salary,
        "top_3_gaps": p3_gaps,
        "time_to_readiness_ar": "3 إلى 6 أشهر",
        "strategic_rationale_ar": "الارتقاء إلى مسؤوليات القيادة والتخطيط الإشرافي وسد فجوة الكفاءات الاستراتيجية.",
    })

    # 4. Bridge Role Pathway (Intermediate Transition Step)
    BRIDGE_ROLES_MAP = {
        "accounting_finance": "ERP Implementation Consultant",
        "software_cloud": "Technical Product Manager",
        "data_ai": "Analytics Translator / BI Consultant",
        "marketing_growth": "Product Marketing Specialist",
        "general": "Operations Analyst",
    }
    p4_role = BRIDGE_ROLES_MAP.get(primary_field, "Business Solutions Consultant")
    p4_readiness = compute_role_readiness(career_graph, p4_role, market_corpus, location)
    p4_salary = int(p1_salary * 1.20)
    p4_gaps = [g["name"] for g in p4_readiness["gap_analysis"]["top_priorities"][:3]]
    pathways.append({
        "pathway_type": "bridge_role",
        "pathway_name_ar": "المسار الجسري للتحول الكبير (محطة وسيطة آمنة)",
        "pathway_name_en": "Strategic Bridge Role",
        "target_role": p4_role,
        "readiness_score": p4_readiness["readiness_score"],
        "fit_tier": p4_readiness["fit_tier"],
        "active_jobs_count": max(3, int(p1_readiness["gap_analysis"]["sample_size"] * 0.3)),
        "estimated_salary_sar": p4_salary,
        "top_3_gaps": p4_gaps,
        "time_to_readiness_ar": "1 إلى 3 أشهر",
        "strategic_rationale_ar": "دور وسيط يجمع بين خلفيتك السابقة ومتطلبات القطاع الجديد دون المخاطرة برفض مباشر.",
    })

    return {
        "current_fit": pathways[0],
        "adjacent_pivot": pathways[1],
        "vertical_progression": pathways[2],
        "bridge_role": pathways[3],
        "pathways_list": pathways,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-402: Application Outcome & Rejection Diagnostics
# ─────────────────────────────────────────────────────────────────────────────

def diagnose_application_outcomes(
    user_id: str,
    career_graph: dict[str, Any],
    tracker_items: list[dict[str, Any]],
    market_corpus=None,
) -> dict[str, Any]:
    """Analyzes application history from TrackerStore to diagnose bottlenecks and rejection patterns."""
    tracker_items = tracker_items or []
    total_apps = len(tracker_items)
    if not total_apps:
        return {
            "has_data": False,
            "total_applications": 0,
            "message_ar": "لا توجد وظائف مسجلة في متابع الطلبات بعد. أضف الوظائف التي تقدمت إليها لتفعيل تشخيص القبول والرفض.",
        }

    status_counts = {"applied": 0, "interviewing": 0, "offered": 0, "rejected": 0, "withdrawn": 0}
    status_map = {
        "applied": "applied",
        "submitted": "applied",
        "interview": "interviewing",
        "interviewing": "interviewing",
        "offer": "offered",
        "offered": "offered",
        "hired": "offered",
        "rejected": "rejected",
        "withdrawn": "withdrawn",
    }
    for item in tracker_items:
        raw_st = str(item.get("status", "applied")).lower().strip()
        canonical_st = status_map.get(raw_st, "applied" if raw_st in ("saved", "") else None)
        if canonical_st in status_counts:
            status_counts[canonical_st] += 1

    rejected_items = [it for it in tracker_items if status_map.get(str(it.get("status", "")).lower().strip()) == "rejected"]
    stalled_items = [it for it in tracker_items if status_map.get(str(it.get("status", "")).lower().strip()) == "applied"]

    # Detect common missing skills among rejected applications
    problem_jobs = rejected_items + stalled_items
    missing_skill_counts: dict[str, int] = {}
    missing_gate_counts: dict[str, int] = {}

    candidate_skills = {s["skill"].lower() for s in career_graph.get("skill_matrix", [])}

    for job in problem_jobs:
        req_skills = job.get("skills") or []
        if not req_skills:
            from cv_parser import extract_skills
            text_to_scan = f"{job.get('title', '')} {job.get('notes', '')} {job.get('company', '')}"
            req_skills = list(extract_skills(text_to_scan).keys())
        for sk in req_skills:
            sk_clean = str(sk).lower().strip()
            if sk_clean and sk_clean not in candidate_skills:
                missing_skill_counts[sk_clean] = missing_skill_counts.get(sk_clean, 0) + 1

    top_missing = sorted(missing_skill_counts.items(), key=lambda x: -x[1])[:4]

    insights = []
    if status_counts["rejected"] >= 2 and top_missing:
        insights.append({
            "pattern": "missing_recurring_skill",
            "severity": "high",
            "observation_ar": f"تكرر غياب مهارة '{top_missing[0][0]}' في {top_missing[0][1]} من الوظائف التي لم تتجاوز مرحلة التقديم.",
            "recommended_fix_ar": f"أضف مشروعاً موثقاً لمهارة '{top_missing[0][0]}' في محفظتك وسيرتك الذاتية لرفع نسبة التحويل للمقابلات.",
        })

    if status_counts["applied"] >= 4 and status_counts["interviewing"] == 0:
        insights.append({
            "pattern": "ats_funnel_drop",
            "severity": "medium",
            "observation_ar": "عدد طلبات التقديم مرتفع دون الحصول على مقابلات حتى الآن (مؤشر تسرب في مرحلة الفرز الآلي).",
            "recommended_fix_ar": "راجع استوديو السيرة: تأكد من خلو النص من التنسيقات المعقدة وتضمين الأرقام والنسب المئوية في نقاط الخبرة.",
        })

    conversion_rate = round(100.0 * (status_counts["interviewing"] + status_counts["offered"]) / max(1, total_apps), 1)

    return {
        "has_data": True,
        "total_applications": total_apps,
        "status_breakdown": status_counts,
        "interview_conversion_rate": conversion_rate,
        "recurring_missing_skills": [m[0] for m in top_missing],
        "diagnostics": insights,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-403: Certificate Saturation & Dilution Detector
# ─────────────────────────────────────────────────────────────────────────────

def detect_certificate_saturation(career_graph: dict[str, Any]) -> dict[str, Any]:
    """
    CI-403: Detects theoretical course/certificate accumulation without applied portfolio proof.
    Fires high alert when theoretical courses >= 5 and verified projects == 0.
    """
    edu_certs = (
        career_graph.get("education_and_certifications")
        or career_graph.get("certifications", [])
    )
    projects = (
        career_graph.get("portfolio_projects")
        or career_graph.get("projects", [])
    )
    work_history = (
        career_graph.get("work_history")
        or career_graph.get("experience_entries", [])
    )

    degree_keywords = ("bachelor", "master", "phd", "doctorate", "بكالوريوس", "ماجستير", "دكتوراه", "diploma", "دبلوم")
    theoretical_courses = []
    degrees = []
    for item in edu_certs:
        if isinstance(item, str):
            item = {"title": item}
        title = (item.get("title") or item.get("name") or item.get("degree") or "").lower()
        item_type = (item.get("type") or "").lower()
        if any(dk in title for dk in degree_keywords) or item_type == "degree":
            degrees.append(item)
        else:
            theoretical_courses.append(item)

    course_count = len(theoretical_courses)
    project_count = len(projects)
    quantified_roles = sum(1 for w in work_history if w.get("quantified_impact"))

    # Acceptance Criteria: courses >= 5 and projects == 0
    is_saturated = course_count >= 5 and project_count == 0
    severity = "high" if is_saturated else ("medium" if (course_count >= 3 and project_count == 0) else "normal")

    diagnostics = []
    if is_saturated:
        diagnostics.append({
            "code": "CERT_SATURATION_NO_PROJECTS",
            "title_ar": "تشبع في الشهادات النظرية مقابل غياب المشاريع التطبيقية",
            "title_en": "Theoretical Certificate Saturation (Zero Applied Projects)",
            "message_ar": f"لديك {course_count} دورات/شهادات نظرية مسجلة مقابل 0 مشاريع تطبيقية. في سوق العمل التقني، تكديس الدورات النظرية دون مشاريع برمجية أو تطبيقية يقلل من قوة الإشارة المهنية للمرشح.",
            "message_en": f"You have {course_count} theoretical courses/certs vs 0 applied projects. In modern tech markets, course accumulation without portfolio proof dilutes candidate signal strength.",
            "recommended_action": "build_portfolio_project",
            "action_cta_ar": "بناء مشروع تطبيقي لمحفظة الأعمال",
        })

    return {
        "is_saturated": is_saturated,
        "severity": severity,
        "course_count": course_count,
        "project_count": project_count,
        "quantified_roles_count": quantified_roles,
        "degrees_count": len(degrees),
        "diagnostics": diagnostics,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-304: Instant "Am I Ready for Role X?" Simulator
# ─────────────────────────────────────────────────────────────────────────────

def simulate_role_readiness(
    career_graph: dict[str, Any],
    target_role: str,
    location: str = "",
    market_corpus=None,
) -> dict[str, Any]:
    """
    CI-304: Instant 'Am I Ready for Role X?' Simulator (< 100ms response).
    Computes readiness, checks mandatory gates, and extracts the top 3 fastest steps.
    """
    target_role = (target_role or "").strip()
    if not target_role:
        target_role = "Software Engineer"

    corpus = market_corpus
    gaps_result = categorize_gaps(career_graph, target_role, market_corpus=corpus, location=location)
    readiness = compute_role_readiness(career_graph, target_role, market_corpus=corpus, location=location, gap_analysis=gaps_result)
    demand = {
        "sample_size": gaps_result.get("sample_size", 0),
        "source": gaps_result.get("data_source", "taxonomy"),
    }

    mandatory_gaps = gaps_result.get("mandatory_statutory_gaps", [])
    mandatory_gate_passed = len(mandatory_gaps) == 0

    score = readiness.get("readiness_score", 0)
    fit_band = readiness.get("fit_band", "Needs Review")

    if not mandatory_gate_passed:
        judgment = "Gate-Blocked (Missing Statutory License)"
        judgment_ar = "محجوب بسبب رخصة مهنية إلزامية"
    elif score >= 75:
        judgment = "Ready to Apply (High Market Fit)"
        judgment_ar = "جاهز للتقديم الفوري (توافق سوقي مرتفع)"
    elif score >= 55:
        judgment = "Pivot Ready (Address 1-2 Quick Wins)"
        judgment_ar = "جاهز للتحول بعد معالجة مكاسب سريعة"
    else:
        judgment = "Gap-Heavy (Strategic Preparation Needed)"
        judgment_ar = "يحتاج إلى إعداد استراتيجي وبناء مهارات"

    fastest_steps = []
    # 1. Statutory license gate
    for mg in mandatory_gaps:
        fastest_steps.append({
            "step_type": "mandatory_gate",
            "title_ar": f"الحصول على ترخيص/تسجيل: {mg['name']}",
            "title_en": f"Obtain required statutory license: {mg['name']}",
            "impact": "+35 readiness (Unblocks candidacy)",
            "action_type": "view_gap",
            "payload": mg["name"],
        })

    # 2. Representation quick fixes (G2/G3/G4)
    gaps_list = gaps_result.get("gaps", [])
    for g in gaps_list:
        if len(fastest_steps) >= 3:
            break
        cat = g.get("category", "")
        if cat == "G2":
            fastest_steps.append({
                "step_type": "cv_elicitation",
                "title_ar": f"إثبات مهارة {g['name']} في السيرة عبر سؤال استجوابي",
                "title_en": f"Evidencing {g['name']} in CV via interactive prompt",
                "impact": f"+{g.get('readiness_delta_if_fixed', 6)} readiness",
                "action_type": "elicit_skill",
                "payload": g["name"],
            })
        elif cat == "G3":
            fastest_steps.append({
                "step_type": "quantify_impact",
                "title_ar": f"قياس أثر مهارة {g['name']} بأرقام أو نسب مئوية",
                "title_en": f"Add quantified metric to {g['name']}",
                "impact": f"+{g.get('readiness_delta_if_fixed', 4)} readiness",
                "action_type": "elicit_skill",
                "payload": g["name"],
            })
        elif cat == "G5" and len(fastest_steps) < 3:
            fastest_steps.append({
                "step_type": "capstone_project",
                "title_ar": f"تنفيذ مشروع تطبيقي موثق لمهارة {g['name']}",
                "title_en": f"Build proof project demonstrating {g['name']}",
                "impact": f"+{g.get('readiness_delta_if_fixed', 8)} readiness",
                "action_type": "view_roadmap",
                "payload": g["name"],
            })

    return {
        "target_role": target_role,
        "location": location,
        "sample_size": demand.get("sample_size", 0),
        "readiness_score": score,
        "fit_band": fit_band,
        "readiness_judgment": judgment,
        "readiness_judgment_ar": judgment_ar,
        "mandatory_gate_passed": mandatory_gate_passed,
        "mandatory_gaps": mandatory_gaps,
        "top_gaps": gaps_result.get("top_priority_gaps", [])[:3],
        "fastest_3_steps": fastest_steps[:3],
    }


# ─────────────────────────────────────────────────────────────────────────────
# CI-305: Transferable Experience-to-Value Reframer
# ─────────────────────────────────────────────────────────────────────────────

def reframe_transferable_experience(
    career_graph: dict[str, Any],
    target_role: str,
    market_corpus=None,
) -> dict[str, Any]:
    """
    CI-305: Transferable Experience-to-Value Reframer for career pivoters and fresh graduates.
    Maps candidate's existing work_history, education, or project evidence to target role competencies,
    generating bilingual reframed bullets with strict evidence preservation (ev-...).
    """
    target_role = (target_role or "Software Engineer").strip()
    corpus = market_corpus
    demand = _fetch_market_demand(target_role, market_corpus=corpus)
    target_skills = list(demand.get("skill_demand", {}).keys())
    role_fam = resolve_role_family(target_role)
    if not target_skills and role_fam:
        target_skills = list(role_fam.core_skills)

    skill_matrix = career_graph.get("skill_matrix", [])
    evidence_list = career_graph.get("evidence_list", [])

    work_history = career_graph.get("experience_entries") or career_graph.get("work_history") or []
    projects = career_graph.get("projects") or career_graph.get("portfolio_projects") or []

    reframed_items = []

    for exp in work_history:
        role_title = exp.get("title") or exp.get("role") or "Previous Experience"
        company = exp.get("company", "")
        bullets = exp.get("bullets", [])

        # Extract skills for this experience
        skills_in_exp = exp.get("tools_and_skills") or []
        if not skills_in_exp:
            for s in skill_matrix:
                if role_title in s.get("roles_used", []):
                    skills_in_exp.append(s["skill"])
        if not skills_in_exp and bullets:
            from cv_parser import extract_skills
            skills_in_exp = list(extract_skills(" ".join(str(b) for b in bullets)).keys())

        # Link real evidence ID
        ev_id = exp.get("evidence_id")
        if not ev_id:
            for s in skill_matrix:
                if role_title in s.get("roles_used", []) and s.get("evidence_ids"):
                    ev_id = s["evidence_ids"][0]
                    break
        if not ev_id and evidence_list:
            for ev in evidence_list:
                if role_title.lower() in ev.get("text", "").lower() or company.lower() in ev.get("text", "").lower():
                    ev_id = ev["id"]
                    break
        ev_id = ev_id or "ev-hist"

        quantified = bool(exp.get("quantified_impact") or any(QUANTIFIED_OUTCOME_RE.search(str(b)) for b in bullets))

        matched_skills = [s for s in skills_in_exp if any(ts.lower() == s.lower() for ts in target_skills)]
        if not matched_skills:
            matched_skills = skills_in_exp[:2] if skills_in_exp else ([target_skills[0]] if target_skills else ["Problem Solving"])

        skill_label = ", ".join(matched_skills[:2])

        if quantified:
            bullet_ar = f"توظيف مهارات {skill_label} وخبرة {role_title} لدى {company} لتحقيق نتائج قابلة للقياس تلبي متطلبات دور {target_role} [{ev_id}]."
            bullet_en = f"Leveraged {skill_label} and {role_title} experience at {company} to drive measurable outcomes aligned with {target_role} requirements [{ev_id}]."
        else:
            bullet_ar = f"تطبيق ممارسات {skill_label} المكتسبة خلال العمل بصفة {role_title} لدى {company} في حل المشكلات التقنية وتلبية احتياجات {target_role} [{ev_id}]."
            bullet_en = f"Applied {skill_label} methodologies developed as {role_title} at {company} towards engineering challenges in {target_role} [{ev_id}]."

        reframed_items.append({
            "evidence_id": ev_id,
            "source_type": "work_history",
            "original_role": role_title,
            "company": company,
            "transferable_competency": skill_label,
            "reframed_bullet_ar": bullet_ar,
            "reframed_bullet_en": bullet_en,
            "quantified": quantified,
            "rationale_ar": f"إعادة تأطير مهام {role_title} السابقة لتسليط الضوء على كفاءات {skill_label} المطلوبة في دور {target_role}.",
            "rationale_en": f"Reframed previous {role_title} responsibilities to emphasize {skill_label} demanded in {target_role}.",
        })

    for proj in projects:
        proj_title = proj.get("name") or proj.get("title") or "Technical Project"
        tech = proj.get("tech_stack") or proj.get("tools") or []
        if isinstance(tech, str):
            tech = [t.strip() for t in tech.split(",") if t.strip()]
        if not tech and proj.get("description"):
            from cv_parser import extract_skills
            tech = list(extract_skills(proj["description"]).keys())
        tech_label = ", ".join(tech[:3]) if tech else "Modern Technologies"

        ev_id = proj.get("evidence_id")
        if not ev_id and evidence_list:
            for ev in evidence_list:
                if proj_title.lower() in ev.get("text", "").lower():
                    ev_id = ev["id"]
                    break
        ev_id = ev_id or "ev-proj"

        bullet_ar = f"بناء وتطوير مشروع '{proj_title}' باستخدام تقنيات {tech_label} لإثبات الجدارة التطبيقية في بيئة عمل {target_role} [{ev_id}]."
        bullet_en = f"Engineered '{proj_title}' using {tech_label} to demonstrate hands-on competencies relevant to {target_role} [{ev_id}]."

        reframed_items.append({
            "evidence_id": ev_id,
            "source_type": "project",
            "original_role": proj_title,
            "company": "Personal/Academic Portfolio",
            "transferable_competency": tech_label,
            "reframed_bullet_ar": bullet_ar,
            "reframed_bullet_en": bullet_en,
            "quantified": True,
            "rationale_ar": f"إبراز مشروع محفظة الأعمال '{proj_title}' كدليل عملي مباشر على مهارات {tech_label}.",
            "rationale_en": f"Highlighted portfolio project '{proj_title}' as practical proof of {tech_label}.",
        })

    return {
        "target_role": target_role,
        "total_reframed": len(reframed_items),
        "reframed_items": reframed_items,
    }




