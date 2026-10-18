# Implementation Agent Handoff — Mandatory Remediation Specification

- **Target Agent:** Economical Implementation Agent
- **Source Audit:** Final Independent Acceptance Audit (`2026-10-17`)
- **Current Verdict:** `REJECTED — FURTHER IMPLEMENTATION REQUIRED`
- **Instructions:** Execute tasks **`REM-201` through `REM-210`** below in order. Do not skip any item, do not weaken existing tests, and do not mark any task complete without running both the Python unit suite and the strengthened Playwright real-stack E2E suite.

---

## Task `REM-201` (`P0` Security) — Fix Cross-User Advisor Session Hijack / IDOR (`FA-001`, `CI-401`)

- **Affected Files:**
  - `web_app.py` (lines `3450–3465`, `api_career_advisor_chat`)
  - `career_roadmap.py` (lines `412–449`, `append_advisor_message`, `get_advisor_messages`)
- **Root Cause:**
  `web_app.py:3453` executes `SELECT * FROM advisor_sessions WHERE id=?` without filtering by `user=?`. Any authenticated user passing another user's `session_id` reads and overwrites that user's advisor session.
- **Required Code Change:**
  1. In `career_roadmap.py`, add a helper `get_advisor_session(self, user: str, session_id: str) -> Optional[dict]` that queries `SELECT * FROM advisor_sessions WHERE id=? AND user=?`, and require `user: str` ownership verification in `append_advisor_message(self, session_id: str, role: str, content: str, user: Optional[str] = None)`.
  2. In `web_app.py:3451-3460`:
     - If `session_id` is provided in payload, verify ownership: if the session exists in `advisor_sessions` with a different `user`, return `jsonify({"error": "Unauthorized access to advisor session"}), 403`.
- **Verification Test:**
  Add `test_rem_201_advisor_session_cross_user_isolation` in `tests/test_career_intelligence.py` and in `tests/real_stack_e2e.cjs` (User B POSTing to `/api/career/advisor/chat` with User A's `session_id` must receive HTTP `403`, and User A's session messages must remain untouched).

---

## Task `REM-202` (`P0` Runtime Crash & AI Memory) — Fix `_ai_service(user)` `TypeError` & Activate `BoundedConversation` (`FA-002`, `CI-401`)

- **Affected Files:**
  - `web_app.py` (line `3499`, `api_career_advisor_chat`)
  - `ai_service.py` (lines `623` and `1184–1197`, `career_advisor_chat`)
- **Root Cause:**
  1. `web_app.py:3499` calls `ai = _ai_service()` with 0 arguments, raising `TypeError: _ai_service() missing 1 required positional argument: 'user'` on 100% of calls.
  2. `BoundedConversation` (`ai_service.py:623`) is never used to bound the conversation history (`max_messages=12`) in `career_advisor_chat`.
- **Required Code Change:**
  1. In `web_app.py:3499`, change `ai = _ai_service()` to `ai = _ai_service(user)` and check `if ai.status(user["id"]).get("enabled"):` before calling `ai.career_advisor_chat(...)`.
  2. In `ai_service.py:career_advisor_chat()`, load `conversation_history` into `BoundedConversation(max_messages=12)` and pass `conv.messages()` into the prompt builder.
- **Verification Test:**
  Add `test_rem_202_advisor_chat_invokes_ai_service_with_user_and_bounded_conversation` using a mock provider on `AIService` to prove `career_advisor_chat` is actually reached through `POST /api/career/advisor/chat` without raising `TypeError`.

---

## Task `REM-203` (`P1` Core Engine Accuracy) — Fix False Statutory Gate Blocking, Domain Contamination & Cert Eligibility (`FA-008`, `AUD-101`, `AUD-102`, `AUD-103`)

- **Affected Files:**
  - `market_taxonomy.py` (lines `253–800`, `818–1110`)
  - `career_engine.py` (lines `380–421`, `515–563`, `656–688`, `1095–1115`)
