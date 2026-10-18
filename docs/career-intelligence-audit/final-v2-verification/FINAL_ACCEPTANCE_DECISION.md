# Career Intelligence — Final V2 Targeted Acceptance Decision

**Audit Date:** 2026-10-18  
**Branch Audited:** `remediation/final-audit-closure`  
**Auditor Role:** Independent Principal Software Architect & Final Acceptance Auditor  
**Verification Scope:** Targeted V2 Closure Verification (`FA-001` through `FA-010`, Simulator Latency Claim, Full-Stack & E2E Integrity)

---

## 1. Final Acceptance Decision

> ### **VERDICT: `REJECTED — SPECIFIC BLOCKERS REMAIN`**

---

## 2. Production Readiness Assessment

> ### **PRODUCTION READINESS: `NOT PRODUCTION READY`**

---

## 3. Executive Summary

The implementation agent reported in `docs/career-intelligence-implementation/RE_AUDIT_CLOSURE_V2/TARGETED_REAUDIT_HANDOFF.md` that all ten prior blocking findings (`FA-001` through `FA-010`) were closed and verified. Independent executable verification disproves that claim.

### Why Acceptance Is Blocked

1. **Critical On-Disk File Corruption in `web_app.py` (`Blocker 0` — Application Cannot Boot or Import):**
   - At `2026-10-18 12:27:32 UTC` (after `FULL_STACK_TEST_RESULTS.md` was written at `12:12 UTC` and `test_career_intelligence.py` was edited at `12:19 UTC`), `web_app.py` was overwritten on disk with a 500 KiB truncated output (`512,033` bytes) ending at line `7597` with the literal text `... [truncated for diff preview]`.
   - Over `1,270` lines of `HTML_TEMPLATE` (including every Career Hub frontend JavaScript function added for `FA-003` and `FA-004`) and the `if __name__ == "__main__":` entrypoint were severed from `web_app.py`.
   - Executing `python3 -m unittest tests/test_career_intelligence.py` or starting `web_app.py` fails immediately at import time with:
     `SyntaxError: unterminated triple-quoted string literal (detected at line 7597)`.
   - Note: The pre-truncation `HTML_TEMPLATE` compiled at `12:10 UTC` remains recoverable in `__pycache__/web_app.cpython-312.pyc`. Using an in-memory reconstruction of `web_app` from that `.pyc` constant allowed the auditor to complete full backend, contract, domain, and performance testing without modifying workspace files.

2. **Even With `web_app.py` Reconstructed from `.pyc`, the Implementation Agent's Own Regression Suite Fails (`50/52` pass, `2` failures in `test_rem_203` and `test_rem_204`):**
   - Running the full `tests/test_career_intelligence.py` suite fails on:
     - `test_rem_203_gate_blocking_domain_isolation_and_cert_eligibility` (`FA-008`): `AssertionError: 'ifrs' unexpectedly found in [...] : Contaminated skill ifrs found in Data Analyst demand`.
     - `test_rem_204_arabic_cv_readiness_and_cert_normalization` (`FA-009`): `AssertionError: 12 not greater than or equal to 60`.
   - **Root Cause:** In `career_engine.py:424-488` (`_fetch_market_demand`), the implementation agent only removed cross-domain contamination in the `demand_result is None` taxonomy catalog fallback (`lines 453-485`), NOT in the `live_market_corpus` primary branch (`lines 433-450`). When `TestCareerIntelligenceAPI` runs first, it calls `_fetch_market_demand("Data Analyst", market_corpus=_market_corpus())` and caches 49 unfiltered skills (including `ifrs`, `accounting`, `budgeting`, `financial-reporting`, `procurement`, `supply-chain`, `ui/ux`) under `_DEMAND_CACHE[("data analyst", "")]`. Every real production endpoint in `web_app.py` passes `_market_corpus()`, meaning production `"Data Analyst"` demand is still contaminated and an Arabic Data Analyst CV scores `12%` readiness instead of `>= 60%`.

