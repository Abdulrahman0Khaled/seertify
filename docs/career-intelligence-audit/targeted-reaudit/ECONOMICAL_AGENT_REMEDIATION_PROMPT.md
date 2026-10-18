# Mandatory Final Remediation Prompt for the Implementation Agent

## Mission

The Targeted Independent Remediation Re-Audit verified that **`FA-002`, `FA-006`, and `FA-007` are `CLOSED — VERIFIED`**, while **`FA-001`, `FA-005`, `FA-008`, `FA-009`, and `FA-010` are `PARTIALLY FIXED`** and **`FA-003` and `FA-004` remain `STILL OPEN`** due to concrete frontend/backend contract mismatches and domain-logic bugs.

Your mission is to apply the exact fixes below on branch `remediation/final-audit-closure`, verify every fix with unit tests and the real-stack Playwright Chromium E2E test suite (`tests/real_stack_e2e.cjs`), and close all 7 remaining blockers.

Do not invent new features or alter unrelated components.

---

## Task 1 — Close `FA-001` (`career_roadmap.py` & `tests/real_stack_e2e.cjs`)

1. **`career_roadmap.py` (`lines 446–495`):**
   - In `append_advisor_message(self, session_id: str, role: str, content: str, metadata: Optional[Dict[str, Any]] = None, user: Optional[str] = None) -> bool`:
     - Enforce that `user` is mandatory: if `not user or not str(user).strip(): raise PermissionError("user is required for advisor session access")`.
     - Always execute `SELECT messages_json FROM advisor_sessions WHERE id=? AND user=?` and `UPDATE advisor_sessions SET messages_json=?, updated_at=? WHERE id=? AND user=?`. Remove the `if user:` fallback branch that queries `WHERE id=?` without `user`.
   - In `get_advisor_messages(self, session_id: str, limit: int = 12, user: Optional[str] = None) -> List[Dict[str, Any]]`:
     - Enforce that `user` is mandatory: if `not user or not str(user).strip(): raise PermissionError("user is required for advisor session access")`.
     - Always execute `SELECT messages_json FROM advisor_sessions WHERE id=? AND user=?`. Remove the `else` branch that queries `WHERE id=?` without `user`.
   - Also clean up the duplicate `"conversation_history"` key in `ai_service.py:1206-1210`.
2. **`tests/real_stack_e2e.cjs` (Journey 10, `lines 243–257`):**
   - In addition to testing cross-user milestone tampering, have `attacker_user_999` send `POST /api/career/advisor/chat` with the primary test user's `session_id`.
   - Assert HTTP `403` and verify that the primary user's advisor session messages were not modified.

---

## Task 2 — Close `FA-008` (`market_taxonomy.py` & `career_engine.py`)

1. **Remove False `is_license_gate=True` from Non-Statutory Commercial/Language Certifications (`market_taxonomy.py`):**
   - Set `"is_license_gate": False` on:
     - `STEP` (`line 336`) — English proficiency exam, not a statutory license.
     - `NEBOSH` (`line 372`) — HSE certification; keep `"is_license_gate": False` (or restrict only if explicitly targeting an HSE officer role, NEVER blocking `engineering_construction` or `operations_supplychain`).
     - `CISSP` (`line 428`) — Commercial cybersecurity certification, not a statutory license.
     - `CPA` (`line 356`) and `ACCA` (`line 358`) — Set `"is_license_gate": False` on `CPA` and `ACCA` so `SOCPA` is the canonical Saudi statutory gate for `accounting_finance` (OR treat `SOCPA`, `CPA`, `ACCA` as an `OR`-group where holding **any one** of `{"SOCPA", "CPA", "ACCA"}` satisfies the `accounting_finance` statutory gate and suppresses `G6` for the others).