- **Root Cause:**
  1. `CERTIFICATIONS_CATALOG` lacks Saudi statutory licenses `SCFHS` (`healthcare_medical`), `SCE` (`engineering_construction`), and `Saudi Bar License` (`legal_compliance`); `SOCPA` erroneously lists `"legal_compliance"`; `SHRM`/`CIPD` list `"management"` which substring-matches `"project_management"` and `"product_management"`.
  2. `resolve_role_family("Machine Learning Engineer")` returns `None`.
  3. `_fetch_market_demand()` (`career_engine.py:393-414`) injects 3 skills from every `adjacent_families` entry with `required_jobs: 4, preferred_jobs: 4, percent: 45.0` (which `categorize_gaps` marks as `"required"`) and sets `"percent": 30.0` on every catalog certification (which `categorize_gaps` line 521 marks as `G6` and line 561 puts into `mandatory_statutory_gaps`, causing 15 of 18 role families to be falsely `"Gate-Blocked"`).
  4. `recommend_certifications_and_projects()` (`career_engine.py:671-678`) checks `elif spec.is_license_gate or cert_pct >= 15.0:` before `elif not eligible:`.
- **Required Code Change:**
  1. In `market_taxonomy.py`:
     - Add `SCFHS` (`sectors=("healthcare_medical",), is_license_gate=True`), `SCE` (`sectors=("engineering_construction",), is_license_gate=True`), and `Saudi Bar License` (`sectors=("legal_compliance",), is_license_gate=True`).
     - Remove `"legal_compliance"` from `SOCPA.sectors`, and change `"management"` on `SHRM`/`CIPD` to `"hr_recruitment"`.
     - Add `"machine learning engineer"`, `"artificial intelligence engineer"`, `"business intelligence analyst"` to `data_ai.common_roles`, and in `resolve_role_family()` add token-overlap matching when exact/substring alias matching fails.
  2. In `career_engine.py:_fetch_market_demand()`:
     - Do **not** include `adjacent_families` skills in `fallback_skills` for single-role readiness/gap analysis (or if included as optional stretch skills, set `required_jobs: 0, preferred_jobs: 2, percent: 12.0` and only include primary `role_fam.core_skills` as required core skills).
     - Use exact sector equality `role_fam.canonical in c_spec.sectors` instead of substring `sec in role_fam.canonical`.
     - For `fallback_certs`, set `"percent": 35.0` if `c_spec.is_license_gate` else `12.0`.
  3. In `career_engine.py:categorize_gaps()`:
     - Line 521: Only classify a certification as `G6` (`Mandatory Gate`) if `is_gate` is `True` (or `modality == "required"` and `d_pct >= 40.0`); classify non-gate preferred certifications (`AWS`, `PMP`, `Scrum Master`, etc.) as `G5`.
     - Line 561: Set `"mandatory_statutory_gaps": [g for g in gaps if g.get("is_license_gate") and g.get("category") != "G1"]`.
  4. In `career_engine.py:recommend_certifications_and_projects()` (`lines 667-687`):
     - Check `elif not eligible and not spec.is_license_gate:` **before** `elif spec.is_license_gate or cert_pct >= 15.0:` so ineligible candidates (`cand_years < spec.min_years_exp`) receive `status = "ineligible_seniority_prerequisite"` and `decision = "skip_low_value"`.
- **Verification Test:**
  Add `test_rem_203_gate_blocking_domain_isolation_and_cert_eligibility` verifying:
  - `Software Engineer`, `Data Analyst`, `Product Manager`, `Marketing Specialist` have `mandatory_gate_passed == True`.
  - Unlicensed `Nurse` (`SCFHS`), `Legal Counsel` (`Saudi Bar License`), `Accountant` (`SOCPA`), and `Civil Engineer` (`SCE`) have `mandatory_gate_passed == False` and `readiness_score <= 58`.
  - `Financial Analyst` gaps do not contain `python`, `sql`, `inventory-management`, or `corporate-law`.
  - A 1-year `Project Manager` gets `status == "ineligible_seniority_prerequisite"` on `PMP` (`min_years_exp=3`) and `CBAP` (`min_years_exp=5`).

---

## Task `REM-204` (`P1` Bilingual & Cert Hygiene) — Fix Arabic Skill Normalization & Certification Extraction (`FA-009`, `AUD-105`, `AUD-108`, `AUD-114`)

