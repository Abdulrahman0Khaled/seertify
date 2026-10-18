# Independent Test & Runtime Verification Evidence

- **Audit Date:** 2026-10-17
- **Environment:** Linux (`python3` 3.12, isolated `tempfile.TemporaryDirectory` workspaces and SQLite databases)
- **Methodology:** Read-only code inspection + independent execution of full unit test suite + targeted adversarial reproduction scripts against actual application modules (`web_app.py`, `career_engine.py`, `career_roadmap.py`, `market_taxonomy.py`, `market_insights.py`, `cv_drafts.py`).

---

## 1. Full Python Test Suite Execution

### Command Executed
```bash
python3 -m unittest discover -s tests -p "test_*.py"
```

### Result & Crucial Observation in Stderr
```text
............................................................................................................................................advisor_chat: AI call failed or unconfigured, falling back: _ai_service() missing 1 required positional argument: 'user'
advisor_chat: AI call failed or unconfigured, falling back: _ai_service() missing 1 required positional argument: 'user'
.......................................................................................................ss........................................................Opportunity cloud rendering unavailable
Opportunity cloud rendering unavailable
...................................................................................................................................................................................................................................................................................................................................................s...........................
----------------------------------------------------------------------
Ran 826 tests in 62.800s

OK (skipped=3)
```
- **Observation:** Although 823 tests pass and 3 skip, the test suite's own `stderr` prints:
  `advisor_chat: AI call failed or unconfigured, falling back: _ai_service() missing 1 required positional argument: 'user'`
  proving that `POST /api/career/advisor/chat` (`web_app.py:3499`) crashes with a `TypeError` on every invocation and only passes the unit/E2E tests because the broad `except Exception as exc:` block catches the `TypeError` and returns `_deterministic_advisor_reply`!

---

## 2. Why `tests/real_stack_e2e.cjs` and `tests/test_career_intelligence.py` Missed the Blocking Defects

1. **Shallow DOM Visibility Assertions in `tests/real_stack_e2e.cjs`:**
   - **Simulator (`Journey 8`, `tests/real_stack_e2e.cjs:219-227`):** The Playwright script clicked `#btnRunSimulation`, waited 500ms, and asserted only:
     ```javascript
     const simVisible = await page.evaluate(() => {
         const el = document.getElementById('simResultPanel');
         return el && !el.classList.contains('hidden');
     });
     assert(simVisible, 'Simulation result panel should become visible');
     ```
     It **never inspected the text inside `#simStepsList` or `#simReadinessJudgment`**! In reality, because `runRoleSimulation()` (`web_app.py:7712-7724`) reads `sim.fastest_steps` (which is `undefined`; the API returns `fastest_3_steps`) and `sim.judgment_ar` (`undefined`; API returns `readiness_judgment_ar`), `#simStepsList` always rendered `"لا توجد خطوات إضافية مطلوبة"` and `#simReadinessJudgment` rendered `""`.
   - **Advisor Chat (`Journey 9`, `tests/real_stack_e2e.cjs:230-241`):** Asserted only `document.querySelectorAll('#advisorChatMessages .advisor-msg.assistant').length >= 1`. It never verified multi-turn session continuity (`sendAdvisorMessage` in `web_app.py:7805` never sends `session_id` in the POST body!) or action pills (`data.actionable_steps` vs API `suggested_actions`).
   - **Profile Editing (`Journey 3`, `tests/real_stack_e2e.cjs:145-156`):** Checked `GET /api/profile` (`load_profile`), which reads `profile.json` directly, without checking `GET /api/career/hub` (which calls `_candidate_context(user)` and overwrites `profile.json` with `cv["parsed"]`).
2. **Synthetic Fixture Mismatch in `tests/test_career_intelligence.py` (`lines 784-807`):**
   - `TestPhase2And3IntelligenceSuite.setUp()` constructed a synthetic dict with keys `work_history[].tools_and_skills`, `work_history[].quantified_impact`, `work_history[].evidence_id`, and `portfolio_projects[].title` / `tech_stack` — none of which are produced by `cv_parser.parse_cv()` or `career_engine.build_career_graph()` on real CVs!
   - Furthermore, `test_ci_304_instant_simulator` (`line 878`) tested `simulate_role_readiness(cg, "Machine Learning Engineer")`, which only passed `self.assertTrue(sim["mandatory_gate_passed"])` because `resolve_role_family("Machine Learning Engineer")` returned `None`!

---

## 3. Independent Reproduction of Newly Discovered Critical & High Findings (`FA-001` to `FA-010`)

