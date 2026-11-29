# Paragraph continuation

**COMPLETE AND VERIFIED for structured flow and linked continuations**, with the free-position limitation below.

`studio_flow.py` measures actual WeasyPrint lines using the export fonts/style/width. Oversized elements retain their complete canonical text, rich text, stable ID and field binding. Derived page ranges partition that text exactly once. Display/export slices preserve inline marks, lists, ordered-list starts and direction. Editing a continued view opens one full rich paragraph editor and repaginates after saving. No fixed-height text clipping is introduced.

The composer advances following blocks beyond the last continuation and reserves the heading plus the beginning of its first body block. Explicit breaks survive reflow. Linked blocks survive a switch to free mode and unrelated changes; linked geometry is controlled through typography, columns and margins. Arbitrary independent free-positioned blocks still require layout review; automatic reflow can change their positions. The PDF guard refuses overflowing output.

`tests.test_studio_closure` checks complete range partitioning, canonical preservation, ordered lists with inline marks, explicit breaks, free-mode retention and actual PDF extraction. `tests.verify_studio_closure_documents` covers English, Arabic/mixed text, six template/paper/type combinations, A4/Letter, single/two columns, 9–22 px fonts and line-height 1–3. Browser acceptance checks continuation DOM bounds, full-paragraph editing and canonical persistence. The canvas now uses the same embedded Arabic fallback stack as PDF. Mixed Arabic/English/emoji fragments are reconstructed exactly using codepoint-to-UTF-16 offset conversion; the Unicode text and bounds assertions both pass. Existing visual-editor acceptance checks measured live page transitions and cursor preservation.

The renderer checks actual page and allocated block bounds and Unicode token multiplicities. Missing/clipped text fails export. These assertions are separate from estimated short-block placement. Final PDF contact sheets were visually inspected for shaping, alignment and overflow; they are engineering inspection, not a claim that every possible user font/layout was reviewed.

Reproduce:

```sh
.runtime/resume-venv/bin/python -m unittest tests.test_studio_closure -q
.runtime/resume-venv/bin/python -m tests.verify_studio_closure_documents
node tests/browser_studio_closure.cjs
node tests/browser_visual_resume_studio.cjs
```

Artifacts: `closure-documents/report.json`, `pagination-contact-sheet.png`, bilingual individual PDFs, `closure-browser/report.json` and `closure-final-v2-browser_visual_resume_studio.cjs.log` under `.runtime/ai-resume-studio-verification/`.

Historical failure: the older visual-browser fixture assumed two short Arabic blocks must use two pages. Measured shaping fits them on one. The fixture now supplies enough real text to exercise a page transition; the page-count and cursor assertions remain. The first failed run remains `closure-final-browser_visual_resume_studio.cjs.log`.

A direct tool-launched final visual run wrote a passed assertion report but exited 143 during teardown. That result is not counted as a clean process exit; the separately captured subprocess-confirmed repeat is retained in acceptance-final-font-result.json.

Confirmed final visual subprocess result: **exit 0**, 85.478 seconds; `evidence/font-result.json` and `evidence/visual-browser-final.log`. This supersedes the direct tool-launch teardown result.
