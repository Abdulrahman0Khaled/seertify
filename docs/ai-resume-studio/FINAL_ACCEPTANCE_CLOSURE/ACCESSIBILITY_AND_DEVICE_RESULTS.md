# Accessibility and device results

**COMPLETE AND VERIFIED to this documented engineering scope; no WCAG certification is claimed.**

Axe-core 4.14.0 scanned Arabic empty workspace, English wizard review, English populated editor and English 200% text scaling. Final scans report zero violations. `color-contrast` remains in axe's incomplete/manual-review list in each state; that is not a clean contrast certification. Initial scans identified low-contrast helper labels, subsequently darkened and rerun.

Executed Chromium checks cover keyboard paragraph toolbar (Shift+F10), heading controls, native dialog Tab/Shift+Tab containment, Escape, focus restoration, focus outlines, touch-equivalent assistant toggle, independent scroll regions, reduced motion, actual process-restart recovery and viewport widths 1600/1024/768/390. A tablet header overflow and modal focus escape were reproduced, corrected and rerun. Tabs have associated panels and arrow/Home/End navigation; dialogs have labelled headings and error toasts use alert semantics.

WebKit also executed an Arabic guided draft edit/save at 1024×768. This is a second browser-engine check, not physical Safari/iOS verification. Existing browser journeys cover mobile sheets and assistant sizing/collapse.

Manual engineering inspection: English editor screenshot, bilingual PDF/LibreOffice contact sheets, labels/focus semantics and the source implementation were reviewed. Automated keyboard workflows are identified as automated; no human screen-reader listening session, physical touch device, Firefox or Microsoft Word session was performed. These remain NOT VERIFIED, not implicitly passing from axe.

Artifacts: `closure-browser/report.json` preserves every axe violation/incomplete result, device dimensions, browser status and checks; `english-editor.png` and existing mobile screenshots. Reproduce `node tests/browser_studio_closure.cjs` with validation-only axe available at the documented temporary module path.

The final extended result is `acceptance-final-unicode-browser.log`; it also verifies every mixed Arabic/English/emoji fragment codepoint and the actual canvas block/page bounds after the embedded font is ready. Earlier geometry failures remain separately logged.