### `FA-001` (CRITICAL): Cross-User Advisor Session Hijack / IDOR (`web_app.py:3452-3455`)
- **Code Location:** `web_app.py:3451-3460`
  ```python
  if session_id:
      with store._connect() as conn:
          sess_row = conn.execute("SELECT * FROM advisor_sessions WHERE id=?", (session_id,)).fetchone()
      session = dict(sess_row) if sess_row else store.get_or_create_advisor_session(user["id"], target_role)
      if sess_row:
          session["messages"] = json.loads(session.get("messages_json") or "[]")
  ```
- **Reproduction Output:**
  ```text
  FA-001 Bob fetched Alice session without user check: alice True
  ```
  When User B (`bob`) sends `POST /api/career/advisor/chat` with `{"session_id": "<alice_session_id>", "message": "..."}`, `web_app.py` loads Alice's session without checking `AND user=?`, passes Alice's conversation history to the prompt, and appends Bob's message and the assistant reply into Alice's `advisor_sessions` row.

### `FA-002` (CRITICAL): Live AI Career Advisor Unconditionally Raises `TypeError` (`web_app.py:3499`) & Ignores `BoundedConversation`
- **Code Location:** `web_app.py:3498-3500`
  ```python
  try:
      ai = _ai_service()
      ai_resp = ai.career_advisor_chat(...)
  ```
- **Reproduction Output:**
  ```text
  FA-002 _ai_service() TypeError: _ai_service() missing 1 required positional argument: 'user'
  ```
  Because `_ai_service(user)` (`web_app.py:846`) requires `user`, calling `_ai_service()` with zero arguments raises `TypeError` on 100% of requests before `ai.career_advisor_chat()` is ever invoked. Additionally, `BoundedConversation` (`ai_service.py:623`, required by `CI-401`) is never used.

### `FA-003` (HIGH): Career Hub UI (`#content-career`) Omits 2 of 4 Subsections & Has Broken JS Property Bindings (`web_app.py:7535-7827`)
- **Code Locations & Mismatches Verified:**
  1. `renderCareerHub(data)` (`web_app.py:7535-7616`): Ignores `data.gaps` (`G1–G7` gap diagnosis) and `data.recommendations` (certifications and proof projects).
  2. `renderCareerHub(data)` (`web_app.py:7549, 7604`): Reads `readiness.readiness_judgment_ar` (API returns `fit_tier_ar`) and `pData.description_ar` (API returns `strategic_rationale_ar`).
  3. `runRoleSimulation()` (`web_app.py:7712-7724`): Reads `sim.fastest_steps` (API returns `fastest_3_steps`), `s.action_ar` (API returns `title_ar`), `sim.judgment_ar` (API returns `readiness_judgment_ar`), and `sim.statutory_blocked` (API returns `mandatory_gate_passed`).
  4. `sendAdvisorMessage()` (`web_app.py:7795-7827`): Never sends `session_id: advisorSessionId` in the POST body (`JSON.stringify({ message: text })`), and reads `data.actionable_steps` / `data.citations` / `data.suggested_questions` (API returns `suggested_actions`, `evidence_ids`, `market_facts_used`).

### `FA-004` (HIGH): Zero Frontend Integration for Interactive CV Elicitation (`CI-203`) and CV Variant Diff Viewer (`CI-204`)
- **Verification:** `grep` across `web_app.py` confirms `/api/cv/elicit-questions` (`line 3066`), `/api/cv/elicit-answer` (`line 3109`), and `/api/cv/drafts/<draft_id>/diff` (`line 3051`) appear **only** in the Flask `@app.route` definitions and nowhere in the HTML/JS template. Furthermore, `POST /api/cv/drafts` (`web_app.py:3002`) does not pass `target_pathway` or `target_role` to `store.create()`.

### `FA-005` (HIGH): Completing a Roadmap Milestone Does Not Update `current_readiness` or `career_graph` (`CI-302`)
- **Code Location:** `career_roadmap.py:341-376` (`update_milestone_status`) and `web_app.py:3220-3232` (`api_career_milestone_status`).
- **Reproduction Output:**
  ```text
  FA-005 Readiness before: 45 Readiness after completing critical skill milestone: 45
  ```

### `FA-006` (HIGH): Category `G3` Is Dead Code in `categorize_gaps()` & `reframe_transferable_experience()` Uses Non-Existent Keys (`CI-201`, `CI-305`)
- **Code Locations:** `career_engine.py:465-484` and `career_engine.py:1196-1245`.
- **Reproduction Output on Real CV (`Sara`, Data Analyst with Python & SQL in experience bullets):**
  ```text
  FA-006 G3 count for unquantified experience: {'G1': 2, 'G2': 0, 'G3': 0, 'G4': 0, 'G5': 11, 'G6': 5, 'G7': 2}
  FA-006 reframe_sara: {"target_role": "Data Scientist", "total_reframed": 1, "reframed_items": [{"evidence_id": "ev-hist", "source_type": "work_history", "original_role": "Data Analyst", "company": "Co", "transferable_competency": "Problem Solving", ...}]}
  ```