- **Affected Files:**
  - `career_engine.py` (lines `111–146`, `164–192`)
  - `market_taxonomy.py` (lines `1127–1180`)
  - `market_insights.py` (lines `465–478`)
  - `web_app.py` (lines `870–875`)
- **Required Code Change:**
  1. Create a helper `normalize_skill_Slug(s: str) -> str` in `market_taxonomy.py` (used by `career_engine.py`) that maps Arabic skill names via `ARABIC_SKILL_TRANSLATIONS`, runs `canonical_skill(s)`, and normalizes spaces to hyphens when matching keys in `UNIFIED_SKILL_TAXONOMY` / `ROLE_FAMILIES_CATALOG` (e.g., `"بايثون" -> "python"`, `"تحليل البيانات" -> "data-analysis"`, `"باور بي آي" -> "power-bi"`, `"سيكوال" -> "sql"`), while keeping the original Arabic term in `all_terms` so Arabic experience bullets match!
  2. In `career_engine.py:189`, allow optional Arabic prefixes `(?:[وفبكل])?` before Arabic terms in `skill_re`, and in `market_insights.py:473` allow `(?:[وفبكل])?` before Arabic verbs in `BILINGUAL_ACTION_VERBS`.
  3. In `career_engine.py:131-136`, match candidate certifications against `CERTIFICATION_COMPILED_PATTERNS` (`from market_taxonomy import CERTIFICATION_COMPILED_PATTERNS`) so `"AWS Certified Solutions Architect - Associate"` normalizes to `"AWS Solutions Architect"`.
  4. In `web_app.py:870-874` (`_candidate_context`), do **not** overwrite `profile["certifications"]` with raw `sections["certifications"].splitlines()`.
- **Verification Test:**
  Add `test_rem_204_arabic_cv_readiness_and_cert_normalization` proving that an Arabic Data Analyst CV (`skills: ["بايثون", "سيكوال", "باور بي آي", "اكسل", "تحليل البيانات"]`) achieves `readiness_score >= 60` and `verified_impact` on `"بايثون"`, `"سيكوال"`, and `"باور بي آي"`.

---

## Task `REM-205` (`P1` State Persistence) — Sync Profile Edits (`POST /api/profile` & Elicitation) into `_candidate_context` and `career_graph` (`FA-010`, `AUD-110`)

- **Affected Files:**
  - `web_app.py` (lines `861–879`, `1570–1578`, `3145–3170`)
  - `career_engine.py` (lines `88–108`)
- **Root Cause:**
  When an active CV exists, `_candidate_context(user)` calls `apply_cv_to_profile(profile, cv["parsed"])` which overwrites `profile.json` edits (`skills`, `certifications`, `experience_years`, `title`, `experience_entries`) with `cv["parsed"]`. When no CV exists, `_candidate_context` only builds `career_graph` `if not profile.get("career_graph"):`, returning a stale graph after `POST /api/profile`.
- **Required Code Change:**
  1. In `api_profile` (`POST /api/profile`, `web_app.py:1572-1576`):
     - If ` data` modifies `certifications`, also update `profile["structured_certifications"] = [{"name": c} for c in data["certifications"]]`.
     - Rebuild `profile["career_graph"] = build_career_graph(profile)`.
     - If the user has an active CV in `_cv_library(user)`, also call `library.save_profile(active_cv["id"], {k: profile[k] for k in data if k in CV_MATCHING_FIELDS or k == "career_graph"})`.
  2. In `api_cv_elicit_answer` (`web_app.py:3155-3168`), if an active CV exists in `_cv_library(user)`, also persist `experience_entries` and `career_graph` via `library.save_profile(active_cv["id"], ...)`.
  3. In `_candidate_context` (`web_app.py:861-879`), always rebuild `profile["career_graph"] = build_career_graph(profile, cv.get("parsed") if cv else None, cv_text=cv_raw_text)` after merging `library.profile_for(cv["id"])` and `load_profile(user)` overrides, and in `build_career_graph` (`career_engine.py:88-108`), prefer `profile.get("experience_entries") or parsed.get("experience_entries")` and union `profile.get("certifications")` with `parsed.get("certifications")`.
