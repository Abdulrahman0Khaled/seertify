# Targeted Re-Audit — Independent Test & Adversarial Verification Results

## 1. Automated Suite Verification

The implementation agent's unit and integration suite was executed independently:
```text
pytest tests/test_career_intelligence.py -> 111 passed in 10.67s
```
However, independent adversarial and semantic tests exposed why several defects escaped `tests/test_career_intelligence.py` and `tests/real_stack_e2e.cjs`.

---

## 2. Independent Reproduction & Adversarial Test Evidence (FA-001 through FA-010)

### 2.1 `FA-001` — Cross-User Advisor Session Isolation (`PARTIALLY FIXED`)
- **HTTP Endpoint Test (`POST /api/career/advisor/chat`):**
  - User A (`alice`) creates session `s_alice` with message `"Alice private salary question"`.
  - User B (`bob`) sends `POST /api/career/advisor/chat` with `{"session_id": s_alice, "message": "Bob hijack"}`.
  - **Result:** HTTP `403 FORBIDDEN`, Alice's session still has `1` message (`"Alice private salary question"`).
- **Adversarial Store Method Test (`career_roadmap.py:446,474`):**
  ```text
  store.get_advisor_messages(alice_sid)  # omitting optional user=None
  -> [{'role': 'user', 'content': 'Alice private salary question', 'timestamp': '2026-10-18T10:36:14.706458+00:00', 'metadata': {}}]
  ```
  Because `user: Optional[str] = None` defaults to `None` in `append_advisor_message` and `get_advisor_messages`, omitting `user` bypasses the `WHERE user=?` clause.

---

### 2.2 `FA-002` — Live AI Advisor & Bounded Conversation Context (`CLOSED — VERIFIED`)
- **Consecutive User Turn & >12 Message Trimming Test:**
  ```text
  Consecutive user msgs result: {'ok': True, 'history_len': 2, 'result': {'reply_markdown': 'Mock reply', ...}}
  Trimming >12 msgs (15 input turns) result: {'ok': True, 'history_len': 11, 'result': {'reply_markdown': 'Mock reply', ...}}
  ```
- Verified `_ai_service(user)` is now called with the authenticated `user` dict (`web_app.py:3563`) and `BoundedConversation(max_messages=13, max_bytes=32_000)` bounds context without raising alternation `AIError`.

---

### 2.3 `FA-003` & `FA-004` — Frontend/Backend Schema Verification (`STILL OPEN`)
- **Certification Schema Mismatch (`career_engine.py:748-759` vs `web_app.py:7947-7965`):**
  - Backend returns keys: `['certification', 'title_ar', 'title_en', 'category', 'is_license_gate', 'candidate_eligible', 'eligibility_status', 'decision', 'rationale_ar', 'market_demand_percent', 'prep_weeks_estimate']`.
  - Frontend JS reads `c.title || c.canonical_name` (`undefined` -> empty title `""`) and `c.is_eligible !== false` (`undefined !== false` -> `true`, marking ineligible `PMP` as `"مؤهل للتقديم"`).
- **Proof Projects Schema Mismatch (`career_engine.py:820` vs `web_app.py:7972`):**
  - Backend returns `recs["proof_projects"]`.
  - Frontend JS reads `recs.portfolio_projects || []` (`undefined` -> always empty `[]`).
- **STAR Elicitation Endpoint Mismatch (`web_app.py:8063` vs `3146-3149`):**
  - Frontend `submitElicitationAnswer` posts `{skill_name, question, answer, target_role}`.
  - Backend `api_cv_elicit_answer` checks `skill = payload.get("skill")` and `user_answer = payload.get("user_answer")` and returns `400 {"error": "Skill and user_answer are required"}`.
  - Backend line `3198` calls `library.active()`, which does not exist on `CVLibrary` (`AttributeError`).
- **CV Draft Diff Viewer Mismatch (`cv_drafts.py:458` vs `web_app.py:8114`):**
  - Backend returns `{"ok": True, "entries": [{"line": ..., "status": "added"|"unchanged", "entailment": ...}]}`.
  - Frontend `viewDraftDiff` reads `const diffLines = data.diff || []` (`undefined` -> always renders `"لا توجد فروقات"`).

---

