# Root Cause Analysis and Architectural Remediation (V2)

## 1. FA-001: P0 Advisor Session Authorization Bypass & IDOR Elimination

### Root Cause
In `career_roadmap.py`, methods `append_advisor_message` and `get_advisor_messages` defaulted `user=None`. When `user` was None or not verified, internal database updates executed:
```sql
UPDATE advisor_sessions SET messages_json=?, updated_at=? WHERE id=?
```
omitting `AND user=?`. This allowed an attacker to mutate or append messages to any session if they obtained or guessed another tenant's session UUID.

### Remediation
1. In `career_roadmap.py`:
   - Updated `append_advisor_message(self, session_id: str, role: str, content: str, metadata: Optional[dict] = None, user: str = None)` to require an explicit non-empty user identifier:
     ```python
     if not user or not str(user).strip():
         raise PermissionError("User identification is strictly mandatory for advisor session modification.")
     ```
   - Enforced database ownership in query:
     ```sql
     UPDATE advisor_sessions SET messages_json=?, updated_at=? WHERE id=? AND user=?
     ```
   - In `get_advisor_messages`, made `user: str` mandatory and enforced `WHERE id=? AND user=?`.
2. In `web_app.py`:
   - Enforced session ownership checks in `api_career_advisor_chat`: if `session_id` belongs to another user, rejects with `HTTP 403 Forbidden`.
   - In Playwright Journey 10, added an adversarial test where Bob attempts to inject messages into Alice's advisor session, verifying HTTP 403 rejection.

---

## 2. FA-003 & FA-004: P1 Frontend/Backend Contract Mismatches

### Root Cause
Seven structural contract divergences existed between the Python backend endpoints and the client-side JavaScript in `web_app.py`:
1. **Certification Recommendations:** The frontend checked `c.is_eligible !== false`. Because backend returned `candidate_eligible` (boolean), `c.is_eligible` was undefined, falsely displaying ineligible certifications with a green badge.
2. **Proof Projects:** Frontend read `recs.portfolio_projects` while backend returned `recs.proof_projects`.
3. **G1-G7 Taxonomy:** Frontend hardcoded inverted labels (e.g. `G1: تراخيص`, `G6: شهادات`), while the canonical specification defined G1 as Verified Strengths and G6 as Statutory Hard Gates.
4. **Advisor Suggested Actions:** Backend returned action objects (`{"action_ar": "...", "action_en": "..."}`). Frontend rendered `act.label || act`, coercing objects into `[object Object]`.
5. **STAR Elicitation Payload:** Frontend sent `{ skill_name, answer }` while backend endpoint `api_cv_elicit_answer` expected `{ skill, user_answer }`. Furthermore, `api_cv_elicit_answer` attempted to call `library.active()` which does not exist on `CVLibrary`.
6. **CV Draft Diff Viewer:** Frontend accessed `data.diff`, `item.type`, and `item.text`. The backend returned `data.entries`, `item.status`, and `item.line`.
7. **Draft Creation Fallback:** When external AI service was unavailable or unconfigured, the endpoint failed without producing a grounded draft.

### Remediation
1. `renderCareerRecommendations`: Updated to inspect `candidate_eligible` first, fallback to `is_eligible`, read `prep_weeks_estimate`, and display an explicit ineligibility warning when ineligible.
2. `renderCareerRecommendations`: Updated to read `recs.proof_projects || recs.portfolio_projects`.
3. `renderCareerGaps`: Implemented canonical 7-category labels and restricted the STAR elicitation button strictly to evidence/articulation gaps (`["G2", "G3", "G4"]`).
4. `sendAdvisorMessage`: Extracted string labels via `act.action_ar || act.label || act.action_en || act.title`.
5. `api_cv_elicit_answer`: Accepted both `skill`/`skill_name` and `user_answer`/`answer`. Replaced `library.active()` with `library.get()`. Persisted synthesized bullets to `profile["experience_entries"]` so evidence survives rebuilds.
6. `viewDraftDiff`: Aligned data keys to `data.entries || data.diff`, `item.line || item.text`, and `item.status || item.type`.
7. `api_cv_drafts`: Implemented truthful deterministic grounded fallback using `reframe_transferable_experience` when external AI is offline.

---

## 3. FA-005: P1 Milestone Lifecycle & Single Source of Truth for Readiness