### `FA-007` (HIGH): Application Outcome Diagnostics (`CI-402`) Uses Incompatible Status Strings (`career_engine.py:957` vs `web_app.py:2495`)
- **Code Location:** `career_engine.py:957-1000` checks `"interviewing"` and `"offered"`, whereas `web_app.py:2495` (`TRACKER_STATUSES`) uses `"interview"`, `"offer"`, `"hired"`.
- **Reproduction Output:** When a user has 1 `"interview"`, 1 `"offer"`, and 3 `"applied"` items in the tracker, `status_counts["interviewing"]` and `status_counts["offered"]` are both `0`, yielding `interview_conversion_rate: 0.0`.

### `FA-008` (HIGH): False Statutory Gate Blocking Across 15 of 18 Role Families, Cross-Domain Skill Contamination (`AUD-102`), & Bypassed Cert Eligibility (`AUD-103`)
- **Reproduction Output Across All 18 Role Families (`simulate_role_readiness`):**
  ```text
  accounting_finance           (accountant            ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  software_engineering         (software engineer     ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  data_ai                      (data analyst          ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  cloud_devops                 (devops engineer       ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  cybersecurity                (security analyst      ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  project_management           (project manager       ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  hr_recruitment               (hr specialist         ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  health_safety_environment    (hse officer           ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  operations_supplychain       (supply chain specialist) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  marketing_growth             (marketing specialist  ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  legal_compliance             (legal counsel         ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  product_management           (product manager       ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  engineering_construction     (civil engineer        ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  it_systems                   (system administrator  ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  design_creative              (ui designer           ) -> gate_passed: True  | judgment: Gap-Heavy (Strategic Preparation Needed)
  sales_business_dev           (sales manager         ) -> gate_passed: True  | judgment: Gap-Heavy (Strategic Preparation Needed)
  education_training           (instructor            ) -> gate_passed: False | judgment: Gate-Blocked (Missing Statutory License)
  healthcare_medical           (nurse                 ) -> gate_passed: True  | judgment: Gap-Heavy (Strategic Preparation Needed)
  ```
- **Reproduction Output for `AUD-102` (`Financial Analyst` gaps):**
  ```text
  AUD-102 Financial Analyst gaps: [('auditing', 'G2', 'required'), ..., ('contracts', 'G5', 'required'), ('inventory-management', 'G5', 'required'), ('logistics', 'G5', 'required'), ('power-bi', 'G5', 'required'), ('procurement', 'G5', 'required'), ('python', 'G5', 'required'), ('sql', 'G5', 'required'), ..., ('compliance', 'G7', 'required'), ('corporate-law', 'G7', 'required')]
  ```
- **Reproduction Output for `AUD-103` (1-year experience candidate on `Project Manager`):**
  ```text
  AUD-103: PMP | min_years: 3 | status: high_roi_gate | decision: high_roi_gate
  AUD-103: CBAP | min_years: 5 | status: high_roi_gate | decision: high_roi_gate
  ```

### `FA-009` (HIGH): Arabic CV Skills Not Normalized in `build_career_graph` (`AUD-108`) & Unvalidated Certs in `_candidate_context` (`AUD-105`)
- **Reproduction Output (Arabic Data Analyst CV):**
  ```text
  AUD-108 canonical_skill vs ARABIC_SKILL_TRANSLATIONS mismatches: 45 of 51
  Arabic CV skill_matrix: [('بايثون', 'verified_impact'), ('data-analysis', 'declared_only'), ('excel', 'declared_only'), ('باور بي آي', 'declared_only'), ('سيكوال', 'declared_only')]
  Arabic CV readiness for Data Analyst: 0
  ```

### `FA-010` (HIGH): Profile Edits (`POST /api/profile`) Overwritten by `_candidate_context` (`AUD-110`) & Missing Claim Entailment Check (`AUD-107`)
- **Reproduction Output (`POST /api/profile` with active CV):**
  ```text
  AUD-110 After POST /api/profile with active CV:
    Saved in profile.json -> skills: ['python', 'sql', 'docker', 'kubernetes'] certs: ['PMP'] years: 7
    Returned by _candidate_context -> skills: ['python'] certs: [] years: 5
    career_graph skill_matrix: ['python']
  ```

