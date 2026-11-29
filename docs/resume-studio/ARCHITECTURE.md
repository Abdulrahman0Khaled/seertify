# Visual resume studio architecture

The studio stores a validated resume document alongside the existing canonical resume JSON and source evidence. The editor may change visual layout and wording, but imported facts remain traceable to source material and AI suggestions remain proposals until accepted. This is an implementation overview and a test-status snapshot, not a claim of production readiness.

## Data and request flow

```mermaid
flowchart LR
  U[Authenticated user] --> UI[Visual editor]
  UI --> API[Flask studio routes]
  API --> MODEL[StudioDocument validation]
  MODEL --> STORE[Per-user SQLite revisions]
  API --> IMPORT[Bounded local import worker]
  IMPORT --> CANON[Resume ingestion and evidence]
  API --> RENDER[Bounded render worker]
  RENDER --> PDF[WeasyPrint PDF / pypdfium2 preview]
  RENDER --> WORD[python-docx]
  API --> AI[Existing AI service, explicit proposal flow]
  AI --> REVIEW[Preview, accept or reject]
  REVIEW --> STORE
```

`StudioDocument` in [studio_model.py](../../studio_model.py) validates pages, sections, elements, styles, links, rich text, content and source references. The editor representation is a presentation of canonical resume content, not an independent source of candidate facts. Imported source bytes and extraction metadata are retained through the resume store. Changes use stable element IDs, bounded operations and optimistic `version_id` checks; `StudioStore` records per-user revisions and proposal decisions in the existing SQLite store ([studio_store.py](../../studio_store.py)).

The browser is implemented in `static/visual-studio/` and served by `templates/visual_resume_studio.html`. It uses Tiptap for text editing, Interact.js for pointer movement/resize, and PDF.js for displaying source PDFs. The Python server validates all document state; browser state is not authoritative. The host login decorator protects both the editor and JSON endpoints. Mutations also reject cross-site requests and responses are private/no-store.

## Main modules and APIs

- `studio_model.py`: schema, URL/rich-text validation, element limits and canonical resume validation.
- `studio_store.py`: per-user document lookup, revisioned save, restore, proposal preview/decision and templates.
- `studio_routes.py`: editor page, capabilities, document read/write, operation preview, title, proposal accept/reject, version history/restore/undo, sync, templates, inspect and AI proposal endpoints.
- `studio_documents.py`: import/reconstruction, bounded worker launcher, PDF/DOCX/HTML/JSON/PNG output and artifact token checks.
- `studio_processing.py`: isolated PDF text geometry and local Tesseract OCR for images and scanned PDFs.
- `studio_io_routes.py`: authenticated import, capability discovery and version-checked export downloads.
- `static/visual-studio/src/studio.js`: editor/API client. Vendor bundles are built from `static/visual-studio/package.json` with esbuild.

The main endpoints are `GET /resume-studio/visual`, `GET /api/studio/capabilities`, `GET|PATCH /api/studio/resumes/<id>`, `POST /api/studio/resumes/<id>/preview`, `/agent`, `/inspect`, `/restore`, `/undo`, `/sync`, `/verify`, `/export`, `GET /api/studio/resumes/<id>/versions`, proposal `/apply` and `/reject`, template `GET|POST /api/studio/templates`, `GET /api/studio/io-capabilities`, and `POST /api/studio/import`. Every endpoint is registered behind the application's user login and uses the per-user workspace.

## Document processing and limits

Supported imports are PDF, DOCX, PNG, JPG/JPEG, WebP, text and JSON. PDF text positions use pdfplumber word geometry; image OCR uses local Tesseract when installed. OCR supports whichever of `eng` and `ara` language data are present. OCR output and imported facts are unconfirmed and should be reviewed. External OCR is a separate explicit mode routed through the existing OCR service; do not treat it as part of local processing.

Exports are PDF and PNG through WeasyPrint 70 and pypdfium2, DOCX through python-docx, plus HTML and JSON. The PDF renderer allows embedded `data:` resources only. Import/render run in subprocesses with CPU/address-space bounds and a parent timeout. The render worker rejects actual clipped/overflowing text instead of relying on extractable text alone. Current caps include 5 MiB source uploads, 15 PDF pages, 1000 extracted layout lines, 100,000 PDF characters per page, 20 million image pixels, 15 exported pages, 20 million aggregate page pixels and 10 MiB output. Model validation also limits document elements, sections, rich-text complexity and field lengths; see the model fields and worker constants for exact enforcement.

## Setup and local verification

Install Python dependencies from the repository root in the application environment:

```sh
python -m pip install -r requirements-studio.txt
npm --prefix static/visual-studio ci
npm --prefix static/visual-studio run build
```

For image and scanned-PDF OCR, install the Tesseract executable and English/Arabic language packs for the host OS. OCR remains unavailable when the executable or requested language data is missing. These dependencies are optional for text PDFs and export. Do not place API keys in the document worker; only the existing authenticated AI service handles explicit remote proposals.

The synthetic import/export probe can be run with `.runtime/resume-venv/bin/python tests/verify_visual_documents.py`; results are in [EXPORT_PROBE.json](EXPORT_PROBE.json). Targeted real-PDF RTL and line-cap checks are in `tests/test_studio_processing.py`. The independent user-flow matrix is [INDEPENDENT_TEST_PLAN.md](INDEPENDENT_TEST_PLAN.md). Engine alternatives, primary-project links and license notes are in [ENGINE_STUDY.md](ENGINE_STUDY.md).

## Observed results and remaining work

The synthetic backend probe imports a generated English PDF, a bilingual DOCX, a generated PNG CV and a scanned PDF; it reconstructs each and exercises all five export formats. The synthetic source hashes are retained, local OCR recognized the test name in both image cases, and artifact validation checked content tokens. Fixtures are small and synthetic. The RTL geometry test verifies preserved Arabic word codepoints, intact Latin phrases and clearly aligned source-line mapping in actual WeasyPrint PDFs; mixed sentence order can differ. This does not establish browser-level accessibility, multi-page visual quality, office rendering equivalence, or user acceptance.

WeasyPrint visually shaped Arabic in the inspected one-page sample, while PDF extraction reordered some mixed Arabic/Latin text. Therefore validation compares Unicode tokens instead of assuming extracted line order, and Arabic exports carry a review warning. Check visual and text-layer output in target PDF readers before relying on it for submission. The DOCX exporter keeps editable reading-order paragraphs; free positioning, columns and exact visual fidelity are not preserved. PNG is only a raster preview. Local OCR may misread names, dates and RTL/LTR runs. Native Gemini OCR and DeepSeek structured rewriting also passed separate synthetic live requests; model IDs, usage and recorded costs are in LIVE_PROVIDER_PROBE.json and MODEL_CATALOG_CHECK.json. Browser journeys passed selected edits, source selection, proposals, templates, exports and responsive checks. API tests cover cross-user access and stale versions. Broader complex-document, multi-reader office rendering, screen-reader and load coverage remain pending; see the acceptance matrix.

The running-platform acceptance result is recorded in LIVE_PLATFORM_CHECK.json and the final report. Wider production rollout still needs the complex-document, office-reader, accessibility and load checks listed in the independent handoff; the verified release does not promise arbitrary PDF fidelity.