- **Verification Test:**
  Add `test_rem_205_profile_post_updates_career_hub_with_active_cv` verifying that after uploading a CV and then calling `POST /api/profile` with new skills/certifications/years, `GET /api/career/hub` immediately reflects the updated skills, certifications, and readiness score.

---

## Task `REM-206` (`P1` Gap & Reframer Logic) — Implement `G3` Gap Detection & Fix `reframe_transferable_experience` Key Mismatches (`FA-006`, `CI-201`, `CI-305`)

- **Affected Files:**
  - `career_engine.py` (lines `200–242`, `465–510`, `1190–1268`)
- **Required Code Change:**
  1. In `build_career_graph` (`career_engine.py:200-235`):
     - Check whether matching experience bullets contain strong action verbs (`BILINGUAL_ACTION_VERBS` or `QUANTIFIED_OUTCOME_RE`). If a skill appears in an experience bullet that has neither quantified metrics nor strong action verbs (or is < 6 words), set `evidence_tier = "weak_articulation"` (`weight = 0.65`).
  2. In `categorize_gaps` (`career_engine.py:465-484`):
     - If `tier == "verified_impact"` or `tier == "verified_experience"`: `cat = "G1"`.
     - If `tier == "weak_articulation"`: `cat = "G3"`, `delta = 8`.
     - If `tier == "declared_only"`: `cat = "G2"`, `delta = 6`.
     - Also scan `experience_entries` for entries whose bullets have zero `QUANTIFIED_OUTCOME_RE` matches; if `g_counts["G3"] == 0` and such unquantified experience entries exist, emit a `G3` gap item for the unquantified role (`name: f"صياغة إنجازات {entry.get('title', 'الخبرة العملية')}"`, `type: "experience_articulation"`).
  3. In `reframe_transferable_experience` (`career_engine.py:1196-1245`):
     - Read `target_skills = list(demand.get("skill_demand", {}).keys())` (fallback to `role_fam.core_skills`).
     - For each `exp` in `work_history` (`experience_entries`), support both `exp.get("title") or exp.get("role")`, extract skills from `exp.get("tools_and_skills") or [s["skill"] for s in career_graph.get("skill_matrix", []) if (exp.get("title") in s.get("roles_used", []))]` or from `exp.get("bullets", [])`, check `exp.get("quantified_impact") or any(QUANTIFIED_OUTCOME_RE.search(str(b)) for b in exp.get("bullets", []))`, and link real `evidence_ids` from `skill_matrix`.
     - For each `proj` in `projects`, support both `proj.get("name") or proj.get("title")` and extract tech stack from `proj.get("tech_stack")` or `proj.get("description")`.
- **Verification Test:**
  Add `test_rem_206_g3_detection_and_real_cv_reframer` using a real `parse_cv()` output (not a synthetic fixture) to verify `G3 >= 1` on unquantified bullets and that `reframe_transferable_experience` reframes the candidate's actual skills (`python`, `sql`) with real `ev-...` IDs.

---

## Task `REM-207` (`P1` Roadmap Lifecycle) — Update `current_readiness` and `career_graph` on Milestone Completion (`FA-005`, `CI-302`)

- **Affected Files:**
  - `career_roadmap.py` (lines `341–376`, `update_milestone_status`)
  - `web_app.py` (lines `3220–3232`, `api_career_milestone_status`)
- **Required Code Change:**
  1. In `career_roadmap.py:update_milestone_status`:
     - Fetch the milestone's previous `status` (`old_status = m["status"]`) and `impact = int(m.get("readiness_impact") or 0)`.
     - Calculate the new `current_readiness` on `career_roadmaps`: if `old_status != "completed" and new_status == "completed"`, add `impact` (capped at `min(95, rdmp["current_readiness"] + impact)`); if `old_status == "completed" and new_status != "completed"`, subtract `impact` (`max(0, rdmp["current_readiness"] - impact)`).
     - `UPDATE career_roadmaps SET current_readiness=?, updated_at=? WHERE id=?` and return `"current_readiness": new_readiness` in the returned dict.
  2. In `web_app.py`:
     - Register both `@app.route("/api/career/roadmap/milestones/<milestone_id>/status", methods=["POST", "PATCH"])` and `@app.route("/api/career/roadmap/milestone", methods=["PATCH", "POST"])`.
     - When `new_status == "completed"` and `res.get("closes_gap")` has a skill/project (e.g., `G2:sql`, `G4:sql`, `G5:sql`), add that skill to the user's `profile["skills"]`, rebuild `profile["career_graph"]`, and save the profile.
