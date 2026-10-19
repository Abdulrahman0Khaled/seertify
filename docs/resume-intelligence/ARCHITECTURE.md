# Architecture

Status: scoped implementation reviewed; separate product-release work remains. Audit basis: [repository audit](REPOSITORY_AUDIT.md), starting commit `1f2c4f9`.

```text
authenticated Flask workspace
  ├─ resume_routes.py ── existing job_archive.sqlite3 (read selected job only)
  ├─ resume_model.py ── canonical JSON Resume-shaped data + evidence
  ├─ resume_store.py ── private per-user resume_studio.sqlite3 + revisions
  ├─ resume_intelligence.py ── deterministic analysis / suggestions / tailoring
  ├─ resume_career.py ── confirmed facts only into the existing career engine
  ├─ resume_documents.py ── bounded import, DOCX export, optional configured PDF
  ├─ resume_quality.py ── local page readability diagnostics and layout fallback
  ├─ resume_fact_guard.py ── source alignment, confirmation blockers, rewrite comparison
  └─ resume_ingestion.py ── isolated PDF preflight + optional sanitized-page OCR coordinator
```

Each component operates within `user_spaces/<authenticated-id>`. The browser never chooses the user identity. Job records remain in the existing shared archive; a resume target may keep a point-in-time description snapshot, but no job corpus is copied into the resume store. Existing CV originals, legacy drafts, and `profile.json` remain separate. Importing profile facts is an explicit copy into a reviewable resume.

The canonical data model holds editable content; the original file and complete checksummed transcript remain independent source evidence. Extraction, field mapping, fact review and wording proposals are distinct steps. An export is not considered successful until its content is independently read back and checked. AI provider work is optional and stays behind existing configuration and quotas. Ordinary AI text tasks redact contact details; selected OCR pages intentionally include visible contact details needed for faithful transcription, with a per-upload notice. Deterministic features work without a provider. See [external processing](EXTERNAL_PROCESSING.md) and [fact gates](FACT_VERIFICATION.md).

Current limits: no production deployment, no verified OCR accuracy corpus, no configured/verified PDF converter, and no preservation of arbitrary Word layouts. External OCR is optional and requires active provider configuration; local preflight selects sparse pages, enforces source/page budgets, and sends only a sanitized subset. OCR facts remain unconfirmed. Career analysis reads only confirmed profile facts. The application-link action records a drafted tracker row and performs no submission. See [implementation tracker](IMPLEMENTATION_TRACKER.md).