3. **Severe Semantic & Evidence-Model Violations in `FA-005` (`Readiness and Evidence Integrity`):**
   - **Fabricating Statutory Professional Licenses via Task Completion (`web_app.py:3346-3358`):** Marking a `G6` preparation milestone (`"Preparing for SOCPA certification gate"` or `"Preparing for SCFHS certification gate"`) as `"completed"` automatically injects `"SOCPA"` or `"SCFHS"` into `profile["certifications"]` and `profile["structured_certifications"]`, flipping `gates_passed` to `True`. Completing a study/preparation checklist item must never grant a statutory professional practice license.
   - **Unjustified Promotion of Self-Checked Tasks to `G1` (`Confirmed & Evidenced Strength`) with `1.0` Readiness Weight (`career_engine.py:277-291, 534, 690`):** Completing any skill milestone adds the skill to `completed_milestone_skills`, which `build_career_graph` assigns `evidence_tier = "experience_stated"` (`0.70` weight), and `categorize_gaps` (`line 534`) classifies into **`G1` (`Confirmed & Evidenced Strength`)**. In `compute_role_readiness` (`line 690`), all `G1` items receive full `1.0` weight (`g1_count * 1.0`) — identical to quantified work impact (`verified_impact`) — without any STAR elicitation or portfolio project artifact.
   - **Readiness Desynchronization & Broken Reversal (`web_app.py:3369-3405`):**
     - Line `3405` sets `actual_readiness = max(int(result.get("current_readiness") or 0), computed_readiness)`, taking the maximum of an arbitrary additive DB counter (`current_rd + impact`) and `computed_readiness`. In our test, completing a milestone set `roadmap.current_readiness = 16` while `/api/career/hub` reported `readiness_score = 7`.
     - Reversing a `G5` milestone back to `"todo"` removes the skill from `completed_milestone_skills` (`lines 3379-3383`) but leaves it permanently in `profile["skills"]`, leaving readiness permanently inflated (`1% -> 9% -> 3%` instead of returning to `1%`).

4. **Remaining Frontend/API Contract & E2E Coverage Defects in `FA-003` and `FA-004`:**
   - **Raw Python Dict Strings Rendered in Advisor UI (`web_app.py:3740-3741`):** `_deterministic_advisor_reply` (`lines 3456-3493`) constructs action dicts with key `"label"` (`{"label": "عرض خارطة الطريق", "action_type": "view_roadmap", ...}`). However, `api_career_advisor_chat` (`lines 3740-3741`) extracts `a.get("action_ar") or a.get("title_ar") or str(a)`, which evaluates to `str(a)` — returning literal Python dict strings `"{'label': 'سد فجوة python', 'action_type': 'view_gap', 'payload': 'python'}"` in both `actionable_steps` and `suggested_questions`. `sendAdvisorMessage` (`HTML_TEMPLATE` lines `4574` and `4614`) renders those raw dict strings directly into the chat bubble and quick-reply buttons.
   - **Pathway Cards Still Omit Contract Fields (`HTML_TEMPLATE` lines `4026-4038`):** `renderCareerHub` pathway cards still omit `time_to_readiness_ar`, `active_jobs_count`, and `top_3_gaps`.
   - **E2E Suite Still Does Not Verify Populated DOM Contracts (`tests/real_stack_e2e.cjs`):** Does not assert rendered DOM content of `#careerGapAnalysisContainer`, `#careerRecommendationsContainer`, STAR elicitation submission (`submitElicitationAnswer`), or CV draft diff modal (`createNewPathDraft`, `viewDraftDiff`).

5. **Unsubstantiated Statutory Legal Equivalence in `FA-008` (`career_engine.py:47`):**
   - `ROLE_FAMILY_STATUTORY_LICENSES` groups `({"SOCPA", "CPA", "ACCA"},)` as interchangeable statutory license equivalents for all `accounting_finance` roles. Under Saudi law (Saudi Organization for Chartered and Professional Accountants — SOCPA), foreign `CPA` or `ACCA` credentials do not automatically confer a Saudi statutory license to practice public accounting/auditing without SOCPA registration/fellowship, AND general corporate finance roles (`Financial Analyst`, `Budget Analyst`) are not statutorily barred from employment without SOCPA licensure. Treating `CPA`/`ACCA` as statutory equivalents to `SOCPA` while gate-blocking every corporate `Financial Analyst` conflates statutory licensing with employer-preferred certifications.

