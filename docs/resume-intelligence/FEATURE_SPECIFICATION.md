# Feature specification

Status labels: **Implemented** means inspected in current code; **Partial** means a limited path exists; **Planned** means not verified in code. This is not a release claim.

| Capability | Scope / acceptance | Initial status |
|---|---|---|
| Create and edit | Create a blank or profile-seeded canonical resume; field edits validate with optimistic revisions. | Implemented in Flask API and bilingual editor; final browser E2E includes create/edit/revision paths. |
| Import | PDF, DOCX, TXT, canonical JSON; keep immutable source and mark extracted claims unconfirmed. | Implemented in isolated parser worker; HTML/Markdown import is not supported. JSON cannot self-assert verified provenance. |
| PDF/OCR | Local text extraction with optional external OCR for sparse/scanned pages; retain original and mark extracted facts unconfirmed. | Implemented: automatic mode selects pages with fewer than 25 non-whitespace text characters; explicit external mode selects all pages. A sanitized subset (5 MiB source limit, 15 PDF pages, 5 OCR pages by default) is sent to the configured Gemini or native `google/gemini`-through-OpenRouter provider. The reply must contain nonempty text for exactly the requested pages or import fails. No local OCR model is required. |
| Suggestions | Deterministic prompts, job analysis, and optional selected-fragment proposal; no automatic application. | Implemented; optional AI rewrite is explicit and uses existing AIService controls. |
| Tailoring | Use the existing job archive or a bounded pasted description; create a separate resume and snapshot. | Implemented; ordering changes are deterministic and do not add missing qualifications. |
| Review and versions | Confirm evidence, inspect sources, undo/redo edits, restore snapshots, detect stale writes. | Implemented in store/API/UI; e2e assertions cover key flows. |
| Export | DOCX/JSON/TXT/HTML/Markdown plus text read-back checks. | Implemented; PDF requires configured private Gotenberg or LibreOffice. Artifact warnings remain visible. |
| Arabic and English | Bilingual editor and right-to-left DOCX, with mixed-direction text preserved. | Implemented in code/tests; visual review across office applications and fonts remains open. |
| Templates | Six single-column, editable style variants. | Implemented; they are not certified to pass every ATS. |
| Preserve layout | Modify arbitrary source DOCX while preserving its layout. | Not implemented; imports rebuild from extracted text and disclose this. |
| Career context | Send only confirmed resume facts to the existing career engine. | Implemented; learning recommendations remain separate from candidate facts. |
| Application link | Record selected export against a tracker draft. | Implemented; records `drafted` with a resume/revision reference and does not submit an application. |

Non-goals for this increment: job-search changes, a second job database, automatic claims from learning recommendations, public resume links, and production deployment. AI provider use is optional and gated; no paid call was made during implementation verification. OCR accuracy, real provider billing behavior and deployment remain unverified.
