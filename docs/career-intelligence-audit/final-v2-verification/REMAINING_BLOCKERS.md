# Remaining Blockers — Final V2 Targeted Re-Audit

All items below are mandatory blockers preventing formal acceptance.

---

## Blocker 0 (`P0` — Critical Boot & Import Failure): `web_app.py` Truncated on Disk at Line 7597
- **Location:** `web_app.py:3899–7597` (`512,033` bytes on disk; ends with `... [truncated for diff preview]`).
- **Symptom:** `SyntaxError: unterminated triple-quoted string literal (detected at line 7597)` when importing `web_app` or running `python3 -m unittest tests/test_career_intelligence.py`.
- **Required Fix:** Restore the full `HTML_TEMPLATE` (recoverable from `__pycache__/web_app.cpython-312.pyc` constant + `git show HEAD:web_app.py` footer) and verify `python3 -m py_compile web_app.py` succeeds on disk.

---

## Blocker 1 (`P1` — `FA-008` & `FA-009` Test Suite & Production Failure): Live `MarketCorpus` Contamination and `_DEMAND_CACHE` Key Collision
- **Location:** `career_engine.py:424-488` (`_fetch_market_demand`).
- **Symptom:** Running the full `python3 -m unittest tests/test_career_intelligence.py` fails on `test_rem_203` (`'ifrs' unexpectedly found in Data Analyst demand`) and `test_rem_204` (`Arabic Data Analyst readiness 12 < 60`).
- **Root Causes:**
  1. `_DEMAND_CACHE` (`line 428`) keys only on `(norm_role, norm_loc)` without distinguishing `market_corpus is None` vs live `MarketCorpus`.
  2. When `market_corpus` is provided (`lines 433-450`), `market_corpus.report(positions=[target_role])` returns up to 49 unfiltered skills (including single-occurrence noise and cross-domain skills like `ifrs`, `accounting`, `budgeting`, `procurement`, `supply-chain`, `ui/ux`) without scoping to `role_fam.core_skills` / relevant domain skills or applying a minimum frequency threshold.
- **Required Fix:**
  1. Include `bool(market_corpus)` (or corpus identity) in `_DEMAND_CACHE` key.
  2. In `_fetch_market_demand`, filter or scope `live_market_corpus` skill/certification demand against the resolved role family's domain (`role_fam.core_skills` or high-frequency role-specific skills excluding unrelated domain skills) so that `"Data Analyst"` demand in production does not include accounting/finance/supply-chain noise (`ifrs`, `vat`, `socpa`, `budgeting`, `procurement`) and an Arabic Data Analyst CV achieves `>= 60` readiness both with and without `market_corpus`.

---

## Blocker 2 (`P1` — `FA-005`): Readiness & Evidence Model Violations on Milestone Completion and Reversal
- **Locations:** `web_app.py:3346-3415`, `career_engine.py:277-291, 534, 690`, `career_roadmap.py:361-378`.
- **Defects:**
  1. **Statutory License Fabrication (`web_app.py:3346-3358`):** Completing a `G6` preparation milestone (`"Preparing for SOCPA certification gate"`, `"Preparing for SCFHS certification gate"`) injects the statutory license into `profile["certifications"]` and sets `gates_passed = True`.
  2. **Unverified Skill Promotion to `G1` (`career_engine.py:277-291, 534, 690`):** Self-checked roadmap milestones are given `evidence_tier = "experience_stated"`, classified into **`G1` (`Confirmed & Evidenced Strength`)** at `line 534`, and weighted at **`1.0`** (`g1_count * 1.0`) in `compute_role_readiness`.
  3. **Readiness Desynchronization (`web_app.py:3405`):** `actual_readiness = max(int(result.get("current_readiness") or 0), computed_readiness)` causes `roadmap.current_readiness` (`16%` / `9%`) to diverge from `/api/career/hub`'s `readiness_score` (`7%` / `4%`).
  4. **Incomplete Reversal (`web_app.py:3369-3383`):** Reversing a `G5` milestone to `"todo"` removes the skill from `completed_milestone_skills` but leaves it in `profile["skills"]`, permanently inflating readiness (`1% -> 9% -> 3%`).
- **Required Fix:**
  1. Never add a statutory license (`G6`) to `profile["certifications"]` upon completing a preparation milestone; licenses may only be added via explicit profile/CV certification evidence.
  2. Do not classify self-checked milestone skills (`completed_milestone_skills`) into `G1` with `1.0` weight unless backed by elicited STAR evidence or a project artifact; keep self-checked learning progress in a distinct learning/declared tier (e.g., `declared_only` / `milestone_learning` with modest weight) rather than `G1` (`Confirmed & Evidenced Strength`).
  3. Track skills added specifically by `G5` milestones (or remove them from `profile["skills"]` on reversal if not originally present) so unchecking restores exact prior state.
  4. Set `roadmap.current_readiness = computed_readiness` unconditionally (remove `max(...)`) so Career Hub and Roadmap always display identical readiness scores.