2. **Verify Positive & Negative Gate Behavior Across All 18 Role Families (`career_engine.py`):**
   - Only the 4 regulated role families may have `G6` statutory gates when unlicensed:
     - `healthcare_medical` -> `SCFHS`
     - `engineering_construction` -> `SCE`
     - `legal_compliance` -> `Saudi Bar License`
     - `accounting_finance` -> `SOCPA` (satisfied if candidate holds `SOCPA`, `CPA`, or `ACCA`)
   - All other 14 role families (`software_engineering`, `data_ai`, `cybersecurity`, `cloud_devops`, `it_systems`, `product_project`, `hr_people`, `sales_business`, `marketing_comms`, `operations_supplychain`, `Customer_support`, `executive_consulting`, `education_training`, `design_creative`) must have `gates_passed: True` and `G6 == []`.
   - Verify with unit tests that:
     - An `Accountant` holding `SOCPA` has `gates_passed: True` and `readiness_score > 58`.
     - A `Civil Engineer` holding `SCE` has `gates_passed: True` and `readiness_score > 58`.
     - A `Registered Nurse` holding `SCFHS` has `gates_passed: True` and `readiness_score > 58`.
     - A `Legal Counsel` holding `Saudi Bar License` has `gates_passed: True` and `readiness_score > 58`.

---

## Task 3 — Close `FA-009` (`market_taxonomy.py`)

1. In `_ARABIC_SKILL_SYNONYMS` (`market_taxonomy.py:255-285`):
   - Add `"اس كيو ال": "sql"`, `"إس كيو إل": "sql"`, `"اس كيو إل": "sql"`, `"قواعد بيانات sql": "sql"`.
2. In `CERTIFICATIONS_CATALOG` (`market_taxonomy.py:345` for `PMP` and `normalize_certification_name`):
   - Add `"شهادة مدير مشاريع محترف"`, `"مدير مشاريع محترف"`, and `"إدارة المشاريع الاحترافية"` to `PMP` aliases/names so `normalize_certification_name("شهادة مدير مشاريع محترف")` returns `"PMP"`.

---

## Task 4 — Close `FA-010` (`cv_drafts.py` & `web_app.py`)

1. **Strengthen `verify_claim_entailment(claim_text, evidence_snippets)` (`cv_drafts.py:322-415`):**
   - Keep the existing numeric digit check.
   - Add **unverified leadership/scope escalation detection**:
     - Define escalation tokens: `{"spearheaded", "directed", "architected", "headed", "founded", "vp", "chief", "executive", "company-wide", "enterprise-wide", "قاد", "أدار", "أسس", "ترأس", "المدير التنفيذي"}`.
     - If `claim_text` contains any escalation token that is NOT present in `combined_evidence` (and `combined_evidence` does not contain a synonymous leadership verb like `led`, `managed`, `directed`, `architected`, `spearheaded`, `قاد`, `أدار`), return `{"status": "UNVERIFIED_CLAIM", "supported": False, ...}`.
   - Add **non-numeric magnitude/outcome fabrication detection**:
     - Define magnitude tokens: `{"doubled", "tripled", "quadrupled", "millions", "billions", "hundreds", "thousands", "revenue", "profit", "ضعف", "أضعاف", "ملايين", "مليارات", "أرباح", "إيرادات"}`.
     - If `claim_text` contains any magnitude token that is NOT present in `combined_evidence`, return `{"status": "UNVERIFIED_CLAIM", "supported": False, ...}`.
2. **Run Entailment Verification on Draft Creation (`cv_drafts.py` & `web_app.py`):**
   - In `CVDraftStore.create()`, run `verify_claim_entailment` across the draft bullets against the base evidence and store `entailment_warnings` (and `entailment_summary`) on the saved draft record.

---

## Task 5 — Close `FA-005` (`web_app.py` & `career_roadmap.py`)