- **Verification Test:**
  Add `test_rem_207_milestone_completion_increases_readiness_and_updates_graph`.

---

## Task `REM-208` (`P1` Career Hub UI & Bindings) — Render All 4 Career Hub Subsections & Fix Simulator/Advisor/Pathway JS Bindings (`FA-003`, `CI-301`, `CI-303`, `CI-304`, `CI-401`)

- **Affected Files:**
  - `web_app.py` (HTML around lines `4727–4871` and JS around lines `7535–7844`)
- **Required Code Change:**
  1. **Add Missing Subsections in `#content-career` HTML & `renderCareerHub(data)` (`CI-303`):**
     - Add `#careerGapAnalysisContainer`: render category summary badges (`G1` through `G7` counts from `data.gaps.breakdown_by_category`) and the top priority gap cards (`data.gaps.top_priority_gaps` showing `name`, `category_name_ar`, `demand_percent`, `priority_score`, `action_ar`, and a button to open Elicitation for `G2`/`G3`/`G4` gaps).
     - Add `#careerRecommendationsContainer`: render `data.recommendations.certifications` (showing `title_ar`, `decision`, `rationale_ar`, `prep_weeks_estimate`) and `data.recommendations.proof_projects` (showing `project_name_ar`, `recommended_tech_stack`, `deliverables_ar`).
  2. **Fix Pathway Cards & Header in `renderCareerHub(data)` (`CI-301`, `web_app.py:7549, 7604`):**
     - Bind `readiness.fit_tier_ar || readiness.readiness_judgment_ar`.
     - On each pathway card (`#pathwayCurrentFit`, `#pathwayAdjacentPivot`, `#pathwayVerticalProg`, `#pathwayBridgeRole`), render `pData.strategic_rationale_ar || pData.description_ar`, `pData.time_to_readiness_ar`, `pData.risk_level`, `pData.active_jobs_count`, and `pData.top_3_gaps`.
  3. **Fix Simulator Bindings in `runRoleSimulation()` (`CI-304`, `web_app.py:7711-7729`):**
     - Bind `sim.readiness_judgment_ar || sim.judgment_ar || sim.fit_band`.
     - Bind `const gateBlocked = (sim.mandatory_gate_passed === false) || Boolean(sim.statutory_blocked);`.
     - Bind `const steps = sim.fastest_3_steps || sim.fastest_steps || [];` and for each step render `s.title_ar || s.action_ar || s.title_en` and `s.impact_points || s.delta`.
  4. **Fix Advisor Chat Bindings in `sendAdvisorMessage()` (`CI-401`, `web_app.py:7795-7827`):**
     - Include `session_id: advisorSessionId` and `target_role` in the `POST /api/career/advisor/chat` JSON body, and update `if (data.session_id) advisorSessionId = data.session_id;`.
     - Bind `const citations = data.evidence_ids || data.citations || [];` and `const pills = data.suggested_actions || data.actionable_steps || data.suggested_questions || [];` (supporting both string items and `{action_ar, type}` objects).
- **Verification Test:**
  Update `tests/real_stack_e2e.cjs` to assert that `#careerGapAnalysisContainer` and `#careerRecommendationsContainer` contain rendered cards, `#simStepsList` contains actual step titles (not `"لا توجد خطوات إضافية مطلوبة"`), and `#advisorActionPills` contains `>= 1` pill.

---

## Task `REM-209` (`P1` CV Studio UI & Entailment) — Wire Interactive CV Elicitation (`CI-203`), Pathway Variants & Claim Entailment Verification (`CI-204`, `FA-004`, `AUD-107`)

