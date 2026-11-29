# Independent acceptance and remaining checks

All fixtures use fictional people and `.invalid` / `.test` contact details. Source files and professional data from real accounts were not used. Local tests never call a paid provider. The separate live-provider probe used synthetic text/PDF only.

| Scenario | Executed evidence | Current result |
|---|---|---|
| Native PDF, bilingual DOCX, image PNG, scanned PDF import | `tests/verify_visual_documents.py`, `EXPORT_PROBE.json` | Passed all four sources and all five export formats; original byte hashes retained. |
| Arabic/mixed-script PDF extraction | `tests/test_studio_processing.py`, native Arabic PDF.js browser journey | Logical Arabic word codepoints and Latin phrases retained when native text maps clearly; uncertain geometry is explicitly approximate. Mixed sentence extraction order can still differ. |
| Selected paragraph/range only | `tests/test_studio_editor.py`, browser selection after emoji and repeated words | Passed; stable element IDs and codepoint ranges isolate the edit. |
| Direct text, bold/font/size, autosave, drag/resize, columns, separator, page movement | `tests/browser_visual_resume_studio.cjs` | Passed in Chromium against the real Flask implementation. |
| Preview, reject, accept, undo/redo, restore, history | Backend/API tests and browser journey | Passed; rejection leaves original document/version intact. |
| Fact review and conservative AI rewriting | `/verify` backend/browser tests, invention rejection tests | Passed; explicit checkbox required, layout preserved, unsupported facts rejected. This does not certify truth outside the source. |
| Templates from blank page, private save/reuse, generated layout proposals | Backend/API and browser tests | Passed; resume text is not copied from another person's template. Reviewed generated templates are validated data. |
| Canonical/visual consistency and stale writes | Atomic rollback, canonical sync and 409 tests | Passed; external structured edits require explicit synchronization. |
| Cross-user isolation | Backend two-user API tests; `tools/verify_visual_live.py` | Automated API tests pass; live production result is recorded separately in `LIVE_PLATFORM_CHECK.json`. |
| PDF, DOCX, HTML, JSON, PNG | Real artifact tests, four-source probe, browser downloads | Passed on the tested fixtures. PDF/PNG check actual used text boxes; overflow is blocked. Text verification includes repeated-token counts. |
| Real model catalogs | `MODEL_CATALOG_CHECK.json` | Configured DeepSeek/Gemini IDs available; OpenRouter advertises tools/structured outputs. |
| Real provider requests | `LIVE_PROVIDER_PROBE.json` | Native Gemini PDF OCR and DeepSeek structured selected rewrite passed. The nullable schema incompatibility found by the first live request was fixed and retested. |
| Mobile/tablet | Browser captures at 390 and 900 px | No horizontal page overflow. Desktop, PDF selection, image OCR overlay and mobile screenshots are in `.runtime/visual-studio-verification/`. |
| Application regressions | `.runtime/visual-studio-verification/python-regression-final.log` | Final full-suite result is summarized in `IMPLEMENTATION_REPORT.md`. |

## Independent handoff

A reviewer who did not implement the editor should repeat the following with a clean database and a separate browser profile:

1. Import a two-column Arabic PDF, rotated scan, low-resolution photograph, mixed-size multi-page PDF, and a Word file with headers/tables. Compare visible paragraphs with the immutable original. Treat unsupported layout/font details as reconstruction limits, not exact restoration.
2. Review and correct OCR names/dates before confirming facts. Select a repeated phrase after an emoji in both PDF.js and editable text; request rewriting, reject it, regenerate, then accept a valid change. Confirm adjacent fields remain byte-for-byte unchanged.
3. Open the same resume in two tabs; save and approve a proposal from stale versions. Confirm conflicts do not overwrite either person's latest work. Make a separate structured edit, then explicitly synchronize and restore an earlier visual version.
4. Create a private template with headings, columns, image, separator and custom positions. Apply it to another synthetic resume and verify its identity/facts survive. Request an impossible one-page fit; confirm readable fonts, preserved experiences and the inability warning.
5. Export every format. Inspect Arabic/mixed text visually in at least two PDF readers and Microsoft Word/LibreOffice; independently extract names, dates, metrics and skill occurrences. Check that clipped text is blocked and PNG is described as raster output.
6. With two ordinary accounts, attempt source/history/template/proposal/export access across users and cross-origin mutations. Delete a resume and verify its original source, private visual versions and proposals are gone.
7. Repeat keyboard-only and screen-reader journeys, browser accessibility audit, touch drag/resize, long-document performance and simultaneous-worker load tests. These broader checks remain pending; one Chromium journey is not an accessibility/performance certification.

Live check (local services only; creates and cleans up two unique normal accounts): `python3 tools/verify_visual_live.py --run --base-url http://127.0.0.1:5000`. It requires explicit identity administration configuration, keeps credentials in memory and never invokes AI. The default invocation refuses mutations.
