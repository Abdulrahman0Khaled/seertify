# Economical Agent Final Remediation Handoff (V3 Closure)

## Mission
The Final V2 Targeted Acceptance Verification issued:
**`REJECTED — SPECIFIC BLOCKERS REMAIN`** (`NOT PRODUCTION READY`).

Four findings are now independently verified and closed (`FA-001`, `FA-002`, `FA-006`, `FA-007`). **Do not touch or regress those four areas.**

Your sole task is to fix the **6 remaining concrete blockers** listed below and verify them with real execution before reporting completion.

---

## Step 1 — Restore Truncated `web_app.py` (`Blocker 0`)
- `web_app.py` on disk was truncated at byte `512,000` (`line 7597`: `... [truncated for diff preview]`), causing `SyntaxError: unterminated triple-quoted string literal (detected at line 7597)`.
- Recover the full `HTML_TEMPLATE` from `__pycache__/web_app.cpython-312.pyc` (compiled at `12:10 UTC` before truncation) and restore the `if __name__ == "__main__":` entrypoint from `git show HEAD:web_app.py`.
- Run `python3 -m py_compile web_app.py` and confirm zero syntax errors on disk.

---

## Step 2 — Fix Live `MarketCorpus` Contamination & `_DEMAND_CACHE` (`Blocker 1` — `FA-008` & `FA-009`)
- **Why your own test suite failed (`test_rem_203` & `test_rem_204`):**
  In `career_engine.py:424-488` (`_fetch_market_demand`), `_DEMAND_CACHE` keys only on `(norm_role, norm_loc)` and ignores `market_corpus`. When `TestCareerIntelligenceAPI` runs before `TestFinalRemediationVerification`, `_fetch_market_demand("Data Analyst", market_corpus=_market_corpus())` caches 49 unfiltered skills from `market_corpus.report(...)` (including `ifrs`, `accounting`, `budgeting`, `procurement`, `supply-chain`, `ui/ux`). That causes `test_rem_203` (`'ifrs' in da_skills`) and `test_rem_204` (`readiness_score == 12 < 60`) to fail when running `python3 -m unittest tests/test_career_intelligence.py`!
- **Required Fix in `career_engine.py`:**
  1. Key `_DEMAND_CACHE` by `(norm_role, norm_loc, bool(market_corpus))`.
  2. In `_fetch_market_demand` (`lines 433-450`), when `market_corpus` returns `skill_demand` and `cert_demand`, filter them against the resolved role family (`resolve_role_family(target_role)`) so cross-domain noise (`ifrs`, `vat`, `socpa`, `budgeting`, `procurement`, `ui/ux`) is excluded and core role-family skills dominate the readiness denominator (`total_demanded`).
  3. Verify that `compute_role_readiness(cg, "Data Analyst", market_corpus=_market_corpus())` for the Arabic Data Analyst profile in `test_rem_204` returns `readiness_score >= 60` BOTH with `market_corpus=None` and with `market_corpus=_market_corpus()`.

---

## Step 3 — Fix Readiness & Evidence Integrity (`Blocker 2` — `FA-005`)
1. **Stop fabricating statutory licenses (`web_app.py:3346-3358`):**
   - Remove the `elif gap_cat == "G6":` block that adds `norm_cert` to `profile["certifications"]` and `profile["structured_certifications"]` when a roadmap preparation milestone is marked `"completed"`. Completing a study/preparation milestone must NEVER grant a statutory license.
2. **Stop promoting self-checked milestones to `G1` (`career_engine.py:277-291, 534, 690`):**
   - In `categorize_gaps` (`career_engine.py:534`), only `("verified_impact", "verified_experience")` may be classified as `G1` (`Confirmed & Evidenced Strength`).
   - A skill whose only evidence is `completed_milestone_skills` (`evidence_tier == "experience_stated"` without work history or elicited STAR impact) must NOT be placed into `G1` with `1.0` readiness weight; classify `experience_stated` into `G3` (`0.70` weight) or a dedicated intermediate weight, and only promote a `G2`/`G5` skill to `G1` when backed by STAR elicitation (`verified_impact` / `verified_experience`) or a project entry.
3. **Fix readiness synchronization & reversal (`web_app.py:3369-3405`):**
   - When a `G5` milestone adds a new skill to `profile["skills"]`, record it in `profile["milestone_added_skills"]`; when that milestone is reversed (`new_status != "completed"`), remove it from both `completed_milestone_skills` and `profile["skills"]` (if it was in `milestone_added_skills`).
   - At `web_app.py:3405`, set `actual_readiness = computed_readiness` (do NOT use `max(int(result.get("current_readiness") or 0), computed_readiness)`), and update the SQLite `roadmaps.current_readiness` column to `computed_readiness` so `/api/career/hub` and `/api/career/roadmap/milestone` always agree.

