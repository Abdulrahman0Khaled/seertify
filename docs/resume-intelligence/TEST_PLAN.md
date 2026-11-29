# Test plan

External OCR increment: run `tests.test_resume_ingestion`,
`tests.test_resume_ocr_transport`, `tests.test_resume_ocr_service` and
`tests.test_resume_external_routes` in the app environment. These use bounded
synthetic PDFs and mock provider transport, including the installed Gemini SDK
over mocked HTTP. They cover sparse-page routing, complete page coverage,
unknown/reconciled usage, cache isolation/purge, safe telemetry and transactional
import failure. `node tests/browser_resume_ocr.cjs` runs the real local UI/API/
SQLite journey with an explicitly offline provider fixture; the existing
`node tests/browser_resume_studio.cjs` verifies the ordinary local workflow.
No live provider OCR accuracy or billing result is inferred from these tests.

Quality/fact-gate follow-up: `tests.test_resume_quality_pipeline` verifies
readable/mixed/corrupt page routing, local extraction recovery before OCR,
corrupt OCR rejection, transcript persistence through edits/reopening, checksum
failure before fact review, confirmation blocking/repair, metric-context swaps
and edited-proposal rejection. `tests.test_resume_fact_guard` exercises source
boundaries, current evidence, truncation-independent blockers, credentials,
dates, negation and seniority/proficiency changes in English/Arabic. Browser
journeys additionally verify restored source text and visible quality/fact
review. These synthetic checks do not establish real-world factual truth or
OCR/semantic precision and recall.

Baseline before feature edits: `python3 -m unittest discover tests` — 972 run, 3 skipped, 0 failures/errors, 52.947s. `pytest` could not run (`No module named pytest`). That baseline did not include browser/live/ops/production checks. Feature browser checks were later run against a local isolated synthetic fixture. Tests must use synthetic fixtures and temporary workspaces/databases.

Environment: Python 3.12 in `.runtime/resume-venv`, created with `python3 -m venv --system-site-packages .runtime/resume-venv`; pinned feature dependencies are in `requirements-web.txt`. No credentials are needed for tests. Focused commands:

```sh
.runtime/resume-venv/bin/python -m unittest tests.test_resume_model_store tests.test_resume_intelligence tests.test_resume_documents tests.test_resume_security
.runtime/resume-venv/bin/python -m unittest tests.test_resume_career tests.test_resume_routes
node tests/browser_resume_studio.cjs
```

Install web dependencies into the venv with
`.runtime/resume-venv/bin/python -m pip install -r requirements-web.txt`.
The browser test accepts `RESUME_PLAYWRIGHT_MODULE` (path to an installed
Playwright module), `PLAYWRIGHT_CHROMIUM_EXECUTABLE` (browser executable),
`RESUME_BROWSER_PYTHON` and `RESUME_BROWSER_PORT`. This environment used
`/tmp/ai-job-ui-browser/node_modules/playwright` and Chromium 1243 for ARM64.
For another environment, install Playwright separately and set those variables;
the test's default paths are environment-specific. It binds only loopback and
never starts the production application or submits applications.

Focused results: all 65 unique new feature tests passed (subgroup runs overlap and should not be summed). The route suite passed 14, career suite 3, document suite 10, and the independent security suite 14. Final browser E2E log `.runtime/resume-verification/browser-final.log` reports PASS with 34 assertions and exit 0, including career and tracker flows. It uses a local synthetic identity, temporary workspace, disabled AI and cleanup on exit. No provider call was made. The browser fixture imports the telemetry guard before `web_app` to avoid shared notification, AI credential or telemetry state.

The pre-change baseline was 972 run, 969 passed, 3 skipped, 0 failures (52.947s). After the monitoring catalog/generator fix and focused monitoring pass, final coverage was rerun in two independent commands, both with normal exit status: `.runtime/resume-verification/regression-part-1.log` — 488 run, 486 passed, 2 skipped, `OK` (43.168s); `.runtime/resume-verification/regression-part-2.log` — 549 run, 548 passed, 1 skipped, `OK` (83.958s). Together: 1037 run, 1034 passed, 3 skipped, 0 failed. An earlier combined wrapper returned 143 during shutdown; the two complete clean-exit runs cover the same test set. No cause is inferred for that earlier wrapper status.

| Area | Required checks |
|---|---|
| Model/store | Validation bounds, unknown keys, evidence links, migration repeatability, snapshots, stale revision conflict, rollback, per-user isolation, deletion/restore. |
| Imports | DOCX paragraphs/tables, canonical JSON, TXT and text-PDF; source unchanged; uncertain facts unconfirmed; malformed, encrypted, oversized and mismatched uploads fail safely. HTML/MD are export-only. |
| Intelligence | Deterministic baseline; job tailoring creates separate target; adversarial unsupported numbers, dates, names and credentials never become facts; no paid provider calls. |
| Exports | DOCX opens and round-trips; compare all required fields and order; Arabic RTL plus mixed Latin/numeric tokens; capability failure is visible. PDF tests only when isolated configured converter exists. |
| API/UI | Authentication, owner checks on every route, stale writes, DOM-visible state, accept/reject/restore, target snapshot, download privacy, Arabic/English and mobile layouts. |
| Security | IDOR, traversal, symlink/path abuse, ZIP/XML bombs, XSS, prompt injection, SSRF/egress controls, logging, limits, cache isolation and temporary cleanup. |
| Regression | Final split-run coverage above passed. Re-run `.runtime/resume-venv/bin/python -m unittest discover tests` after any later code change. Final browser run passed; repeat after any UI changes. |

Acceptance values for import accuracy and performance must be set from an adjudicated synthetic benchmark. Do not report 99%/100% accuracy or zero fabricated facts before that evaluation exists.
