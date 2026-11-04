# Acceptance gaps before changes — 2026-10-21

Reviewed the prior report, limitations, tracker, architecture, product specification, implementation plan, tool contracts, import/export strategy, current dirty tree, source and saved browser/export artifacts. Original attached product request remains the baseline. Earlier evidence is preserved under historical/ and existing evidence/.

| Requirement | Starting status | Exact gap / acceptance evidence required |
|---|---|---|
| Live AI | BLOCKED | Previous extraction failed after reservation; no retained provider detail or ledger. Verify SDK wire schema offline, preserve sanitized errors, then extraction/population and paragraph rewrite/approval/reversion with renewed bounded authorization. |
| Long paragraphs | NOT IMPLEMENTED | One element taller than a page only warns. Add derived continuation layout without fragmenting canonical facts; verify rich text, bilingual/columns/paper sizes and actual PDF boxes/text. |
| Comparison | PARTIAL | Proposal diff and full restore exist; arbitrary saved versions, master/variants, unsaved comparison and safe selective restoration missing. |
| Visibility | PARTIAL | Section only. Persist independent field/entry/image visibility without deleting canonical data or template reset. |
| Advanced controls | PARTIAL | Audit existing functional controls, add missing heading/padding/divider/column controls and invalid-layout feedback. |
| Localization | PARTIAL | Content supports both languages; most UI strings Arabic. Provide Arabic and English chrome across dynamic workflows. |
| Word | COMPLETE BUT NOT VERIFIED | DOCX structure/export tested; LibreOffice available for representative rendering/edit-save validation. Actual Microsoft Word unavailable. |
| Accessibility/device | PARTIAL | Prior Chromium responsive and keyboard assertions limited. Automated scan, modal focus, device/zoom/reduced motion and explicit manual scope required. |
| Performance/reliability | PARTIAL | CAS and recovery covered; measured large documents/history/concurrent operations/export and failures required. |
| End-to-end A–J | PARTIAL | Prior A/C/D/E/J partial or passed; new B/F/G/H/I evidence and affected regression reruns required. Production identity not exercised by synthetic fixture. |

No deployment, push, production data modification, independent auditor or new live spending authorized by this audit. Pending live allowance does not stop independent implementation.

## Final closure status

| Gap | Final status | Evidence / qualification |
|---|---|---|
| Live AI generation and provider-backed B/I | BLOCKED | Two explicitly authorized real attempts returned HTTP 400; wrapper defect fixed offline, remaining cause unresolved; two-call cap exhausted. |
| Long paragraphs and lists | COMPLETE AND VERIFIED | Measured linked ranges, rich/RTL/list/explicit-break/PDF text and bounds checks; browser/font reserve; free-mode linked ranges retained. Independent free-positioned content still needs review. |
| Versions / variants / pending comparison | COMPLETE AND VERIFIED | Stable-ID/property/canonical diffs, all retained versions, no-write pending view, UI selective restore and conflict/ownership tests. Structural/geometry restoration explicitly labelled review-only. |
| Field / entry / photo visibility | COMPLETE AND VERIFIED | Independent stored visibility; canonical data and image bytes retained; template/reload persistence and printable filtering. |
| Advanced design controls | COMPLETE AND VERIFIED to executed scope | Existing controls plus heading hierarchy/divider color, validated bounds and layout feedback. |
| Arabic / English UI | COMPLETE AND VERIFIED to executed workflow scope | Eleven English wizard steps with no untranslated labels; English editor/comparison/export/recovery; Arabic legacy/guided/editor flows. Provider-language quality blocked with generation. |
| DOCX in compatible renderer | COMPLETE AND VERIFIED | Six bilingual examples render and undergo actual Writer edit/save/reopen; corrected RTL/image/list defects. Actual Microsoft Word NOT VERIFIED. |
| Accessibility / devices | COMPLETE AND VERIFIED to documented scope | Four axe scans with no violations and retained incomplete contrast items; keyboard/modal/touch/viewport/reduced-motion/WebKit checks. Human screen-reader/physical-device/Firefox work NOT VERIFIED. |
| Performance / concurrency / recovery | COMPLETE AND VERIFIED to single-host scope | Large DOCX import, 120 edits/121 accessible snapshots, concurrent CAS, export during write, browser-process restart recovery. |
| Final journeys / acceptance gate | PARTIAL | A/C/D/E/F/G/H/J verified locally; B and provider part of I blocked. Completion declaration withheld. |

Historical observations retained: prior live failures; initial wrapper-contract regression failure; low-contrast labels, native modal focus escape, 768 px header overflow, DOCX bidi/image defects, the older page-count fixture failure, and browser/PDF wrap variance. Corrected cases were rerun. Prior reports are in historical/; failed visual/geometry logs remain in .runtime.

Unicode follow-up: aligned canvas and PDF Arabic fallback fonts and converted codepoint ranges for JavaScript UTF-16 slicing. The mixed Arabic/English/emoji test passes exact text reconstruction and canvas bounds. Earlier failed Unicode geometry evidence remains `acceptance-final-closure-browser.log`.
