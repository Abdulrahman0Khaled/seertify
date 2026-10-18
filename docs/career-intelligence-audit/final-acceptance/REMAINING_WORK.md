# Remaining Work Classification

- **Audit Date:** 2026-10-17
- **Status:** Categorized into **Category A (Mandatory Remediation Before Acceptance)**, **Category B (Nonblocking Improvements)**, and **Category C (Future Roadmap Enhancements)**.

---

## Category A — Mandatory Remediation Before Acceptance (Blocking `P0` / `P1`)

All 10 items below are within the approved scope of `CI-101` through `CI-404` and **must** be fixed and verified before the Career Intelligence platform can be accepted:

1. **`REM-201` (`P0` Security — `FA-001`, `CI-401`):** Enforce user ownership on `advisor_sessions` in `web_app.py:3452-3455` (`SELECT * FROM advisor_sessions WHERE id=? AND user=?`) and `career_roadmap.py` (`append_advisor_message`, `get_advisor_messages`), returning HTTP `403` when another user's `session_id` is supplied.
2. **`REM-202` (`P0` Runtime Crash & Memory — `FA-002`, `CI-401`):** Fix `_ai_service()` call in `web_app.py:3499` to pass `user` (`_ai_service(user)`), and wire `BoundedConversation(max_messages=12)` (`ai_service.py:623`) into `AIService.career_advisor_chat()` (`ai_service.py:1184-1197`).
3. **`REM-203` (`P1` Statutory Gates, Domain Contamination & Eligibility — `FA-008`, `AUD-101`, `AUD-102`, `AUD-103`, `CI-101`, `CI-201`, `CI-202`, `CI-304`):**
   - Add regulated Saudi statutory licenses (`SCFHS` for `healthcare_medical`, `SCE` for `engineering_construction`, `Saudi Bar License` for `legal_compliance`) to `CERTIFICATIONS_CATALOG` in `market_taxonomy.py`, remove `"legal_compliance"` from `SOCPA.sectors`, and replace generic `"management"` on `SHRM`/`CIPD` with `"hr_recruitment"` so they do not substring-match `"project_management"` / `"product_management"`.
   - Add `"machine learning engineer"` (and common variants) to `data_ai.common_roles` and improve token-overlap fallback in `resolve_role_family()`.
   - In `_fetch_market_demand()` (`career_engine.py:393-414`):
     - Do **not** inject `adjacent_families` skills as `required_jobs: 4 >= preferred_jobs: 4` (`percent: 45.0`) into target role demand; either omit adjacent-family skills from single-role gap analysis or mark them strictly as low-share `"preferred"` (`required_jobs: 0, preferred_jobs: 2, percent: 15.0`) and exclude them from `core_skills`.
     - For `fallback_certs`, assign `"percent": 35.0` only when `c_spec.is_license_gate` is `True` and `"percent": 12.0` when `c_spec.is_license_gate` is `False`, and in `categorize_gaps()` (`career_engine.py:561`), restrict `mandatory_statutory_gaps` to `[g for g in gaps if g.get("is_license_gate") and g.get("category") != "G1"]` so non-license certifications (`AWS`, `Scrum Master`, `PMP`, etc.) never trigger `"Gate-Blocked (Missing Statutory License)"`.
   - In `recommend_certifications_and_projects()` (`career_engine.py:671-678`), check `elif not eligible and not spec.is_license_gate:` **before** `elif cert_pct >= 15.0:` so candidates with `< min_years_exp` receive `status = "ineligible_seniority_prerequisite"` (`decision = "skip_low_value"`) for `PMP`/`CBAP`.
4. **`REM-204` (`P1` Arabic Skill Normalization & Cert Validation — `FA-009`, `AUD-105`, `AUD-108`, `CI-103`):**
   - Normalize Arabic skill names in `build_career_graph()` (`career_engine.py:164-191`) using `ARABIC_SKILL_TRANSLATIONS` (and unify space vs hyphen canonical names between `cv_parser.canonical_skill` and `market_taxonomy.UNIFIED_SKILL_TAXONOMY`, e.g., `"data analysis"` <-> `"data-analysis"`), and allow optional Arabic conjunction prefixes `(?:[وفبكل])?` in `skill_re` and `BILINGUAL_ACTION_VERBS` (`AUD-114`).
   - In `build_career_graph()` (`career_engine.py:130-145`), match candidate certifications against `CERTIFICATION_COMPILED_PATTERNS` in addition to exact canonical names.
   - In `_candidate_context()` (`web_app.py:871-873`), remove the raw newline overwrite of `profile["certifications"]` (keep structured/parsed certifications).
5. **`REM-205` (`P1` Profile Edit Persistence & Career Graph Sync — `FA-010`, `AUD-110`, `CI-103`, `CI-203`):**
   - In `api_profile` (`POST /api/profile`, `web_app.py:1572-1575`), when an active CV exists in `_cv_library(user)`, also persist matching editable fields (`skills`, `certifications`, `experience_years`, `title`, `summary`, `education`, `experience`, `projects`, `target_roles`) via `library.save_profile(active_cv_id, ...)` AND always rebuild `profile["career_graph"] = build_career_graph(profile)` before saving `profile.json`.
   - In `_candidate_context()` (`web_app.py:861-879`) and `build_career_graph()` (`career_engine.py:88-108`), ensure user-edited profile fields (`profile.get("skills")`, `profile.get("certifications")`, `profile.get("experience_entries")`, `profile.get("experience_years")`, `profile.get("title")`) take precedence over raw `cv["parsed"]` defaults so `POST /api/profile` and `POST /api/cv/elicit-answer` edits are never wiped out.