1. In `api_career_milestone_status` (`web_app.py:3245-3292`):
   - Inspect the gap prefix in `closes_gap` (e.g. `cat_prefix, closed_item = closes_gap.split(":", 1)`):
     - If `cat_prefix == "G6"` (or `closed_item` is a certification): add `closed_item` to `profile["certifications"]` (and `structured_certifications`), NOT `profile["skills"]`.
     - If `cat_prefix in ("G2", "G3", "G4", "G5")`: add `closed_item` to `profile["skills"]` if not present, AND record `closed_item` in `profile.setdefault("completed_milestone_skills", [])` (a list of skills where the user completed a roadmap proof milestone).
   - In `career_engine.py` (`build_career_graph`), if a skill is in `profile.get("completed_milestone_skills", [])` and its current evidence tier is `declared_only` (`0.35`) or absent, upgrade its `evidence_tier` in `skill_matrix` to `"experience_stated"` (`0.65`, with source `"roadmap_milestone"`) — without fabricating fake CV work history bullets!
   - If the user has an active CV in `CVLibrary` (`active_cv = library.active_cv(user["id"])`), also update `active_cv`'s profile fields (`library.update_cv_profile` or `save_profile`) so `_candidate_context(user)` does not overwrite `profile.json` with stale `active_cv` data on the next request.
   - Recompute `new_readiness = compute_role_readiness(career_graph, target_role)["readiness_score"]` and persist `new_readiness` into `career_roadmaps.current_readiness` in SQLite so `/api/career/hub`'s `readiness.readiness_score` and `roadmap.current_readiness` match **exactly**.

---

## Task 6 — Close `FA-003` & `FA-004` (`web_app.py` Frontend/Backend Contracts)

Fix all 7 frontend/backend mismatches in `web_app.py`:

1. **`renderCareerRecommendations(recs)` (`web_app.py:7939-7992`):**
   - **Certifications (`lines 7947-7965`):**
     - Read title from `c.title_ar || c.title_en || c.certification || c.title || c.canonical_name || ""`.
     - Read eligibility from `const isElig = (c.candidate_eligible !== undefined) ? Boolean(c.candidate_eligible) : (c.is_eligible !== false);`.
     - When `!isElig`, display `c.rationale_ar || c.ineligibility_reason_ar || "نقص متطلبات الخبرة"`.
     - Display `c.category || c.vendor || "عام"`, `c.prep_weeks_estimate || c.duration_weeks || 4`, and `c.market_demand_percent ? (c.market_demand_percent + "% طلب السوق") : (c.cost || "متوسط")`.
   - **Proof Projects (`lines 7972-7991`):**
     - Read `const projs = recs.proof_projects || recs.portfolio_projects || [];`.
     - Inside the loop, read:
       - Title: `p.project_name_ar || p.project_name_en || p.title_ar || p.title || ""`
       - Hours: `p.estimated_hours || p.time_commitment_hours || 12`
       - Skills/Gaps: `p.recommended_tech_stack || p.closes_gaps || p.skills_practiced || []`
       - Deliverable: `p.deliverable || p.rationale_ar || p.deliverable_ar || p.description_ar || ""`

2. **`renderCareerGaps(gaps, targetRole)` (`web_app.py:7884-7937`):**
   - Fix `catNames` (`lines 7889-7895`) to the canonical G1–G7 names:
     - `G1: "G1: نقطة قوة مُثبتة"`
     - `G2: "G2: مهارة مُعلنة بلا دليل"`
     - `G3: "G3: خبرة مذكورة بلا أثر كمي"`
     - `G4: "G4: مهارة كامنة أو قابلة للنقل"`
     - `G5: "G5: فجوة مهارة قابلة للتعلم"`
     - `G6: "G6: بوابة ترخيص نظامي إلزامي"`
     - `G7: "G7: فجوة خبرة عميقة أو أقدمية"`
   - Fix modality check (`line 7919`): `const isReq = g.modality ? (g.modality === "required") : (g.required !== false);`.
   - Scope the `"استخراج أدلة الإنجاز (STAR)"` button (`line 7929`) so it is rendered **only** when `["G2", "G3", "G4"].includes(cat)`.

