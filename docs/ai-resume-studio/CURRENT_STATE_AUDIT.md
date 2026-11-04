# Current-state audit

Baseline: dirty workspace with substantial existing visual-studio implementation, alongside Orbit, Horizon, AI extraction and monitoring work. Those changes were not reset or committed together. Before editing, created recovery ref `refs/checkpoints/ai-resume-studio-before-20261020` at `9bb32d2a4577b4c17d19b9678355c6decefa3f40` using an alternate Git index. It includes relevant previously untracked studio source without moving HEAD or modifying the user's index. It excludes live databases, credentials and runtime files. Other pre-existing changes remain in place.

| Area | Existing source / behavior | Treatment |
|---|---|---|
| App and identity | `web_app.py`, Flask, Keycloak login wrappers, per-user workspace | Retain; add profile callback only to studio route registration. Do not restart or deploy live service. |
| CV library / drafts | `resume_routes.py`, `resume_store.py`, `cv_drafts.py`; private SQLite canonical resumes, snapshots, original files | Retain; new guided drafts use the same user-scoped SQLite database in a separate table. |
| Canonical content | `resume_model.py` strict Pydantic model, evidence, custom sections, optional career level | Reuse; add optional work location/credential kind with backward-compatible empty defaults. Level is internal unless the user chooses to display it in a custom section. |
| Structured editor | `templates/resume_studio.html`, `static/ui/resume-studio.js` | Preserve editing/library/import/review/tailoring. New/profile creation now opens guided visual creation. |
| Visual editor | `static/visual-studio/src/studio.js`, Tiptap 3, interact.js, esbuild; positioned text with semantic field paths | Extend with guided onboarding, hover actions, token controls and adaptive workspace. |
| Templates | Three near-basic presets plus private saved geometry | Replace built-in registry with 20 original geometry/typography presets; retain private templates. |
| Import | `resume_ingestion.py`, `studio_documents.py`, `studio_processing.py`: PDF/DOCX/TXT/JSON/images, local OCR and optional external processing | Retain provenance, original bytes, confidence/review warnings and bounded workers. |
| Export | PDF via WeasyPrint, DOCX via python-docx, HTML/JSON/PNG; overflow/text checks | Extend decorations and explicit hidden sections, retain validation and download ownership. |
| AI | `studio_agent.py`, `ai_service.py`, bounded structured plans, evidence guard, preview/accept/reject | Extend theme/layout tools and add literal grounded wizard extraction through the same budget service. |
| History / undo | `studio_store.py` transactions, optimistic versions, restore-as-new-version, proposals | Retain. Add browser-tab recovery scoped to authenticated user and resume. |
| Career Intelligence | Existing career-context/analyze/tailor endpoints | Surface context in studio and independent variants; recommendations never become facts. |
| Access | Ownership checked through canonical ResumeStore; same-origin mutation guard, CSP, safe model/URLs, quotas | Apply the same boundaries to drafts, previews, variants and extraction. |

Initial focused baseline suite: 36 editor/document/processing tests passed. Previous documents under `docs/resume-studio/` describe earlier work and earlier live probes; those results are not new verification of this redesign.