6. **`REM-206` (`P1` `G3` Gap Detection & Experience Reframer — `FA-006`, `CI-201`, `CI-305`):**
   - In `build_career_graph()` (`career_engine.py:224-230`), distinguish `verified_impact` (quantified bullet) from `verified_experience` (unquantified bullet), and in `categorize_gaps()` (`career_engine.py:465-472`), classify skills that are only evidenced in weak/unquantified bullets lacking action verbs/metrics (or experience entries lacking quantified impact) into `G3` (`Poorly Articulated Experience`).
   - In `reframe_transferable_experience()` (`career_engine.py:1196-1245`), read `list(demand.get("skill_demand", {}).keys())` instead of `demand.get("skills_demanded", [])`, and extract candidate skills, bullets, and `ev-...` IDs from actual `build_career_graph` structures (`experience_entries[].title`, `bullets`, `projects[].name`, `description`, `skill_matrix[].evidence_ids`).
7. **`REM-207` (`P1` Dynamic Roadmap Readiness & Graph Update on Milestone Completion — `FA-005`, `CI-302`):**
   - When a milestone is marked `"completed"` in `update_milestone_status()` (`career_roadmap.py:341-376`) and `api_career_milestone_status()` (`web_app.py:3220-3232`, plus alias `PATCH /api/career/roadmap/milestone`), recalculate and update `career_roadmaps.current_readiness` in SQLite (adding `readiness_impact` up to `95` when transitioning to `completed`, or subtracting when un-completing) and update the user's `profile.json` / `career_graph` with the closed gap skill/project.
8. **`REM-208` (`P1` Career Hub UI Subsections & JS Property Bindings — `FA-003`, `CI-301`, `CI-303`, `CI-304`, `CI-401`):**
   - Add the 2 missing subsections to `#content-career` (`web_app.py` HTML & `renderCareerHub`):
     1. **7-Category Gap Analysis (`G1–G7`)** rendering `data.gaps.breakdown_by_category` and `data.gaps.top_priority_gaps` with priority scores, demand shares, and action buttons.
     2. **Certifications & Proof-Projects ROI (`CI-202`)** rendering `data.recommendations.certifications` (with ROI badge & eligibility status) and `data.recommendations.proof_projects` (with tech stack & deliverables).
   - Fix all broken JS property bindings in `web_app.py`:
     - `renderCareerHub`: `readiness.fit_tier_ar || readiness.readiness_judgment_ar`, and on pathway cards render `pData.strategic_rationale_ar`, `pData.top_3_gaps`, `pData.time_to_readiness_ar`, `pData.risk_level`, `pData.active_jobs_count`.
     - `runRoleSimulation`: bind `sim.fastest_3_steps` (and `s.title_ar`), `sim.readiness_judgment_ar`, and `!sim.mandatory_gate_passed`.
     - `sendAdvisorMessage`: send `session_id: advisorSessionId` in POST body, store `advisorSessionId = data.session_id`, and bind `data.suggested_actions`, `data.evidence_ids`, and `data.market_facts_used`.
9. **`REM-209` (`P1` Frontend UI Integration for `CI-203` Elicitation & `CI-204` CV Variants / Entailment Diff Viewer — `FA-004`, `AUD-107`):**
   - Wire `/api/cv/elicit-questions` and `/api/cv/elicit-answer` into the UI (Career Hub / CV Studio) so users can view interactive elicitation questions for `G2`/`G3`/`G4` gaps, submit answers, and immediately see the synthesized bilingual bullet (`ev-user-N`).
   - Pass `target_pathway` and `target_role` in `POST /api/cv/drafts` (`web_app.py:3002`), implement genuine lexical/metric entailment verification (`SUPPORTED` / `UNVERIFIED_CLAIM` / `HALLUCINATED_METRIC`) in `cv_drafts.py` (`diff()` and draft validation), and wire a "Compare & Verify Entailment" (`GET /api/cv/drafts/<id>/diff`) view in CV Studio.
10. **`REM-210` (`P1` Tracker Status Alignment in `CI-402` & Documentation Corrections `AUD-115`/`AUD-116` — `FA-007`):**
    - In `diagnose_application_outcomes()` (`career_engine.py:957-1000`), normalize `"interview"` -> `"interviewing"` and `"offer"` / `"hired"` -> `"offered"`, and extract skills from `job.get("notes")` / `job.get("title")` when `job.get("skills")` is empty.
    - Correct `docs/career-intelligence-implementation/tickets/CI-103.md` (remove false `cv_library.sqlite3` claims), `DEVIATIONS.md`, and `FINAL_AUDIT_PACKAGE.md`, and strengthen `tests/real_stack_e2e.cjs` and `tests/test_career_intelligence.py` with content-level assertions.

---

## Category B — Nonblocking Improvements

1. **Quantified Role Detection in `detect_certificate_saturation` (`career_engine.py:1048`):** Check `QUANTIFIED_OUTCOME_RE.search` across `w.get("bullets", [])` in addition to `w.get("quantified_impact")` when counting `quantified_roles_count`.
2. **Multiprocessing Fork Deprecation Warning in Tests:** Python 3.12 emits `DeprecationWarning: This process is multi-threaded, use of fork() may lead to deadlocks in the child` during test discovery; configure `multiprocessing.set_start_method("spawn", force=True)` where applicable.

---

## Category C — Future Enhancements (Out of Current Scope — Do Not Implement Now)

1. Vector-embedding semantic similarity for `MarketCorpus` skill clustering (explicitly out of scope per `DEC-001` zero-new-dependencies constraint).
2. Live external certification verification APIs (e.g., Credly/PMI live badge lookup).

