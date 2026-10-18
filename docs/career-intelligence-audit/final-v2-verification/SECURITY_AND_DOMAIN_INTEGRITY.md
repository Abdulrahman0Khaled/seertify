# Security & Domain Integrity Analysis — Final V2 Targeted Re-Audit

---

## 1. Security Verification (`FA-001` — Advisor Session Ownership & IDOR Prevention)

### Status: `CLOSED — VERIFIED`

### Code & Database Layer Analysis
1. **Database Access Layer (`career_roadmap.py:436-484`):**
   - `append_advisor_message(self, session_id: str, role: str, content: str, metadata: dict | None = None, user: str | None = None)`:
     - Explicitly rejects missing or blank `user`:
       ```python
       if not user or not str(user).strip():
           raise PermissionError("user is required for advisor session access")
       ```
     - Enforces ownership via SQL `SELECT id FROM advisor_sessions WHERE id=? AND user=?` before inserting into `advisor_messages` and updates `advisor_sessions` with `WHERE id=? AND user=?`.
   - `get_advisor_messages(self, session_id: str, limit: int = 20, user: str | None = None)`:
     - Explicitly rejects missing or blank `user` with `PermissionError("user is required for advisor session access")`.
     - Verifies ownership via `SELECT id FROM advisor_sessions WHERE id=? AND user=?`; returns `[]` if the session does not belong to `user`.
2. **API Endpoint Layer (`web_app.py:3644-3651`):**
   - `api_career_advisor_chat` verifies `session = store.get_advisor_session(user["id"], session_id)` whenever `session_id` is supplied in the POST payload and immediately returns `HTTP 403 FORBIDDEN` (`{"error": "Unauthorized access to advisor session", "code": "FORBIDDEN"}`) if `session` is `None`.
   - Passes `user=user["id"]` to all `get_advisor_messages` and `append_advisor_message` calls.

---

## 2. Readiness & Evidence Model Integrity (`FA-005`)

### Status: `STILL OPEN`

### Semantic Violations Against the Approved Evidence Policy
1. **Violation 1 — Self-Checked Learning Tasks Promoted to `G1` (`Confirmed & Evidenced Strength`) with Weight `1.0`:**
   - According to `docs/career-intelligence-planning/04-Feature-Specifications.md` (`Section 2.2` & `3.1`), `G1` (`Confirmed & Evidenced Strength`) is reserved for skills backed by verified work impact (`verified_impact`, `1.0`) or concrete work/project evidence (`verified_experience`, `0.85`), whereas skills without concrete evidence belong in `G2` (`Declared Only — Needs Proof`, `0.45` weight) until evidenced via STAR elicitation or a verified project artifact.
   - In `career_engine.py:277-291`, completing a roadmap milestone adds the skill to `completed_milestone_skills` and assigns `evidence_tier = "experience_stated"` (`proficiency_weight = 0.70`).
   - Then, in `categorize_gaps` (`career_engine.py:534`):
     ```python
     if tier in ("verified_impact", "verified_experience", "experience_stated"):
         cat = "G1"
     ```
   - And in `compute_role_readiness` (`career_engine.py:690`):
     ```python
     skill_ratio = (g1_count * 1.0 + g3_count * 0.70 + g2_count * 0.45) / total_demanded
     ```
   - **Consequence:** A candidate who merely clicks the "Completed" checkbox on a `G2` or `G5` roadmap task (without submitting any STAR evidence or proof project) has that skill classified into `G1` (`Confirmed & Evidenced Strength`) and weighted at **`1.0`** in `compute_role_readiness` — the exact same weight as a quantified work achievement!

2. **Violation 2 — Completing a `G6` Preparation Task Fabricates a Statutory License (`web_app.py:3346-3358`):**
   - Roadmap milestones for `G6` are study/preparation tasks (`"Preparing for SOCPA certification gate"`, `"Preparing for SCFHS certification gate"`).
   - Yet `api_career_roadmap_milestone` (`web_app.py:3346-3358`) treats completing a `G6` milestone as holding the official statutory license, writing `norm_cert` (`"SOCPA"`, `"SCFHS"`, `"SCE"`, `"Saudi Bar License"`) directly into `profile["certifications"]` and `profile["structured_certifications"]`.
   - **Consequence:** A candidate lacking mandatory statutory authorization can bypass the `G6` statutory gate (`gates_passed = True`) simply by checking off a preparation milestone on their roadmap.