---

## Step 4 — Fix Statutory Gate Scope in `accounting_finance` (`Blocker 3` — `FA-008`)
- In `career_engine.py:45-71`:
  - Do not statutorily gate-block unregulated corporate finance roles (`Financial Analyst`, `Budget Analyst`, `Accountant`) on `SOCPA`, and do not treat foreign `CPA`/`ACCA` as Saudi statutory license equivalents.
  - Keep `ROLE_FAMILY_STATUTORY_LICENSES` strictly for Saudi statutory practice gates (`healthcare_clinical`: `SCFHS`, `engineering_licensed`: `SCE`, `legal_regulatory`: `Saudi Bar License`), or if statutory auditing is gated, gate only explicit statutory audit / chartered public accountant roles on `SOCPA` alone while treating `SOCPA`, `CPA`, `ACCA`, `CFA`, and `CME-1` in general `accounting_finance` as employer-preferred certifications (`G5`), not `G6` statutory blockers.

---

## Step 5 — Fix Advisor Action Serialization, Pathway Card Fields, Arabic `٪`, and E2E DOM Assertions (`Blocker 4` — `FA-003` & `FA-004`)
1. **`web_app.py:3740-3741` (`api_career_advisor_chat`):**
   - Include `a.get("label")` when extracting strings for `actionable_steps` and `suggested_questions`:
     `a.get("action_ar") or a.get("title_ar") or a.get("label") or a.get("action_en") or a.get("title_en") or ""`
     Never fall back to `str(a)` on a dict!
2. **`HTML_TEMPLATE` (`renderCareerHub` pathway cards):**
   - Render `pData.time_to_readiness_ar` / `pData.time_to_readiness_en`, `pData.active_jobs_count`, and `pData.top_3_gaps` on each pathway card.
3. **`career_engine.py:886` (`synthesize_cv_bullet`):**
   - Add `٪` (`U+066A`) to `metric_match` regex: `(?:%|٪| بالمئة|في المئة|...)`.
4. **`tests/real_stack_e2e.cjs`:**
   - Add real Playwright DOM assertions verifying populated content in `#careerGapAnalysisContainer`, `#careerRecommendationsContainer` (including `candidate_eligible: false` warning badge and `proof_projects`), `submitElicitationAnswer`, and `createNewPathDraft` / `viewDraftDiff`.

---

## Step 6 — Fix Arabic Normalization, Claim Entailment, Profile Edit Precedence, and Simulator Latency (`Blocker 5` & `Blocker 6` — `FA-009`, `FA-010`, `PERF-01`)
1. **`market_taxonomy.py:1138-1174` (`normalize_skill_slug`):**
   - Normalize Arabic hamza (`أ`/`إ`/`آ` -> `ا`) and strip leading definite article `ال` on tokens before looking up `ARABIC_SKILL_SYNONYMS`, and add `"سيسكو": "cisco"`. Verify `"البايثون" -> "python"`, `"الاكسل" -> "excel"`, `"سيسكو" -> "cisco"`.
2. **`cv_drafts.py:260-366` (`verify_claim_entailment`):**
   - Add `"led"`, `"managed"`, `"owned"`, `"designed"`, `"engineered"`, `"architected"`, `"قدت"`, `"أدرت"`, `"ادرت"`, `"صممت"` to `escalation_words`.
   - Fix numeric extraction regex to catch currency/multiplier tokens (`$500k`, `500k`, `10x`, `25٪`).
   - Check technical skill/tool tokens and temporal/scope qualifiers (`"real-time"`, `"global"`, `"enterprise-wide"`, `"multi-year"`) in the claim: if the claim introduces a canonical technical skill or scope qualifier absent from the source evidence, classify as `UNSUPPORTED` (`supported: False`).
3. **`web_app.py:1048-1061, 1308-1310` (`api_profile` & `_candidate_context`):**
   - Track explicitly edited fields in `profile["user_edited_fields"]` when `POST /api/profile` is called (and clear `user_edited_fields` when a new CV is uploaded/activated), so `_candidate_context` only overrides CV fields that the user explicitly edited in `POST /api/profile` (including intentionally cleared `[]`/`""` values) without contaminating newly uploaded CVs.
4. **Simulator Performance (`PERF-01`):**
   - Pre-warm or index `MarketCorpus` role demand and restore `assert.ok(simRoundtrip < 500)` in `tests/real_stack_e2e.cjs:139`.

