# Requirements traceability

Status reflects current inspection, not acceptance. “Partial” indicates code exists but a required workflow or verification remains open.

| Requirement area | Design/evidence | Current status |
|---|---|---|
| Repository audit and reuse | [REPOSITORY_AUDIT](REPOSITORY_AUDIT.md), [ARCHITECTURE](ARCHITECTURE.md) | Audited; no second job database added. Existing archive remains the job source. |
| Create new resumes, profile seeding and career-level structure | [FEATURE_SPECIFICATION](FEATURE_SPECIFICATION.md), [DATA_MODEL](DATA_MODEL.md) | Blank/profile-seeded editor and career-level field implemented; career context passes only confirmed facts to the existing engine. |
| Import existing documents and review uncertainty | [PARSING_PIPELINE](PARSING_PIPELINE.md) | PDF/DOCX/TXT/canonical JSON import; source retained, extraction unconfirmed. No HTML/MD input, OCR, or preserve-layout mode. |
| Improve content without unsupported claims | [LLM_DESIGN](LLM_DESIGN.md), [FACT_VERIFICATION](FACT_VERIFICATION.md) | Deterministic checks and narrow optional rewrite with evidence matching are implemented; semantic entailment cannot be guaranteed. No paid calls were made in verification. |
| Tailor to saved job and retain snapshot | [API_CONTRACTS](API_CONTRACTS.md), [DATA_MODEL](DATA_MODEL.md) | Uses existing archive or pasted description; saves job snapshot and separate tailored resume. |
| Editor, comparison, undo and versions | [FEATURE_SPECIFICATION](FEATURE_SPECIFICATION.md), [DATABASE_MIGRATIONS](DATABASE_MIGRATIONS.md) | Revision history, restore, undo/redo, collapsed sections and accept/reject flows implemented; browser suite assertions pass, broader review remains open. |
| ATS parsing and job relevance | [ATS_EVALUATION](ATS_EVALUATION.md), [QUALITY_BENCHMARKS](QUALITY_BENCHMARKS.md) | Explainable keyword/evidence checks only; no calibrated ATS score or human accuracy benchmark. |
| DOCX/PDF rendering and templates | [TEMPLATE_SYSTEM](TEMPLATE_SYSTEM.md), [BILINGUAL_RENDERING](BILINGUAL_RENDERING.md) | Six DOCX styles and bilingual RTL/mixed-run handling implemented and tested; PDF conditional on converter; visual QA across office products pending. |
| API, persistence, ownership and concurrency | [API_CONTRACTS](API_CONTRACTS.md), [DATABASE_MIGRATIONS](DATABASE_MIGRATIONS.md) | Store ownership/concurrency and synthetic migration tests pass; authenticated temporary-workspace test verifies owner isolation and stale-write conflict. Newly added career/route tests and browser rerun after latest UI changes remain pending. |
| Privacy, security and Saudi PDPL context | [SECURITY_PRIVACY](SECURITY_PRIVACY.md) | User scoping, request limits, private responses, isolated parser, bounded converter and adversarial/API tests implemented; production legal and penetration reviews remain. |
| Reliability, cost and performance | [LLM_DESIGN](LLM_DESIGN.md), [QUALITY_BENCHMARKS](QUALITY_BENCHMARKS.md) | Baseline recorded; no feature benchmark or paid call. |
| Regression and acceptance | [TEST_PLAN](TEST_PLAN.md), [INDEPENDENT_REVIEW_HANDOFF](INDEPENDENT_REVIEW_HANDOFF.md) | 65 unique feature tests and browser 34 assertions pass; final full coverage runs passed in two independent batches, 1034 passed, 3 skipped, 0 failed. |
| Open-source evaluation and licensing | [OPEN_SOURCE_EVALUATION](OPEN_SOURCE_EVALUATION.md) | Primary metadata checked; no full dependency/SBOM or legal audit. |
| Staged implementation and final report | [IMPLEMENTATION_TRACKER](IMPLEMENTATION_TRACKER.md), [FINAL_IMPLEMENTATION_REPORT](FINAL_IMPLEMENTATION_REPORT.md) | Phases 0–6 implemented with remaining partials; release gate stays open pending full regression and independent review. |
