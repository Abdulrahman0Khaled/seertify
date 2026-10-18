# Targeted Re-Audit — Remaining Blockers Preventing Final Acceptance

The following **7 items** remain blocking and must be resolved before the Career Intelligence platform can be accepted:

---

## Blocker 1 — `FA-003` (`REM-208`): Broken Frontend/Backend Contracts in Career Hub JS (`web_app.py`)
1. **`renderCareerRecommendations(recs)` (`web_app.py:7947-7991`):**
   - Reads `c.title || c.canonical_name` (`undefined`; backend returns `c.title_ar`, `c.title_en`, `c.certification`), rendering empty certification titles.
   - Reads `c.is_eligible !== false` (`undefined`; backend returns `c.candidate_eligible`), rendering green `"مؤهل للتقديم"` badges on ineligible certifications (`candidate_eligible: false`).
   - Reads `c.vendor`, `c.duration_weeks`, `c.cost`, `c.ineligibility_reason_ar` (`undefined`; backend returns `c.prep_weeks_estimate`, `c.rationale_ar`, `c.market_demand_percent`, `c.decision`).
   - Reads `recs.portfolio_projects` (`undefined`; backend returns `recs.proof_projects`) and inside the loop reads `p.title_ar`, `p.skills_practiced`, `p.time_commitment_hours`, `p.deliverable_ar` instead of `p.project_name_ar`, `p.recommended_tech_stack`, `p.estimated_hours`, `p.deliverable`, `p.rationale_ar`.
2. **`renderCareerGaps(gaps, targetRole)` (`web_app.py:7884-7937`):**
   - Hardcodes wrong category names on the G1–G7 summary badges (`G1: تراخيص`, `G5: مشاريع`, `G6: شهادات`, `G7: سوق`). Must use the canonical G1–G7 names (`G1: نقطة قوة مُثبتة`, `G2: مهارة مُعلنة بلا دليل`, `G3: خبرة مذكورة بلا أثر كمي`, `G4: مهارة كامنة أو قابلة للنقل`, `G5: فجوة مهارة قابلة للتعلم`, `G6: بوابة ترخيص نظامي إلزامي`, `G7: فجوة خبرة عميقة أو أقدمية`).
   - Checks `g.required !== false` instead of `g.modality === "required"`.
   - Renders the STAR elicitation button on all gaps (`G5`, `G6`, `G7`) instead of scoping it strictly to `G2`, `G3`, and `G4`.
3. **`renderCareerHub(data)` Pathway Cards (`web_app.py:7785-7805`):**
   - Reads `pData.description_ar` (`undefined`; backend returns `pData.strategic_rationale_ar`) and omits `pData.time_to_readiness_ar`, `pData.risk_level`, `pData.active_jobs_count`, and `pData.top_3_gaps`.
4. **`sendAdvisorMessage()` (`web_app.py:8325-8336`):**
   - Sets `btn.textContent = act.label || act`, which renders `"[object Object]"` when `act` is `{type, action_ar, action_en}` from `_deterministic_advisor_reply`.

---

## Blocker 2 — `FA-004` (`REM-209`): Broken Interactive CV Elicitation, Draft Creation & Diff Viewer (`web_app.py`, `cv_drafts.py`)
1. **STAR Elicitation Payload & Persistence (`web_app.py:8060-8068` & `3141-3205`):**
   - `submitElicitationAnswer()` sends `{skill_name, question, answer, target_role}` while `api_cv_elicit_answer` requires `{skill, user_answer}` (returning HTTP 400).
   - `api_cv_elicit_answer` (`web_app.py:3198`) calls `library.active()`, raising `AttributeError: 'CVLibrary' object has no attribute 'active'` (the correct method on `CVLibrary` is `library.active_cv(user["id"])`).
   - `_candidate_context()` (`web_app.py:1286, 1306`) rebuilds `career_graph = build_career_graph(...)` on every request from `profile["experience"]` / `active_cv`, wiping out the `verified_impact` upgrade made in `api_cv_elicit_answer` because `api_cv_elicit_answer` never appends the synthesized quantified bullet into `profile["experience"]` / `profile["experience_entries"]` (and `active_cv`).
2. **CV Draft Diff Viewer (`web_app.py:8104-8135` vs `cv_drafts.py:452-466`):**
   - `viewDraftDiff()` reads `data.diff`, `item.type === "addition"`, and `item.text`, whereas `CVDraftStore.diff()` returns `data.entries`, `item.status === "added"`, `item.line`, and `item.entailment`.
3. **Pathway CV Draft Creation (`web_app.py:8146-8166` vs `3295-3365`):**
   - `createNewPathDraft()` checks `if (data && data.success)` instead of `if (data && (data.ok || data.draft))`.
   - `POST /api/cv/drafts` (`web_app.py:3331-3342`) fails when no external AI key is configured instead of falling back deterministically to build a grounded pathway CV draft.

---

