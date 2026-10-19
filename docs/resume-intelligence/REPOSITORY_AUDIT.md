# Repository audit and implementation plan

Audit date: 2026-10-19. Starting commit: `1f2c4f9`. Starting branch: `master`;
working tree clean. Work branch: `feature/resume-intelligence-studio`.

## Observed architecture

The application is an existing Flask service (`web_app.py`), with an inline
Arabic/English interface and static UI modules. Keycloak verifies identities;
`login_required` supplies the trusted user. Private state belongs under
`user_spaces/<authenticated-id>`. The candidate instructions in `CLAUDE.md` and
`.claude/skills/job-application-assistant/` remain the canonical workflow;
their current candidate data are placeholders, not a real candidate profile.

`job_archive.sqlite3` contains shared `jobs` and `job_requirements`, not user
records. Reuse that archive for job selection and snapshot descriptions in a
private resume target. The market corpus is an existing separate analytics
database. No additional jobs database will be created.

Reusable components: `cv_parser` (section and career extraction, bilingual skill
taxonomy), `cv_library` (immutable originals, ZIP inspection, private files),
`cv_extraction_guard` (bounded subprocess extraction), `career_engine` (evidence
and readiness), `AIService` (approved provider configuration, per-user budgets,
cache and redaction), and the existing authenticated workspace factory.

Existing CV-library originals and generated legacy drafts have distinct roles.
They remain accessible. The new structured resume aggregate does not silently
migrate, activate, or overwrite them or the user's profile. Explicit profile
import copies facts into a reviewable resume. Career learning recommendations
must never become candidate facts.

## Gaps and conflicts

There is no canonical Pydantic resume model, field-level provenance, aggregate
optimistic concurrency, or complete round-trip export validation. Existing
parsers do not support scanned PDF OCR; DOCX extraction flattens XML and lacks
reliable table structure. Existing draft export builds OOXML manually and does
not provide validated PDF output. There is no full Studio editor or template
registry. Legacy flexible profile/draft shapes require explicit adapters.

Historical career audit reports disagree with later closure reports. They are
evidence to recheck, not proof of current readiness. Baseline is being measured
using isolated unittest discovery; pytest is absent. Results are recorded in
`QUALITY_BENCHMARKS.md` when the run finishes.

## Implementation assignments and order

1. Economical data agent: typed model, explicit provenance, private SQLite
   migrations, immutable revisions, concurrency and fact-preserving proposals.
2. Economical document agent: bounded local ingestion, conditional capability
   checks, DOCX templates with real OOXML RTL, independent round-trip checks,
   PDF conversion only through an explicitly configured converter.
3. Lead agent: authenticated Flask integration, existing archive lookup,
   responsive field editor, review/version/suggestion/export interactions.
4. Economical QA agent: baseline, dependency/decision documentation, independent
   adversarial review and regression checks. Lead reviews all integrated work.

Model and document contracts are fixed before parallel edits. Ownership is
split by files to avoid collisions. No paid provider calls, production deploy,
external messages, heavy model downloads, or live-user fixtures are needed.

## Proposed files and dependencies

New modules: `resume_model.py`, `resume_store.py`, `resume_intelligence.py`,
`resume_documents.py`, `resume_routes.py`; new Studio template/static assets;
new isolated tests and this documentation directory. Minimal changes to
`web_app.py`, `requirements-web.txt`, `.env.example` for integration.

Pydantic v2 is available in the environment and will be declared. Evaluate and
install only python-docx and pdfplumber for document handling. Docling,
MarkItDown, OCR binaries/models and PDF services are optional deployment
capabilities, not unconditional request dependencies. Missing capabilities
must return clear errors instead of producing fake successful documents.

Acceptance: preserve existing data/functions; reject cross-user access and
stale writes; retain original sources; never auto-apply generated changes;
verify DOCX content and RTL; validate PDF when converter is available; report
all remaining deployment, OCR, layout, benchmark and legal-review limitations.