### Root Cause
Readiness was previously updated in `career_roadmap.py` by adding arbitrary integer impact numbers (`current_rd + impact`) instead of calculating actual readiness through `career_engine.compute_role_readiness`. Furthermore, completing a milestone did not upgrade the candidate's skill matrix tier, leaving it as a `G2` gap.

### Remediation
1. In `career_engine.py`: Supported `completed_milestone_skills` in `build_career_graph`, upgrading completed skills to `experience_stated` (`weight=0.70`, `recency=0.85`), which transitions them out of G2 into G1 without fabricating ungrounded CV bullet claims.
2. In `web_app.py` (`api_career_milestone_status`):
   - Adds/removes completed milestone skills and certifications to `profile.json`.
   - Rebuilds `career_graph = build_career_graph(profile)`.
   - Recomputes deterministic readiness via `compute_role_readiness(career_graph, target_role, market_corpus=_market_corpus())`.
   - Synchronizes `career_roadmaps.current_readiness` in SQLite and updates the active CV in `cv_library`.

---

## 4. FA-008: P1 Statutory Licensing & Contamination Elimination

### Root Cause
Generic professional certifications (e.g. `CPA`, `ACCA`, `STEP`, `NEBOSH`, `CISSP`) had `is_license_gate=True` in the taxonomy catalog, causing them to be treated as mandatory statutory barriers that capped candidate readiness to <= 58% across unrelated roles.

### Remediation
1. In `market_taxonomy.py`:
   - Set `is_license_gate=False` for CPA, ACCA, STEP, NEBOSH, CISSP.
   - Retained `is_license_gate=True` strictly for genuine statutory practice licenses: `SOCPA`, `SCFHS`, `SCE`, `Saudi Bar License`.
   - Restricted `NEBOSH` sectors to `("health_safety_environment",)`.
   - Added `strictly mandatory` to `HARD_GATE_RE`.
2. In `career_engine.py`:
   - Added `is_statutory_license_gate_for_role(cert_canonical, target_role, cand_certs)` helper.
   - For accounting roles, grouped `{"SOCPA", "CPA", "ACCA"}` as an alternative credential OR-group: holding CPA or ACCA satisfies the statutory requirement and suppresses missing gate penalties.

---

## 5. FA-009: P2 Arabic Skill and Certification Normalization

### Root Cause
SQL variations written in Arabic (such as `اس كيو ال` or `قواعد بيانات sql`) and Arabic PMP certificates (`شهادة مدير مشاريع محترف`) failed to map to their canonical counterparts.

### Remediation
1. In `market_taxonomy.py`:
   - Added `"اس كيو ال": "sql"`, `"إس كيو إل": "sql"`, `"اس كيو إل": "sql"`, `"إس كيو ال": "sql"`, `"قواعد بيانات sql": "sql"`, `"قواعد بيانات سيكوال": "sql"` to `ARABIC_SKILL_TRANSLATIONS`.
   - Added `|شهادة\s+مدير\s+مشاريع\s+محترف|مدير\s+مشاريع\s+محترف|إدارة\s+المشاريع\s+الاحترافية` to `CERTIFICATIONS_CATALOG["PMP"]`.
   - Verified that adversarial negative phrases (e.g., `خبرة في العمل الجماعي تحت الضغط`, `شهادة حضور دورة تدريبية`) produce zero false positives.

---

## 6. FA-010: P1 Profile Edit Preservation & Claim Grounding

### Root Cause
1. `PROFILE_EDITABLE_FIELDS` in `web_app.py` filtered out `completed_milestone_skills`, `experience_entries`, `structured_certifications`, and `structured_projects`, causing user updates to drop structured evidence.
2. The claim entailment checker failed to flag seniority escalations and metric fabrications.

### Remediation
1. Added all structured entities and milestone skills to `PROFILE_EDITABLE_FIELDS` in `web_app.py` and `CV_MATCHING_FIELDS` in `cv_library.py`.
2. In `cv_drafts.py`, enhanced `verify_claim_entailment` to detect:
   - Hallucinated numbers and percentages.
   - Magnitude escalations (`doubled`, `tripled`, `revenue`, `profit`, `أرباح`, `ملايين`).
   - Seniority escalations (`spearheaded`, `directed`, `architected`, `founded`, `قاد`, `أدار`).
   - Token overlap ratio below 0.30.