## Blocker 3 — `FA-008` (`REM-203`): Statutory Gate Logic Blocks Licensed Holders & Unregulated Roles (`market_taxonomy.py`, `career_engine.py`)
1. **Commercial/General Certifications Falsely Marked `is_license_gate=True`:**
   - In `market_taxonomy.py`, `CISSP` (`line 428`), `NEBOSH` (`line 372`), and `STEP` (`line 336`) have `is_license_gate=True`, falsely gate-blocking unregulated roles (`Security Analyst`, `System Administrator`, `Supply Chain Specialist`, `Instructor`) and contaminating `Civil Engineer` (`SCE` holder blocked by missing `NEBOSH`).
   - Only genuine statutory practice licenses should block readiness as `G6` statutory gates:
     - `healthcare_medical` -> `SCFHS`
     - `engineering_construction` -> `SCE`
     - `legal_compliance` -> `Saudi Bar License`
     - `accounting_finance` -> `SOCPA` (or `CPA` / `ACCA` as alternative professional accounting credentials where holding **any one** satisfies the gate).
2. **Multiple `G6` Alternatives Evaluated with `AND` Instead of `OR`:**
   - In `career_engine.py`, `categorize_gaps` and `compute_role_readiness` treat every `is_license_gate=True` certification in a sector as simultaneously mandatory (`AND`), so an Accountant holding `SOCPA` is still blocked by missing `CPA` and `ACCA`. Holding `SOCPA` (or any recognized equivalent statutory license for that role family) must satisfy the statutory gate (`gates_passed = True`).

---

## Blocker 4 — `FA-005` (`REM-207`): Milestone Completion Readiness Desynchronization (`web_app.py`, `career_roadmap.py`)
1. Completing a `G2` milestone (`G2:python`, `G2:sql`) appends `closed_item` to `profile["skills"]` where it already exists, resulting in `0` change to `compute_role_readiness` while `career_roadmaps.current_readiness` in SQLite jumps by `+6`, causing `/api/career/hub` `readiness.readiness_score` and `roadmap.current_readiness` to diverge.
2. Completing a `G6` milestone appends the license to `profile["skills"]` instead of `profile["certifications"]`.
3. When the user has an active CV in `CVLibrary`, `api_career_milestone_status` does not update the active CV record, so `_candidate_context` overwrites `profile` on the next request.
4. `roadmap.current_readiness` in SQLite must be synchronized with the recomputed `compute_role_readiness(career_graph, target_role)["readiness_score"]` (without fabricating fake CV work history bullets).

---

## Blocker 5 — `FA-010` (`REM-205`): Claim Entailment Accepts Unsupported Seniority & Word-Quantified Fabrications (`cv_drafts.py`)
1. `verify_claim_entailment` (`cv_drafts.py:322-415`) marks `"Spearheaded company-wide Python architecture and directed senior engineer team"` and `"Built Python reporting pipeline that doubled revenue and saved millions"` as `SUPPORTED` against `"Assisted senior engineer with Python scripts for internal reporting"`.
2. It must reject:
   - Unverified executive/leadership escalation verbs (`spearheaded`, `directed`, `architected`, `led`, `managed`, `headed`, `founded`, `قاد`, `أدار`, `أسس`, `ترأس`) when none of those leadership verbs appear in the source evidence.
   - Unverified non-numeric magnitude/outcome claims (`doubled`, `tripled`, `millions`, `billions`, `company-wide`, `enterprise-wide`, `ضعف`, `أضعاف`, `ملايين`, `مليارات`) when absent from the source evidence.
3. `CVDraftStore.create()` must run `verify_claim_entailment` on draft bullets at creation time and record any `entailment_warnings`.

---

## Blocker 6 — `FA-009` (`REM-204`): Remaining Arabic Skill & Certification Normalization Gaps (`market_taxonomy.py`)
1. `normalize_skill_slug('اس كيو ال')` and `'إس كيو إل'` return `'اس-كيو-ال'` instead of `'sql'`.
2. `normalize_certification_name('شهادة مدير مشاريع محترف')` (the official Arabic PMI title for `PMP`) returns `None` instead of `'PMP'`.

---

## Blocker 7 — `FA-001` (`REM-201`) & Section 8: Store Method Required `user` & Simulator SLA Assertion (`career_roadmap.py`, `tests/real_stack_e2e.cjs`, `web_app.py`)
1. `CareerIntelligenceStore.append_advisor_message` and `get_advisor_messages` (`career_roadmap.py:446,474`) still allow `user: Optional[str] = None`; `user: str` must be required and enforced (`if not user: raise PermissionError(...)`).
2. `tests/real_stack_e2e.cjs` Journey 10 must test cross-user `/api/career/advisor/chat` session hijacking (`403` + zero mutation).
3. `tests/real_stack_e2e.cjs:139` must assert `simRoundtrip < 500` (after warming or caching `_market_corpus()` in `web_app.py` so `/api/career/simulate-role` genuinely responds in `< 500ms`).