- **Affected Files:**
  - `cv_drafts.py` (lines `92–125`, `270–340`, `420–444`)
  - `web_app.py` (lines `2990–3010`, `3051–3177`, plus CV Studio / Career Hub HTML & JS)
- **Required Code Change:**
  1. **Claim Entailment Verification (`cv_drafts.py` & `AUD-107`):**
     - Add `verify_claim_entailment(claim_text: str, evidence_texts: list[str]) -> dict` in `cv_drafts.py`:
       - Check that any numbers/percentages (`\d+%`, `\d+x`, currency) in `claim_text` also appear in `evidence_texts`; if `claim_text` introduces fabricated numbers not present in the referenced evidence, return `{"status": "HALLUCINATED_METRIC", "supported": False}`.
       - Compute content token overlap (excluding stopwords) between `claim_text` and `evidence_texts`; if overlap ratio `< 0.25`, return `{"status": "UNVERIFIED_CLAIM", "supported": False}`; otherwise return `{"status": "SUPPORTED", "supported": True}`.
     - Call `verify_claim_entailment` in `CVDraftStore.diff()` (`cv_drafts.py:420-444`) so each diff entry includes `"entailment_status": "SUPPORTED" | "UNVERIFIED_CLAIM" | "HALLUCINATED_METRIC"`.
  2. **Pass `target_pathway` and `target_role` in `POST /api/cv/drafts` (`web_app.py:3002`):**
     - Pass `target_pathway=payload.get("target_pathway", "")` and `target_role=payload.get("target_role", "")` to `store.create(...)`.
  3. **Wire Frontend UI for `CI-203` & `CI-204` (`web_app.py` HTML/JS):**
     - Add an **Interactive Skill Elicitation (`CI-203`)** panel/modal in Career Hub / CV Studio that loads `GET /api/cv/elicit-questions`, lets the user type an answer and submit to `POST /api/cv/elicit-answer`, and displays the resulting `synthesized_bullet_ar` and `[ev-user-...]` badge.
     - Add a **Draft Diff & Entailment Viewer (`CI-204`)** button/panel in CV Studio that calls `GET /api/cv/drafts/<draft_id>/diff` and renders added/unchanged lines with their `[ev-...]` tags and `entailment_status` badges.
- **Verification Test:**
  Add unit tests in `tests/test_career_intelligence.py` for `verify_claim_entailment` (`SUPPORTED` vs `UNVERIFIED_CLAIM` vs `HALLUCINATED_METRIC`) and a browser journey in `tests/real_stack_e2e.cjs` exercising the Elicitation UI and Draft Diff UI.

---

## Task `REM-210` (`P1` Outcome Diagnostics & Documentation) — Align Tracker Statuses (`CI-402`, `FA-007`) & Fix Audit Documentation (`AUD-115`, `AUD-116`)

- **Affected Files:**
  - `career_engine.py` (lines `957–1008`, `diagnose_application_outcomes`)
  - `docs/career-intelligence-implementation/tickets/CI-103.md`
  - `docs/career-intelligence-implementation/DEVIATIONS.md`
  - `docs/career-intelligence-implementation/FINAL_AUDIT_PACKAGE.md`
- **Required Code Change:**
  1. In `career_engine.py:diagnose_application_outcomes()`:
     - Map tracker statuses `"interview"` -> `"interviewing"` and `"offer"` / `"hired"` -> `"offered"` so `status_counts` and `interview_conversion_rate` work with `web_app.py`'s `TRACKER_STATUSES` (`{"saved", "applied", "interview", "offer", "hired", "rejected"}`).
     - If `job.get("skills")` is empty on a tracker item, also extract skills from `job.get("notes", "")` and `job.get("title", "")` via `extract_skills`.
  2. Update `docs/career-intelligence-implementation/tickets/CI-103.md` to accurately describe `cv_library.py`'s `library.json` persistence (removing false references to `cv_records` and `cv_library.sqlite3`), record architectural deviations in `DEVIATIONS.md`, and align `FINAL_AUDIT_PACKAGE.md` Section 2 with `docs/career-intelligence-audit/phase-1/FINDINGS.md`.

