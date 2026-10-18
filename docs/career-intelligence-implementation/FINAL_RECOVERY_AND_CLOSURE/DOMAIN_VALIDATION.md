# Domain Integrity & Semantic Model Validation

**Date:** 2026-10-18  
**Scope:** Validation of statutory licensing boundaries, Arabic taxonomy normalization, evidence tier semantics, and claim entailment.

---

## 1. Statutory Licensing & Professional Credentials (`FA-008`)

### A. Grounded Regulatory Boundary in Saudi Arabia
Statutory licensing gates (`G6`, setting `mandatory_gate_passed = False`) are restricted strictly to state-regulated practice professions:
1. **Healthcare Clinical:** `SCFHS` (Saudi Commission for Health Specialties).
2. **Licensed Professional Engineering:** `SCE` (Saudi Council of Engineers).
3. **Legal Regulatory / Litigation:** `Saudi Bar License` (Ministry of Justice / SBA).
4. **Statutory Public Auditing:** `SOCPA` (Saudi Organization for Chartered and Professional Accountants) — strictly enforced **only** on statutory audit/public accounting titles (e.g. `Statutory Auditor`, `Certified Public Accountant`, `External Auditor`).

### B. Prevention of Gate-Blocking on Corporate Finance
Non-audit corporate finance roles (`Financial Analyst`, `Budget Analyst`, `Treasury Analyst`, `Corporate Accountant`) are **never** gate-blocked with `G6`:
- `CPA`, `ACCA`, `CFA`, `CME-1`, and `SOCPA` (for corporate finance) are classified as high-value professional credentials (`G5` / recommended certifications), not legal gates to entry.
- Foreign credentials (`CPA`, `ACCA`) are recognized as international professional qualifications, but **not** treated as automatic Saudi statutory audit licensure.

### C. Executable Verification
```bash
python3 -m unittest tests.test_career_intelligence.TestFinalRemediationVerification.test_rem_203_gate_blocking_domain_isolation_and_cert_eligibility
```
**Result:** `Ran 1 test in 0.014s — OK`.
- Financial Analyst evaluated: `mandatory_gate_passed = True`.
- Statutory license recommendation correctly distinguishes legal mandates from employer preferences.

---

## 2. Arabic Taxonomy & Definite-Article Normalization (`FA-009`)

### A. Normalization Implementation
Located in `market_taxonomy.py`:
- `_normalize_arabic_skill_key(text)` standardizes alef/hamza forms (`[إأآٱ] -> ا`), taa marbuta (`ة -> ه`), yaa (`ى -> ي`), and strips diacritics/tatweel.
- `_ARABIC_SKILL_LOOKUP` indexes both prefixed (`ال`) and un-prefixed forms across `ARABIC_SKILL_TRANSLATIONS` and `UNIFIED_SKILL_TAXONOMY` aliases.
- `normalize_skill_slug(s)` accurately resolves definite-article variants:

| Input Text | Intermediate Normalization | Canonical Taxonomy Slug |
|---|---|---|
| `بايثون` | `بايثون` | `python` |
| `البايثون` | `بايثون` (stripped `ال`) | `python` |
| `إكسل` | `اكسل` (hamza normalized) | `excel` |
| `الاكسل` | `اكسل` (stripped `ال` + normalized) | `excel` |
| `سيسكو` | `سيسكو` | `cisco` |
| `السيسكو` | `سيسكو` (stripped `ال`) | `cisco` |

### B. Executable Verification
```bash
python3 -m unittest tests.test_career_intelligence.TestFinalRemediationVerification.test_rem_204_arabic_cv_readiness_and_cert_normalization
```
**Result:** `Ran 1 test in 0.026s — OK`.
- 100% Arabic Data Analyst CV readiness: **65%** (>= 60 threshold).
- Definite-article and bare-alef variants resolved to canonical slugs without loss of readiness signal.

---

## 3. Evidence Model Integrity & Milestone Lifecycle (`FA-005`)

### A. Evidence Tier Classification
In `career_engine.py`:
- **G1 (Confirmed & Evidenced Strength):** Strictly reserved for `verified_impact` and `verified_experience` backed by dated work history or elicited STAR evidence (Weight: `1.0`).
- **G3 (Learning Progress / Articulation):** Self-checked milestone completion skills (`completed_milestone_skills` / `experience_stated`) are mapped to G3 (Weight: `0.70`). They do not artificially inflate G1 count to 1.0.
- **G6 Preparation Milestones:** Under no circumstances inject licenses into `profile["certifications"]`.

### B. Reversal Provenance
- `profile["milestone_added_skills"]` tracks skills added solely due to milestone self-checking.
- Reversing a milestone to `todo` removes the skill from `profile["skills"]` if and only if it was added by a milestone, restoring exact prior state without permanent readiness inflation.
- `web_app.py` sets `roadmap.current_readiness = computed_readiness` unconditionally (removing `max()`), guaranteeing that Career Hub and Roadmap always display identical readiness scores.

---

## 4. Adversarial Claim Entailment & Anti-Hallucination Defense (`FA-010`)

### A. Multi-Layer Defense Architecture
In `cv_drafts.py`:
1. **Metric Extraction:** Regex `\d+(?:[.,]\d+)?` captures embedded numerals (`500k`, `10x`, `25%`, `٢٥٪`) across ASCII and Arabic-Indic digits. Any unevidenced metric returns `HALLUCINATED_METRIC`.
2. **Currency & Financial Verification:** Unevidenced currency symbols (`$`, `€`, `SAR`, `ر.س`) or outcome metrics trigger `HALLUCINATED_METRIC`.
3. **Technology Fabrication Defense:** All technical skills/tools in claims must be present in source evidence. Fabricating stacks (`Kubernetes and Terraform`) triggers `UNVERIFIED_CLAIM`.
4. **Scope & Architectural Fabrications:** Ungrounded claims (`real-time`, `global`, `fault-tolerant`, `mission-critical`) trigger `UNVERIFIED_CLAIM`.
5. **Seniority & Ownership Escalation:** Assisting/junior roles (`assisted`, `helped`, `shadowed`) cannot claim autonomous leadership (`led`, `managed`, `owned`, `designed`, `architected`).

### B. Executable Adversarial Results
Source evidence: `["Assisted senior engineer with Python scripts for internal team reporting."]`

```text
[Valid grounded paraphrase]      -> status=SUPPORTED, supported=True
[Leadership escalation]          -> status=UNVERIFIED_CLAIM, supported=False (led, managed)
[Ownership escalation]           -> status=UNVERIFIED_CLAIM, supported=False (designed, owned)
[Fabricated technology]          -> status=UNVERIFIED_CLAIM, supported=False (kubernetes, terraform)
[Fabricated business outcome]    -> status=HALLUCINATED_METRIC, supported=False (500)
[Fabricated qualitative scope]   -> status=UNVERIFIED_CLAIM, supported=False (global, real-time)
```
All adversarial mutations are prevented from returning `SUPPORTED`.
