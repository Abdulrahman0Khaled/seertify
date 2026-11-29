# Current closure evidence

Current status: **INCOMPLETE — EXACT REMAINING BLOCKERS**. The [A–J closure mapping](FINAL_ACCEPTANCE_CLOSURE/FULL_STACK_ACCEPTANCE.md) and [RESULTS.json](FINAL_ACCEPTANCE_CLOSURE/RESULTS.json) supersede historical “open” labels below for explicitly closed gaps. The original evidence table and its failures remain preserved.

Final broad Python: **1,157 run / 1,154 passed / 3 skipped**. Final document matrix: 12 cases. Actual Writer UNO editing: six cases. Guided/visual/library browser journeys passed. Extended Chromium checks and WebKit scope are recorded in the closure browser report. Live AI: two real HTTP 400 failures, no success claimed.

New reproducible commands:

```sh
.runtime/resume-venv/bin/python -m unittest tests.test_studio_closure -q
.runtime/resume-venv/bin/python -m tests.verify_studio_closure_documents
/usr/bin/python3 tests/verify_studio_word_uno.py
.runtime/resume-venv/bin/python -m tests.verify_studio_reliability
node tests/browser_studio_closure.cjs
```

Writer UNO requires the validation-only python3-uno OS package. Browser closure uses existing Playwright plus validation-only axe-core at /tmp/resume-closure-qa. App runtime dependencies are unchanged. All data is synthetic and authentication is supplied by the local fixture; only the separately authorized AI attempts exercised a real external provider.

The earlier page-count fixture failure and browser-wrap mismatch are preserved in closure-final-browser_visual_resume_studio.cjs.log and closure-final-v2-browser_studio_closure.cjs.log. The fixture was made genuinely multi-page under measured shaping; continuation allocation reserves measured lines for cross-renderer font variance. The final bounds assertion is retained.

# Test evidence

All new journeys use synthetic people, `.invalid`/`.test` addresses and isolated workspaces. Browser tests execute the real Flask application, SQLite stores, importers, template engine and document renderers. Authentication identity is supplied by the existing local fixture; this is not a new Keycloak production verification. No successful provider response is substituted into browser API calls.

## Reproducible commands

```sh
npm --prefix static/visual-studio run build
.runtime/resume-venv/bin/python -m unittest discover -s tests -t . -q
.runtime/resume-venv/bin/python -m unittest tests.test_studio_builder tests.test_studio_editor tests.test_studio_documents tests.test_studio_processing -q
node tests/browser_guided_resume_studio.cjs
node tests/browser_visual_resume_studio.cjs
node tests/browser_resume_studio.cjs
.runtime/resume-venv/bin/python -m tests.verify_studio_templates
```

Artifacts/logs: `.runtime/ai-resume-studio-verification/`; existing-editor import/source-selection evidence: `.runtime/visual-studio-verification/`; legacy library evidence: `.runtime/resume-verification/`. These contain synthetic data only. Reports are local generated evidence, not a claim of a deployed release.

## Required scenarios

| # | Scenario | Actual evidence / qualification |
|---|---|---|
| 1 | Guided creation from zero | Real browser: choice dialog, questions, review, finished document; no mandatory empty canvas. |
| 2 | Skip optional professional level | Real browser and backend: level remains optional/internal; explicit display is separately tested. |
| 3 | Conversational multi-field completion | Real browser local literal extraction and approval preserve manually entered name; provider records have unit contract tests. Successful live LLM completion remains unverified. |
| 4 | Import PDF/DOCX and rebuild in another template | Existing real browser file import/source selection and template conversion; original source hashes checked by document tests. |
| 5 | Five template families retain content | Real browser switches executive/technology/research/Arabic/portfolio with identical content and stable IDs. Backend validates all 20. |
| 6 | Hover without selection | Real browser asserts visible paragraph toolbar with an empty browser selection. |
| 7 | Independent design controls survive reload | Real browser font/color/margin/gap/Letter changes; backend style validation and atomic invalid-batch rollback. |
| 8 | Independent drawers, no full-page scroll | Real browser state persistence and bounded body scroll checks. |
| 9 | Persistent assistant with long resume | Real multi-page browser fixture; independently scrolled canvas and visible compose box. |
| 10 | Agent applies structured redesign | Real browser formal/compound color-spacing proposals, preview/reject/apply and undo. Live provider design planning is not newly certified. |
| 11 | Grounded paragraph rewrite / approval / revert | Existing conservative guard tests and new independent-operation conflict tests; browser verifies provider failure does not mutate content. Successful live rewrite remains pending. |
| 12 | Multiple job variants preserve master | Real browser two variants; backend optional literal-overlap ranking remaps field/evidence paths and retains all values. |
| 13 | PDF and editable DOCX export | Actual downloads and bilingual 20-template export matrix; text/multiplicity/bidi validation and PDF contact sheets. Word application visual review remains open. |
| 14 | Undo, redo, restore | Real browser exercises snapshots; new history UI can revert one accepted style operation while preserving unrelated later formatting. |
| 15 | Arabic RTL and mixed-language | Actual Arabic/mixed editor/import/export, Arabic PDF.js source selection, all-template bilingual matrix. RTL-reset defect found by visual inspection and corrected. |
| 16 | Cross-user isolation | Real SQLite and Flask API tests cover drafts, documents, previews, versions, templates, variants and reverts. This does not replace production identity-provider verification. |
| 17 | Realistic multi-page CV / overflow | Ten-entry browser fixture, semantic column change and actual PDF/DOCX downloads; document overflow guards. Oversized individual paragraphs remain a documented limit. |
| 18 | AI failure, reload, interrupted autosave | Real browser offline network interruption followed by approved recovery on reload; actual unavailable provider preserves state; backend stale-write rejection. |
| 19 | Existing library, career and job integration | Full Python suite plus real legacy-editor journey exercises saved CV management, archive targeting and career context. New guided browser also queries the real career engine. External portal outages/live hiring coverage are outside this local run. |

## Results ledger

- Initial focused baseline: **36 tests passed**.
- First broad run after the redesign: **1145 tests run: 1142 passed, 3 skipped** (105.762 s), `python-regression.log`.
- Expanded focused run: **51 tests passed** (17.658 s), `python-focused.log`.
- Guided browser final isolated run: **16 checks passed**, including the real career engine and individual reversion through the history UI.
- Existing visual editor browser: passed inline edits, geometry, history, all five downloads, PDF/DOCX/image import, Arabic selection and live pagination.
- Final bilingual matrix: **40 PDF + 40 DOCX exports passed after the RTL fix**. Both exported contact sheets were visually inspected; Arabic alignment/column mirroring now render correctly.

- Final isolated full suite: **1147 tests run: 1144 passed, 3 skipped** (162.685 s), `python-regression-sequential.log`.
- Final focused suite: **52 tests passed**, `python-focused-final.log`; the final builder-only run also includes the empty-repeatable-entry guard.
- Opt-in live AI UI attempt: **failed**, no successful provider output asserted. The first task-registration defect was fixed; the subsequent pipeline failure remains documented. The test capped calls at two and budget at $0.02. Usage cost is unknown; the service reservation flag is not treated as a known charge.

Final-run outcomes and any failures are recorded in FINAL_IMPLEMENTATION_REPORT.md. Early concurrent export load caused a processing timeout; it was not treated as passing evidence. Browser automation initially exposed a real handle placement/interaction defect; it was fixed with explicit pointer handling and rerun.