### 2.4 High-Risk Semantic Check A (`FA-005`) — Milestone Completion vs. Readiness Consistency (`PARTIALLY FIXED`)
- **Test Scenario:** Candidate (`Junior Data Analyst`, `skills: ["Python", "SQL"]`) generates roadmap for `Data Scientist` (`initial readiness_score = 13`) and completes the first 4 milestones (`G2:python`, `G2:sql`, `G4:data-modeling`, `G4:machine-learning`).
- **Reproducible Output:**
  ```text
  Initial compute_role_readiness: 13 | Milestones count: 6
    Completed: m-2e72325a closes_gap: G2:python -> roadmap.current_readiness: 19
    Completed: m-8fd3568f closes_gap: G2:sql -> roadmap.current_readiness: 25
    Completed: m-202d7da0 closes_gap: G4:data-modeling -> roadmap.current_readiness: 30
    Completed: m-0c8c965a closes_gap: G4:machine-learning -> roadmap.current_readiness: 35
  After completing 4 milestones:
    roadmap.current_readiness in DB: 35
    compute_role_readiness(cg2) on /api/career/hub: 26 (delta: 13)
  ```
- **Why It Fails:**
  1. For `G2:python` and `G2:sql`, `"python"` and `"sql"` are already in `profile["skills"]` as `declared_only`, so `profile["skills"].append(closed_item)` in `web_app.py:3280` does nothing (`compute_role_readiness` delta = `0`), whereas `career_roadmaps.current_readiness` adds `+12`.
  2. For `G6` statutory license milestones, appending to `profile["skills"]` instead of `profile["certifications"]` leaves `gates_passed = False`.
  3. When an active CV exists in `CVLibrary`, `api_career_milestone_status` does not update the active CV record, so `_candidate_context` overwrites `profile` from `active_cv` on the next `/api/career/hub` call.

---

### 2.5 High-Risk Semantic Check B (`FA-004` / `FA-010`) — Claim Entailment Adversarial Test (`PARTIALLY FIXED`)
- **Test Scenario:** Candidate evidence is `["Assisted senior engineer with Python scripts for internal reporting"]`.
- **Reproducible Output (`verify_claim_entailment`):**
  ```text
  Claim: Spearheaded company-wide Python architecture and directed senior engineer team
   -> {'status': 'SUPPORTED', 'supported': True, 'overlap_ratio': 0.33, 'reason': 'Claim is supported by evidence'}
  Claim: Built Python reporting pipeline that doubled revenue and saved millions
   -> {'status': 'SUPPORTED', 'supported': True, 'overlap_ratio': 0.25, 'reason': 'Claim is supported by evidence'}
  Claim: Architected enterprise Kubernetes infrastructure in Go
   -> {'status': 'UNVERIFIED_CLAIM', 'supported': False, 'overlap_ratio': 0.0, 'reason': 'Insufficient overlap with evidence (0% < 25%)'}
  ```
- **Why It Fails:** `verify_claim_entailment` (`cv_drafts.py:322-415`) checks only regex digits (`\b\d+\b`) and `overlap_ratio >= 0.25`. It does not detect:
  1. Unverified executive/leadership escalation verbs (`spearheaded`, `directed`, `architected`, `founded`, `قاد`, `أدار`, `أسس`) when the source evidence only states junior/assistive participation (`assisted`, `worked on`, `helped`, `ساهم`, `ساعد`).
  2. Non-numeric quantifier/magnitude fabrications (`doubled`, `tripled`, `millions`, `company-wide`, `enterprise-wide`, `ضعف`, `ملايين`, `على مستوى الشركة`) absent from the source evidence.
  3. Furthermore, `CVDraftStore.create()` (`POST /api/cv/drafts`) never calls `verify_claim_entailment` during draft creation.

---

### 2.6 High-Risk Semantic Check C (`FA-008`) — Statutory Gates Across All 18 Role Families (`PARTIALLY FIXED`)
- **Test 1 — Positive License Holder Tests (Candidates Who Hold the Statutory License):**
  ```text
  Accountant WITH SOCPA -> gates_passed: False | score: 58 | blockers: ['CPA', 'ACCA'] | label: Gate-Blocked (Missing Statutory License)
  Accountant WITH SOCPA + CPA -> gates_passed: False | score: 58 | blockers: ['ACCA'] | label: Gate-Blocked (Missing Statutory License)
  Civil Engineer WITH SCE -> gates_passed: False | score: 58 | blockers: ['NEBOSH'] | label: Gate-Blocked (Missing Statutory License)
  Registered Nurse WITH SCFHS -> gates_passed: True | score: 66 | blockers: [] | label: Competitive
  Legal Counsel WITH Saudi Bar License -> gates_passed: True | score: 78 | blockers: [] | label: Competitive
  ```
