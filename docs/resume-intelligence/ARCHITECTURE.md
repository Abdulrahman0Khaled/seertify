# Architecture

Status: implementation in progress. Audit basis: [repository audit](REPOSITORY_AUDIT.md), starting commit `1f2c4f9`.

```text
authenticated Flask workspace
  ├─ resume_routes.py ── existing job_archive.sqlite3 (read selected job only)
  ├─ resume_model.py ── canonical JSON Resume-shaped data + evidence
  ├─ resume_store.py ── private per-user resume_studio.sqlite3 + revisions
  ├─ resume_intelligence.py ── deterministic analysis / suggestions / tailoring
  ├─ resume_career.py ── confirmed facts only into the existing career engine
  └─ resume_documents.py ── bounded import, DOCX export, optional configured PDF
```

Each component operates within `user_spaces/<authenticated-id>`. The browser never chooses the user identity. Job records remain in the existing shared archive; a resume target may keep a point-in-time description snapshot, but no job corpus is copied into the resume store. Existing CV originals, legacy drafts, and `profile.json` remain separate. Importing profile facts is an explicit copy into a reviewable resume.

The model is the content source of truth. Files are imports or exports. An export is not considered successful until its content is independently read back and checked. AI provider work is optional and must stay behind existing configuration, privacy redaction and quotas; deterministic features must work without a provider.

Current limits: no production deployment, no OCR service, no configured/verified PDF converter, and no preservation of arbitrary Word layouts. Career analysis reads only confirmed profile facts. The application-link action records a drafted tracker row and performs no submission. See [implementation tracker](IMPLEMENTATION_TRACKER.md).