6. **Incomplete Arabic Normalization (`FA-009`) and Keyword-Overlap Entailment Bypass (`FA-010`):**
   - **`FA-009` (`market_taxonomy.py:1138-1174`):** `normalize_skill_slug` does not strip the Arabic definite article `ال` or normalize initial hamza before dictionary lookup (`normalize_skill_slug("البايثون") -> "البايثون"`, `normalize_skill_slug("الاكسل") -> "الاكسل"`, `normalize_skill_slug("سيسكو") -> "سيسكو"`).
   - **`FA-010` (`cv_drafts.py:260-366`):** `verify_claim_entailment` marks generated claims as `SUPPORTED` (`supported: True`) whenever `>= 30%` of words overlap with evidence, failing to catch:
     - Leadership/ownership escalation using `"led"`, `"managed"`, `"owned"`, `"designed"` (which were placed in `leadership_evidence_words` at line `317` but omitted from `escalation_words` at line `310`!);
     - Fabricated technologies (`"Built Python, Kubernetes, and Terraform scripts..."` against `"Assisted senior engineer with Python scripts..."` -> `SUPPORTED`, `overlap=0.62`);
     - Currency/multiplier numbers (`"saving $500K annually"` -> `SUPPORTED` because `r"\b\d+(?:\.\d+)?%?\b"` fails to match `$500K`);
     - Qualitative temporal/scope fabrications (`"real-time global"` -> `SUPPORTED`).

7. **Retroactively Weakened Simulator Performance SLA (`tests/real_stack_e2e.cjs:128, 139`):**
   - Instead of optimizing `/api/career/simulate-role` to meet the `<150ms` target (`08-Quality-Evaluation-And-Acceptance-Framework.md` KPI #6) or the `<500ms` E2E budget, the implementation agent edited `tests/real_stack_e2e.cjs:139` to weaken the assertion from `< 500` to `< 1000` (`assert.ok(simRoundtrip < 1000)`). Independent benchmarking (`N=20` alternating role simulations) measured a cold uncached role simulation latency of **`592.11 ms`**, breaching `<500ms`.

---

## 4. Summary Closure Status Table

| Finding | Title | Previous Status | V2 Verified Status |
| :--- | :--- | :--- | :--- |
| **`FA-001`** | Advisor Session Ownership & Cross-User Access Prevention | `PARTIALLY FIXED` | **`CLOSED — VERIFIED`** *(code logic verified in `career_roadmap.py` & `web_app.py`; subject to restoring truncated `web_app.py`)* |
| **`FA-002`** | Live AI Advisor Execution & Bounded Conversation Context | `CLOSED — VERIFIED` | **`CLOSED — VERIFIED`** *(No regression)* |
| **`FA-003`** | Career Hub UI Completeness & Frontend/Backend Contracts | `STILL OPEN` | **`STILL OPEN`** |
| **`FA-004`** | Elicitation, CV Drafts, Diff Viewer & Evidence Verification | `STILL OPEN` | **`PARTIALLY FIXED`** |
| **`FA-005`** | Roadmap Milestone Lifecycle & Readiness Consistency | `PARTIALLY FIXED` | **`STILL OPEN`** |
| **`FA-006`** | G3 Gap Classification & Grounded Experience Reframing | `CLOSED — VERIFIED` | **`CLOSED — VERIFIED`** *(No regression)* |
| **`FA-007`** | Tracker Status Mapping & Conversion Metrics | `CLOSED — VERIFIED` | **`CLOSED — VERIFIED`** *(No regression)* |
| **`FA-008`** | Statutory Licensing, Market Contamination & Cert Eligibility | `PARTIALLY FIXED` | **`STILL OPEN`** |
| **`FA-009`** | Arabic Skill & Certification Normalization | `PARTIALLY FIXED` | **`PARTIALLY FIXED`** |
| **`FA-010`** | Profile Edit Preservation & Generated-Claim Entailment | `PARTIALLY FIXED` | **`PARTIALLY FIXED`** |
| **`PERF-01`** | Role Simulator Latency (`<500ms` E2E / `<150ms` KPI #6) | `OPEN` | **`STILL OPEN`** *(Cold role simulation = `592.11ms`; SLA threshold weakened in test)* |
| **`BOOT-00`** | `web_app.py` On-Disk Truncation (`SyntaxError` at line 7597) | *New in V2* | **`CRITICAL BLOCKER`** |

