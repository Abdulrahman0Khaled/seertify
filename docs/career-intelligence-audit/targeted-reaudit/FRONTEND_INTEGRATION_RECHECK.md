# Targeted Re-Audit — Frontend & Backend Integration Contract Recheck (`FA-003` & `FA-004`)

## 1. Executive Summary

Independent inspection of the Career Hub frontend JavaScript in `web_app.py` (`lines 7773–8347`) against the backend API endpoints (`/api/career/hub`, `/api/career/advisor/chat`, `/api/cv/elicit-answer`, `/api/cv/drafts`, `/api/cv/drafts/<id>/diff`) revealed **7 broken frontend/backend contracts**.

Although the implementation agent added the missing HTML containers (`#careerGapAnalysisContainer`, `#careerRecommendationsContainer`, `#careerCvDraftsContainer`), the JavaScript functions populating those containers read property names that **do not exist** in the backend responses. As a result, **`FA-003` (`REM-208`) and `FA-004` (`REM-209`) remain `STILL OPEN`**.

---

## 2. Detailed Contract Mismatches in `FA-003` (`REM-208`)

### 2.1 Broken Certification Recommendations Rendering (`web_app.py:7947-7965` vs `career_engine.py:748-759`)
- **Backend schema (`recommend_certifications` in `career_engine.py:748-759`):**
  ```json
  {
    "certification": "PMP",
    "title_ar": "إدارة المشاريع الاحترافية (PMP)",
    "title_en": "Project Management Professional (PMP)",
    "category": "project_management",
    "is_license_gate": false,
    "candidate_eligible": false,
    "eligibility_status": "ineligible_seniority_prerequisite",
    "decision": "defer_prerequisite_not_met",
    "rationale_ar": "الشهادة مطلوبة في السوق (85%)، لكنها تتطلب خبرة عملية لا تقل عن 3 سنوات بينما خبرتك الحالية 1.0 سنة.",
    "market_demand_percent": 85.0,
    "prep_weeks_estimate": 8
  }
  ```
- **Frontend JS (`renderCareerRecommendations` in `web_app.py:7948-7963`):**
  ```javascript
  const isElig = c.is_eligible !== false;
  const eligBadge = isElig
    ? `<span ...>مؤهل للتقديم</span>`
    : `<span ...>غير مؤهل حالياً (${escapeHtml(c.ineligibility_reason_ar || "نقص متطلبات")})</span>`;
  ...
  <div>${escapeHtml(c.title || c.canonical_name || "")}</div>
  <div>الجهة: ${escapeHtml(c.vendor || "عام")} • المدة: ${escapeHtml(c.duration_weeks || 4)} أسابيع • التكلفة: ${escapeHtml(c.cost || "متوسط")}</div>
  ```
- **User-Facing Failure:**
  1. `c.title` and `c.canonical_name` are both `undefined` -> **every certification card renders an empty title (`""`)**.
  2. `c.is_eligible` is `undefined`, so `c.is_eligible !== false` is **always `true`** -> **even ineligible certifications (`candidate_eligible: false`) render a green `"مؤهل للتقديم"` badge**!
  3. `c.vendor`, `c.duration_weeks`, `c.cost`, and `c.ineligibility_reason_ar` are all `undefined`, so every card displays `"الجهة: عام • المدة: 4 أسابيع • التكلفة: متوسط"` and ignores `c.prep_weeks_estimate`, `c.rationale_ar`, and `c.market_demand_percent`.

### 2.2 Broken Proof Projects Rendering (`web_app.py:7972-7991` vs `career_engine.py:806-822`)
- **Backend schema (`recommend_proof_projects` in `career_engine.py:806-822`):**
  Returns `{"target_role": ..., "proof_projects": [...]}` where each project item has:
  `project_name_ar`, `project_name_en`, `closes_gaps`, `gap_categories_addressed`, `deliverable`, `recommended_tech_stack`, `estimated_hours`, `rationale_ar`.
- **Frontend JS (`renderCareerRecommendations` in `web_app.py:7972-7988`):**
  ```javascript
  const projs = recs.portfolio_projects || [];
  ```
  And inside the loop reads `p.title_ar || p.title`, `p.skills_practiced`, `p.time_commitment_hours`, `p.deliverable_ar || p.description_ar`.
- **User-Facing Failure:**
  `recs.portfolio_projects` is **always `undefined`**, so `projs` is always `[]` and `#careerProjectRecommendationsList` **always displays `"لا توجد مشاريع إضافية مقترحة حالياً."`**!