---

## Blocker 3 (`P1` — `FA-008`): Statutory Licensing vs. Employer Certifications in `accounting_finance`
- **Location:** `career_engine.py:45-71` (`ROLE_FAMILY_STATUTORY_LICENSES`, `is_statutory_license_gate_for_role`).
- **Defect:** `ROLE_FAMILY_STATUTORY_LICENSES` defines `"accounting_finance": ({"SOCPA", "CPA", "ACCA"},)`, which:
  1. Statutorily gate-blocks unregulated corporate finance roles (`Financial Analyst`, `Budget Analyst`); and
  2. Treats foreign `CPA` and `ACCA` credentials as legally equivalent to Saudi statutory `SOCPA` licensure.
- **Required Fix:**
  1. Restrict Saudi statutory license gates (`G6`, `mandatory_gate_passed = False`) to genuinely statutorily regulated practice roles (e.g., `healthcare_clinical` -> `SCFHS`; `engineering_licensed` -> `SCE`; `legal_regulatory` -> `Saudi Bar License`; and if statutory public accounting/auditing is gated, gate only statutory audit/public accounting roles on `SOCPA` rather than blocking every `Financial Analyst` or equating `CPA`/`ACCA` with Saudi statutory licensure).
  2. Classify `CPA`, `ACCA`, `CFA`, `CME-1`, and `SOCPA` (for non-audit corporate finance roles) as employer-valued professional certifications (`G5` / certification recommendations), not `G6` statutory blockers.

---

## Blocker 4 (`P1` — `FA-003` & `FA-004`): Remaining Frontend/API Contract Mismatches & Missing E2E Browser Assertions
- **Locations:** `web_app.py:3740-3741`, `web_app.py` (`HTML_TEMPLATE`), `career_engine.py:886`, `tests/real_stack_e2e.cjs`.
- **Defects:**
  1. `api_career_advisor_chat` (`web_app.py:3740-3741`) maps `metadata["suggested_actions"]` using `a.get("action_ar") or a.get("title_ar") or str(a)`, turning `_deterministic_advisor_reply` dicts (`{"label": "..."}`) into literal Python dict strings `"{'label': '...', 'action_type': '...'}"` in `actionable_steps` and `suggested_questions`.
  2. `renderCareerHub` pathway cards (`HTML_TEMPLATE:4026-4038`) still omit `time_to_readiness_ar`, `active_jobs_count`, and `top_3_gaps`.
  3. `synthesize_cv_bullet` (`career_engine.py:886`) regex omits Arabic percent `٪` (`U+066A`).
  4. `tests/real_stack_e2e.cjs` still does not assert populated DOM rendering for `#careerGapAnalysisContainer`, `#careerRecommendationsContainer`, STAR elicitation submission (`submitElicitationAnswer`), or CV draft creation/diff modal (`createNewPathDraft`, `viewDraftDiff`).

---

## Blocker 5 (`P1` — `FA-009` & `FA-010`): Arabic Definite-Article Normalization & Entailment Verification Bypasses
- **Locations:** `market_taxonomy.py:1138-1174`, `cv_drafts.py:260-366`, `web_app.py:1308-1310`.
- **Defects:**
  1. `normalize_skill_slug` (`market_taxonomy.py:1138-1174`) does not strip Arabic `ال` or normalize hamza variants (`"البايثون" -> "البايثون"`, `"الاكسل" -> "الاكسل"`, `"سيسكو" -> "سيسكو"`).
  2. `verify_claim_entailment` (`cv_drafts.py:260-366`) returns `SUPPORTED` (`supported: True`) on claims that escalate leadership/ownership (`"Led and managed..."`, `"Owned and designed..."`), fabricate unmentioned technologies (`"Kubernetes and Terraform"`), fabricate currency/multiplier metrics (`"$500K"`), or add ungrounded temporal/scope qualifiers (`"real-time global"`).
  3. `_candidate_context` (`web_app.py:1308-1310`) uses `if field in profile and profile[field]:`, ignoring cleared fields (`[]`, `""`) and overwriting newly uploaded/activated CVs unless user-edited fields are tracked explicitly (e.g., via `user_edited_fields` or `profile_source == "manual_edit"`).

---

## Blocker 6 (`P2` — `PERF-01`): Simulator Uncached Latency (`592ms` vs `<500ms` E2E / `<150ms` KPI #6)
- **Locations:** `web_app.py:3496-3525` (`api_career_simulate_role`), `career_engine.py` (`simulate_role_readiness`), `tests/real_stack_e2e.cjs:139`.
- **Defect:** Cold role simulation takes `592.11ms`, and `tests/real_stack_e2e.cjs:139` was weakened from `< 500` to `< 1000`.
- **Required Fix:** Pre-warm or index `MarketCorpus` role demand and avoid redundant graph/readiness recomputations so `/api/career/simulate-role` completes in `< 150ms` (and restore `assert.ok(simRoundtrip < 500)` in `tests/real_stack_e2e.cjs`).

