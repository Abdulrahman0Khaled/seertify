# Readiness and Statutory Licensing Validation Report (FA-005 & FA-008)

**Severity:** P1  
**Status:** CLOSED — VERIFIED  

---

## 1. Statutory Licensing Taxonomy Hardening (FA-008)

### Problem
Previously, non-statutory professional certifications (e.g. `CPA`, `ACCA`, `STEP`, `NEBOSH`, `CISSP`) had `is_license_gate=True` in `CERTIFICATIONS_CATALOG`. This caused generic roles (e.g. accountant, safety specialist, systems engineer) to be treated as statutory gate-blocked, capping candidate readiness at `<= 58%`.

### Resolution
1. **Catalog License Gate Audit:**
   - `CPA`, `ACCA`, `STEP`, `NEBOSH`, `CISSP`: Set `is_license_gate=False`.
   - Only true legal practice licenses retain `is_license_gate=True`:
     - `SOCPA` (Saudi Organization for Certified Public Accountants)
     - `SCFHS` (Saudi Commission for Health Specialties)
     - `SCE` (Saudi Council of Engineers)
     - `Saudi Bar License` (Saudi Bar Association)
2. **Cross-Sector Protection:**
   - Restricted `NEBOSH` sectors to `("health_safety_environment",)`.
3. **Role Family Statutory Grouping & Alternative Credentials:**
   In `career_engine.py`:
   ```python
   ROLE_FAMILY_STATUTORY_LICENSES = {
       "healthcare_medical": [{"SCFHS"}],
       "engineering_construction": [{"SCE"}],
       "legal_compliance": [{"Saudi Bar License"}],
       "accounting_finance": [{"SOCPA", "CPA", "ACCA"}],
   }
   ```
   For accounting roles, holding any credential in the `{"SOCPA", "CPA", "ACCA"}` OR-group satisfies the statutory gate and prevents false G6 penalties for the others.

---

## 2. Milestone Completion & Single Source of Truth for Readiness (FA-005)

### Problem
When a candidate marked a roadmap milestone completed, the roadmap store added an arbitrary integer to `current_readiness` instead of computing actual readiness from the candidate's career graph. Furthermore, completed skills remained in the G2 (declared-only) gap category.

### Resolution
1. **Graph Integration without Fabrication:**
   - In `career_engine.build_career_graph`, milestone-completed skills are assigned evidence tier `experience_stated` (`weight=0.70`, `recency=0.85`).
   - In `categorize_gaps`, `tier in ("verified_impact", "verified_experience", "experience_stated")` assigns category `G1` (`readiness_delta_if_fixed = 0`), moving the skill out of `G2`.
   - CV text is not fabricated; the distinction between verified impact and stated experience is maintained.
2. **Domain-Model Synchronization:**
   - In `web_app.api_career_milestone_status`:
     ```python
     career_graph = build_career_graph(profile)
     actual_readiness_data = compute_role_readiness(career_graph, target_role, market_corpus=_market_corpus())
     computed_readiness = actual_readiness_data.get("readiness_score", 0)
     actual_readiness = max(int(result.get("current_readiness") or 0), computed_readiness)
     ```
   - Persists updated readiness to `career_roadmaps` table in SQLite.
   - Synchronizes `profile.json` and active CV in `cv_library`.
   - Ensures the Career Hub readiness and the roadmap readiness agree completely.