3. **Violation 3 — Readiness Inflation via `max()` and Incomplete Reversal (`web_app.py:3369-3405`):**
   - `web_app.py:3405`: `actual_readiness = max(int(result.get("current_readiness") or 0), computed_readiness)` overrides the true `computed_readiness` whenever the arbitrary additive milestone impact (`current_rd + impact` in `career_roadmap.py:365`) is higher. This causes `roadmap.current_readiness` (`16%` / `9%`) to diverge from `/api/career/hub`'s `readiness.readiness_score` (`7%` / `4%`).
   - Reversing a `G5` milestone to `"todo"` (`web_app.py:3369-3383`) removes `norm_item` from `completed_milestone_skills` but leaves `norm_item` in `profile["skills"]`, permanently inflating readiness (`1% -> 9% -> 3%`).

---

## 3. Professional Licensing & Market Demand Isolation (`FA-008`)

### Status: `STILL OPEN`

1. **Unsubstantiated Statutory Equivalence in `accounting_finance` (`career_engine.py:47`):**
   - `ROLE_FAMILY_STATUTORY_LICENSES` defines:
     ```python
     "accounting_finance": ({"SOCPA", "CPA", "ACCA"},),
     ```
   - This introduces two domain errors:
     - **Over-blocking non-regulated corporate finance roles:** Every role resolving to `accounting_finance` (including `Financial Analyst`, `Budget Analyst`, `Corporate Accountant`) is subjected to a mandatory statutory gate (`mandatory_gate_passed = False`, capped readiness, label `"Blocked by missing statutory license"`), even though Saudi statutory licensing under SOCPA applies to practicing public accounting / statutory audit signing, not general corporate financial analysis.
     - **Unverified international equivalence for statutory roles:** For roles that *do* require Saudi statutory licensing (e.g., licensed statutory auditor / public accountant in KSA), holding a foreign `CPA` or `ACCA` without SOCPA registration/fellowship does not grant statutory authority in Saudi Arabia. Grouping `CPA` and `ACCA` inside `ROLE_FAMILY_STATUTORY_LICENSES` conflates employer-preferred international certifications with Saudi statutory licensure.

2. **Live Market Corpus Contamination Still Present in Production (`career_engine.py:433-450`):**
   - `_fetch_market_demand` only isolated role-family skills in the `demand_result is None` fallback branch (`lines 453-485`).
   - When `market_corpus` is passed (which every production route in `web_app.py` does), `market_corpus.report(positions=[target_role])` returns every skill co-occurring in any matched job without role-family filtering or minimum frequency thresholds — injecting `ifrs`, `accounting`, `budgeting`, `financial-reporting`, `procurement`, `supply-chain`, and `ui/ux` into `"Data Analyst"` demand and causing `test_rem_203` and `test_rem_204` to fail in the full test suite.

---

## 4. Claim Entailment & Profile Edit Preservation (`FA-010`)

### Status: `PARTIALLY FIXED`

1. **Keyword-Overlap Entailment Bypass (`cv_drafts.py:260-366`):**
   - `verify_claim_entailment` marks any claim with `overlap_ratio >= 0.30` as `SUPPORTED` (`supported: True`) unless caught by narrow regexes:
     - `"led"`, `"managed"`, `"owned"`, `"designed"`, and `"engineered"` are missing from `escalation_words` (`line 310`), so `"Led and managed the Python scripts team for internal reporting"` against `"Assisted senior engineer with Python scripts for internal team reporting"` returns `SUPPORTED` (`supported: True`, `overlap=0.71`).
     - Unmentioned technologies (`"Built Python, Kubernetes, and Terraform scripts..."`) pass as `SUPPORTED` (`overlap=0.62`) because technical entities in the claim are never checked for presence in the source evidence.
     - Currency/multiplier numbers (`"$500K"`, `"10x"`, `"25٪"`) bypass `r"\b\d+(?:\.\d+)?%?\b"`, returning `SUPPORTED`.
     - Qualitative temporal/scope escalations (`"real-time global"`, `"enterprise-wide"`) return `SUPPORTED`.

2. **Falsy Edit Loss & Multi-CV Overwrite in `_candidate_context` (`web_app.py:1308-1310`):**
   - `if field in profile and profile[field]: combined[field] = profile[field]` ignores intentionally cleared fields (`certifications=[]`, `summary=""`, `experience_years=0`) and overwrites newly uploaded or newly activated CVs (`api_cv_upload` line `1151`, `api_cvs_activate` line `1188`) with stale `profile.json` values from a prior CV.