3. **`renderCareerHub(data)` Pathway Cards (`web_app.py:7785-7805`):**
   - Read rationale from `pData.strategic_rationale_ar || pData.description_ar || ""`.
   - Render `pData.time_to_readiness_ar`, `pData.risk_level`, `pData.active_jobs_count`, and `pData.top_3_gaps`.

4. **`sendAdvisorMessage()` Action Pills (`web_app.py:8325-8336`):**
   - Read label from `const actLabel = (typeof act === "string") ? act : (act.action_ar || act.label || act.action_en || act.title || "");`.
   - Set `btn.textContent = actLabel;` so it never renders `"[object Object]"`.

5. **STAR Elicitation Wiring (`web_app.py:8060-8068` & `3141-3205`):**
   - In `submitElicitationAnswer()` (`line 8063`), send both `skill: skillName, skill_name: skillName, user_answer: answer, answer: answer, question: question, target_role: roleTitle`.
   - In `api_cv_elicit_answer()` (`line 3146`), accept `skill = (payload.get("skill") or payload.get("skill_name") or "").strip()` and `user_answer = (payload.get("user_answer") or payload.get("answer") or "").strip()`.
   - Fix line `3198`: replace `active_cv = library.active()` with the existing `CVLibrary` active record lookup (`library.active_cv(user["id"])` or iterating `library.list_cvs(user["id"])` where `is_active` is True), and persist the newly synthesized quantified bullet into `profile["experience"]` and `profile["experience_entries"]` (as well as the active CV record if one exists) so that subsequent `_candidate_context` calls preserve the `verified_impact` (`G1`) tier!

6. **CV Draft Diff Viewer (`web_app.py:8104-8135`):**
   - In `viewDraftDiff(draftId)`, read `const diffLines = data.entries || data.diff || [];`.
   - Inside the loop (`lines 8121-8129`), support both schemas:
     - `const isAdd = (item.status === "added" || item.type === "addition");`
     - `const lineText = item.line || item.text || "";`
     - `const entailStatus = (item.entailment && item.entailment.status) || item.entailment_status || "SUPPORTED";`

7. **Pathway CV Draft Creation (`web_app.py:8146-8166` & `3295-3365`):**
   - In `createNewPathDraft()` (`line 8159`), check `if (data && (data.ok || data.success || data.draft))`.
   - In `api_cv_drafts_create()` (`web_app.py:3331-3342`), when AI is disabled or `ai_res.get("ok")` is False, do **not** return a 400/502 failure: instead build a deterministic pathway-tailored CV draft using the candidate's grounded `profile`, `reframe_transferable_experience`, and `CVDraftStore.create()`, returning `{"ok": True, "draft": draft, "fallback": True}`.

---

## Task 7 — Fix Simulator Performance (`< 500ms` SLA) & E2E Assertion (`web_app.py` & `tests/real_stack_e2e.cjs`)

1. In `web_app.py`, cache the `MarketCorpus` instance (or its role demand tables) across requests and reuse `profile["career_graph"]` in `_candidate_context` when already computed, so `/api/career/simulate-role` responds in `< 500ms`.
2. In `tests/real_stack_e2e.cjs:139`, add an actual assertion `assert(simRoundtrip < 500, \`Simulator exceeded 500ms SLA: \${simRoundtrip}ms\`);` and expand the E2E journeys to assert:
   - Non-empty certification titles and accurate eligibility badges in `#careerCertRecommendationsList`.
   - Non-empty proof projects in `#careerProjectRecommendationsList`.
   - Submitting the STAR elicitation modal (`submitElicitationAnswer`) succeeds (`HTTP 200`) and updates the DOM.
   - Creating a CV draft (`createNewPathDraft`) and opening its diff modal (`viewDraftDiff`) renders non-empty diff entries with entailment badges.

