# Feature specification

Status labels: **Implemented** means inspected in current code; **Partial** means a limited path exists; **Planned** means not verified in code. This is not a release claim.

| Capability | Scope / acceptance | Initial status |
|---|---|---|
| Create and edit | Create a blank or profile-seeded canonical resume; field edits validate with optimistic revisions. | Implemented in Flask API and bilingual editor; final browser E2E includes create/edit/revision paths. |
| Import | PDF, DOCX, TXT, canonical JSON; keep immutable source and transcript, mark extracted claims unconfirmed. | Implemented in isolated parser worker; the complete transcript and SHA-256 are retained in source extraction metadata separately from editable fields. HTML/Markdown import is not supported. JSON cannot self-assert verified provenance. |
| PDF/OCR | Local text extraction, per-page quality review, and optional external OCR for pages still judged unreadable; retain original and mark extracted facts unconfirmed. | Implemented (scoped): local `pdfplumber` layout fallback runs for suspect pages. Automatic external mode selects only pages still failing quality checks and makes no AI request when all pages are readable. Explicit full external mode remains user-selectable. Checks include sparse text, replacement/CID/control/private glyphs, low letter density, fragmented tokens, repeated glyphs, and image pages with sparse text. OCR text that fails readability checks is rejected; poor local text is replaced, not merged. Source limit is 5 MiB, PDF limit 15 pages, and default external limit 5 pages. No local OCR model is required. |
| Suggestions | Deterministic prompts, job analysis, and optional selected-fragment proposal; no automatic application. | Implemented (scoped); conservative fact checks run when a proposal is created and again before accepting the original or edited proposal. The checks are not semantic proof. |
| Tailoring | Use the existing job archive or a bounded pasted description; create a separate resume and snapshot. | Implemented; ordering changes are deterministic and do not add missing qualifications. |
| Review and versions | Confirm evidence, inspect sources, undo/redo edits, restore snapshots, detect stale writes. | Implemented (scoped); source alignment is distinct from factual truth. Malformed or reversed professional dates and conflicting evidence block explicit verification. User confirmation records review, not external fact-checking. |
| Export | DOCX/JSON/TXT/HTML/Markdown plus text read-back checks. | Implemented; PDF requires configured private Gotenberg or LibreOffice. Artifact warnings remain visible. |
| Arabic and English | Bilingual editor and right-to-left DOCX, with mixed-direction text preserved. | Implemented in code/tests; visual review across office applications and fonts remains open. |
| Templates | Six single-column, editable style variants. | Implemented; they are not certified to pass every ATS. |
| Preserve layout | Modify arbitrary source DOCX while preserving its layout. | Not implemented; imports rebuild from extracted text and disclose this. |
| Career context | Send only confirmed resume facts to the existing career engine. | Implemented; learning recommendations remain separate from candidate facts. |
| Application link | Record selected export against a tracker draft. | Implemented; records `drafted` with a resume/revision reference and does not submit an application. |

Non-goals for this increment: job-search changes, a second job database, automatic claims from learning recommendations, public resume links, and production deployment. AI provider use is optional and gated; no paid call was made during implementation verification. Quality heuristics do not prove extraction completeness, and rewrite checks do not prove semantic truth. OCR accuracy, real provider billing behavior, live production accuracy and deployment remain unverified.