### 2.3 Broken Gap Analysis Taxonomy Labels, Modality & Elicitation Scope (`web_app.py:7884-7937`)
- **Wrong G1–G7 Category Names (`web_app.py:7889-7895`):**
  The JS hardcodes:
  - `G1: "G1: تراخيص"` (Actual `G1` is `"نقطة قوة مُثبتة"` / Verified Strength!)
  - `G5: "G5: مشاريع"` (Actual `G5` is `"فجوة مهارة قابلة للتعلم"` / Learnable Skill Gap!)
  - `G6: "G6: شهادات"` (Actual `G6` is `"بوابة ترخيص نظامي إلزامي"` / Mandatory License Gate!)
  - `G7: "G7: سوق"` (Actual `G7` is `"فجوة خبرة عميقة أو أقدمية"` / Seniority Gap!)
- **Wrong Modality Check (`web_app.py:7919`):**
  Checks `const isReq = g.required !== false;` (`g.required` is `undefined`; backend returns `g.modality === "required"` or `"preferred"`), so preferred skills are falsely badged `"إلزامي"`.
- **Unscoped STAR Elicitation Button (`web_app.py:7929`):**
  Renders the `"استخراج أدلة الإنجاز (STAR)"` button on **every** gap, including `G5` (missing learnable skills), `G6` (missing statutory licenses), and `G7` (missing years of experience), whereas `CI-203` scopes evidence elicitation to `G2`, `G3`, and `G4`.

### 2.4 Incomplete Pathway Cards (`web_app.py:7785-7805` vs `career_engine.py:890-915`)
- `renderCareerHub` reads `pData.description_ar` (`undefined`; backend returns `pData.strategic_rationale_ar`), and omits `pData.time_to_readiness_ar`, `pData.risk_level`, `pData.active_jobs_count`, and `pData.top_3_gaps`.

### 2.5 `[object Object]` on Advisor Recommended Action Pills (`web_app.py:8325-8336` vs `3629-3645`)
- Backend `_deterministic_advisor_reply` returns `recommended_actions` items with `{type, action_ar, action_en}`.
- Frontend `sendAdvisorMessage` (`web_app.py:8328`) sets `btn.textContent = act.label || act;`. Since `act.label` is `undefined` and `act` is an Object, the browser renders literal **`"[object Object]"`** on every action pill!

---

## 3. Detailed Contract Mismatches in `FA-004` (`REM-209`)

### 3.1 STAR Elicitation Submission Always Returns HTTP 400 (`web_app.py:8060-8068` vs `3141-3149`)
- **Frontend (`submitElicitationAnswer`, `web_app.py:8063`):**
  ```javascript
  body: JSON.stringify({ skill_name: skillName, question: question, answer: answer, target_role: roleTitle })
  ```
- **Backend (`api_cv_elicit_answer`, `web_app.py:3146-3149`):**
  ```python
  skill = (payload.get("skill") or "").strip()
  user_answer = (payload.get("user_answer") or "").strip()
  if not skill or not user_answer:
      return jsonify({"error": "Skill and user_answer are required", "code": "BAD_REQUEST"}), 400
  ```
- **Additional Backend Crashes & Persistence Loss in `api_cv_elicit_answer`:**
  1. Line `3198` calls `active_cv = library.active()`, which raises `AttributeError: 'CVLibrary' object has no attribute 'active'` whenever the user has a CV in `CVLibrary`.
  2. `_candidate_context` (`web_app.py:1286, 1306`) unconditionally calls `build_career_graph(profile)` on every `/api/career/hub` request. Because `api_cv_elicit_answer` only mutates `career_graph` in `profile.json` without appending the synthesized bullet to `profile["experience"]` / `profile["experience_entries"]` (or loading `store.list_elicited_facts` inside `build_career_graph`), the next `/api/career/hub` call wipes out the `verified_impact` upgrade!

### 3.2 CV Draft Diff Viewer Always Shows Empty State (`web_app.py:8114-8126` vs `cv_drafts.py:452-466`)
- **Backend (`CVDraftStore.diff` in `cv_drafts.py:452-466`):**
  Returns `{"ok": True, "draft_id": ..., "entries": [{"line": ..., "status": "added"|"unchanged", "entailment": ...}], "summary": ...}`.
- **Frontend (`viewDraftDiff` in `web_app.py:8114-8126`):**
  Reads `const diffLines = data.diff || [];`, `item.type === "addition"`, and `item.text`.
- **User-Facing Failure:**
  `data.diff` is `undefined`, so `diffLines.length` is always `0` and the modal **always renders `"لا توجد فروقات بين المسودة والسيرة الأساسية."`**!

### 3.3 Creating a Pathway CV Draft Fails in UI & Offline Mode (`web_app.py:8146-8166` vs `3295-3365`)
- Frontend `createNewPathDraft` (`web_app.py:8159`) checks `if (data && data.success)`, whereas `POST /api/cv/drafts` returns `{"ok": True, "draft": draft}`. Thus the UI always falls into the `else` branch and shows an error toast (`"تعذر إنشاء المسودة"`).
- Furthermore, when no external AI provider key is configured, `POST /api/cv/drafts` (`web_app.py:3331-3342`) returns an error instead of creating a deterministic pathway-tailored CV draft from the candidate's grounded profile and `reframe_transferable_experience`.

