# API contracts

Routes are authenticated and derive the workspace owner from the trusted server session. Client-supplied owner ids are ignored. Resume IDs are opaque. Every read, update, version restore and export checks ownership.

Implemented authenticated routes (all are scoped to the server-authenticated user):

| Method | Route | Contract |
|---|---|---|
| GET/POST | `/api/resumes` | List or create a validated resume. |
| GET/PATCH/DELETE | `/api/resumes/<id>` | Read, optimistic update, or delete owned item. |
| POST | `/api/resumes/import` | Import PDF, DOCX, TXT, or canonical JSON; retain source and keep imported evidence unconfirmed. |
| POST | `/api/resumes/<id>/analyze` | Deterministic findings, no mutation. |
| POST | `/api/resumes/<id>/suggest` | Return isolated proposal; no auto-apply. |
| POST | `/api/resumes/<id>/tailor` | Create a distinct job-targeted snapshot/version. |
| GET | `/api/resumes/<id>/career-context` | Analyze only confirmed resume facts through the existing career engine. |
| POST | `/api/resumes/<id>/link-application` | Record an owned export/revision in the existing tracker as `drafted`; does not submit an application. |
| GET | `/api/resumes/<id>/versions` | List saved revisions. |
| POST | `/api/resumes/<id>/restore` | Restore a prior revision using the current revision for optimistic concurrency. |
| POST | `/api/resumes/<id>/render` | Render only supported configured formats. |
| GET | `/api/resumes/<id>/download` | Private, ownership-checked export. |

Additional endpoints are `GET /api/resumes/capabilities`, `GET /api/resumes/jobs`, `GET /api/resumes/<id>/sources/<source_id>`, `POST /api/resumes/<id>/verify`, `POST /api/resumes/<id>/suggestions/<suggestion_id>`, and `POST /api/resumes/<id>/validate`. The import worker accepts a maximum 5 MiB source, supports rebuild mode only, and uses bounded isolated processing. Host Flask request bodies are limited to roughly 5 MiB; persisted canonical resume JSON is capped at 2 MB. Optional AI rewrite is explicit opt-in, requires evidence matching the selected current text and uses the existing provider/budget controls. API details are implemented in [resume_routes.py](../../resume_routes.py); end-to-end tests and limitations are recorded in [TEST_PLAN.md](TEST_PLAN.md).

External PDF import uses the same multipart endpoint with `file`, `mode=rebuild`,
`run_ocr=true`, `processing_mode=auto|external` and optional
`language_hint=auto|ar|en|mixed`. Without an external choice, processing defaults
to `local`; explicitly requesting `auto`/`external` without `run_ocr=true` returns
`OCR_CHOICE_REQUIRED`. `auto` processes pages failing local readability checks after a local layout fallback; `external` processes
all pages. OCR currently accepts PDF only. Original source and resume are saved
only after all requested pages validate. The 201 response adds `processing_mode`,
`usage` and extraction metadata (`ocr_used`, `ocr_pages`, `ocr_provider`,
`ocr_model`). A provider/mapping failure preserves safe usage information when
available and saves no resume. Budget rejection maps to HTTP 429. Discovery
adds `capabilities.ingest.external_ocr` configuration/limits without a provider
request. See [external processing](EXTERNAL_PROCESSING.md) for cost and privacy.

Import responses and saved source metadata include `quality_assessment`,
full `text`, `text_sha256` and initial `fact_review`. Resume reads expose an
updated top-level `fact_review`, and `/analyze` returns that report alongside
content/job checks. This report distinguishes source alignment, user
confirmation and unknown real-world truth; it never certifies credentials.
`/verify` rejects malformed/reversed dates or conflicting evidence with HTTP
422 `FACT_REVIEW_REQUIRED`, a bounded `blockers` list and `blocker_count`,
before mutation. Rewrites expose `validation.fact_comparison` and are checked
again during acceptance, including edited text. A nonempty but corrupt OCR
response returns `OCR_LOW_QUALITY` with usage preserved and saves no resume.