- **Test 2 — All 18 Role Families Gate Audit (Candidate Without Licenses):**
  ```text
  software_engineering      | role='Backend Engineer'        | gates_passed=True  | G6=[]
  data_ai                   | role='Data Analyst'            | gates_passed=True  | G6=[]
  cybersecurity             | role='Security Analyst'        | gates_passed=False | G6=['CISSP']      <-- FALSE STATUTORY GATE
  cloud_devops              | role='DevOps Engineer'         | gates_passed=True  | G6=[]
  it_systems                | role='System Administrator'    | gates_passed=False | G6=['CISSP']      <-- FALSE STATUTORY GATE
  product_project           | role='Project Manager'         | gates_passed=True  | G6=[]
  accounting_finance        | role='Accountant'              | gates_passed=False | G6=['SOCPA', 'CPA', 'ACCA'] <-- REQUIRES ALL 3!
  hr_people                 | role='HR Specialist'           | gates_passed=True  | G6=[]
  sales_business            | role='Sales Manager'           | gates_passed=True  | G6=[]
  marketing_comms           | role='Marketing Specialist'    | gates_passed=True  | G6=[]
  operations_supplychain    | role='Supply Chain Specialist' | gates_passed=False | G6=['NEBOSH']     <-- FALSE STATUTORY GATE
  Customer_support          | role='Customer Service'        | gates_passed=True  | G6=[]
  executive_consulting      | role='Management Consultant'   | gates_passed=True  | G6=[]
  engineering_construction  | role='Civil Engineer'          | gates_passed=False | G6=['NEBOSH', 'SCE'] <-- NEBOSH CONTAMINATES SCE!
  healthcare_medical        | role='Registered Nurse'        | gates_passed=False | G6=['SCFHS']
  legal_compliance          | role='Legal Counsel'           | gates_passed=False | G6=['Saudi Bar License']
  education_training        | role='Instructor'              | gates_passed=False | G6=['STEP']       <-- FALSE STATUTORY GATE
  design_creative           | role='UI/UX Designer'          | gates_passed=True  | G6=[]
  ```

---

### 2.7 High-Risk Semantic Check D (`FA-009`) — Arabic Normalization & False Positives (`PARTIALLY FIXED`)
- **Reproducible Output:**
  ```text
  normalize_skill_slug('بايثون') -> 'python'
  normalize_skill_slug('اس كيو ال') -> 'اس-كيو-ال'              <-- FAILED (should be 'sql')
  normalize_skill_slug('إكسل') -> 'excel'
  normalize_skill_slug('الأمن السيبراني') -> 'cybersecurity'
  normalize_skill_slug('تعلم الآلة') -> 'machine-learning'
  normalize_skill_slug('إدارة المشاريع') -> 'project-management'
  normalize_skill_slug('خبرة في العمل الجماعي تحت الضغط') -> 'خبرة-في-العمل-الجماعي-تحت-الضغط' (No false positive)
  normalize_certification_name('شهادة مدير مشاريع محترف') -> None <-- FAILED (should be 'PMP')
  normalize_certification_name('الهيئة السعودية للمهندسين') -> 'SCE'
  normalize_certification_name('الهيئة السعودية للتخصصات الصحية') -> 'SCFHS'
  normalize_certification_name('زمالة الهيئة السعودية للمراجعين والمحاسبين') -> 'SOCPA'
  normalize_certification_name('شهادة حضور دورة تدريبية') -> None (No false positive)
  ```

---

## 3. Section 8 — Performance Evidence Discrepancy Analysis (`3129ms` vs `< 500ms` SLA)

### 3.1 Why the Remediation Report Claimed `Target SLA < 500ms met!` at `3129ms`
Inspection of `tests/real_stack_e2e.cjs:139` revealed that the E2E script has **no assertion** on `simRoundtrip` and prints a hardcoded success message regardless of latency:
```javascript
const simRoundtrip = Date.now() - simStart;
assert(simData && typeof simData.projected_readiness === 'object', 'Simulator failed to return projected readiness');
console.log(`✓ Simulator response received in ${simRoundtrip}ms (HTTP Roundtrip). Target SLA < 500ms met!`);
```

### 3.2 Root Cause of the `3129ms` Latency
In `web_app.py:3456`, `api_career_simulate_role` calls:
1. `_candidate_context(user)` (`web_app.py:1286`), which rebuilds `career_graph` from scratch on every HTTP request even when the profile has not changed.
2. `_market_corpus()`, which instantiates `MarketCorpus()` (`web_app.py:926`) and loads/parses the SQLite job archive on first access without warming or caching the role-demand lookup used by `compute_role_readiness`.
When `MarketCorpus` is cached in memory and `career_graph` is reused when already present on `profile`, warm `/api/career/simulate-role` execution completes in **< 50ms** (well within the `< 500ms` SLA).

