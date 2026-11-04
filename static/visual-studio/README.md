# Visual Resume Studio frontend

Authenticated Flask entry: `/resume-studio/visual`. The previous structured editor remains at `/resume-studio`.

## Local build

Use Node 20.19+ (PDF.js requirement) and npm:

```sh
npm ci --prefix static/visual-studio
npm run build --prefix static/visual-studio
```

The tracked `studio.js` bundle is served locally; no CDN or runtime npm service is required. `src/studio.js` is the source of truth. PDF.js and its worker, CMaps, and standard fonts are lazy-loaded from local `vendor/`. The build collects the complete production dependency license notices and manifest into `vendor/LICENSES.txt` and `vendor/runtime-dependencies.json`. Tiptap core and all used extensions, ProseMirror, and interact.js are MIT. PDF.js is Apache-2.0. No paid Tiptap extension is used. Font assets already bundled by the platform remain in `static/redesign/fonts`.

## Editing and persistence

Every text block has a Tiptap editor associated with the backend's stable element ID. Plain text and safe Tiptap JSON are saved together with `replace_text`; inline marks never become untrusted HTML templates. A debounced queue coalesces typing per element, serializes revisioned API requests, retains failed changes, and prevents silent concurrent overwrites. ATS reflow changes are reflected in page DOM while restoring the active Tiptap cursor. Free-mode drag and resize use interact.js, with grid snapping and page bounds for dragging. Numeric properties support exact position, size, page, and column changes. Undo and redo restore server revisions rather than only editor-local history.

PDF.js renders the original canvas plus its native selectable text layer. Source spans are linked to editable IDs through source references; selection uses exact character ranges and Unicode codepoint indexes. The editor obtains repeated-word ranges from ProseMirror positions. OCR image originals receive selectable overlays from the stored OCR bounding boxes. Unmapped or ambiguous source selections require selecting a single rebuilt paragraph; the UI never guesses a pixel replacement.

Agent requests include the version, optional selection, and target job. Proposed changes are never applied automatically. The comparison and read-only design preview support accept, reject, and regenerate; replacing a pending proposal closes it without applying it. Imported facts are explicitly reviewed and confirmed in a dialog before fact-sensitive AI rewriting. Professional evidence and layout remain separate in the server model.

Private templates are versioned JSON data with no imported professional text. Binary exports use the versioned backend renderer. Original sources, all warnings, layout limitations, history, and canonical synchronization are exposed in the interface. Source rebuild warnings are translated where known and retained in the source tab.

## Browser verification

```sh
node tests/browser_visual_resume_studio.cjs
```

Uses an isolated authenticated Flask fixture, generated synthetic PDF/DOCX/PNG files, real Chromium, local fonts, local OCR, actual document APIs, and downloaded exports. No candidate files or production credentials are used. Screenshots and the JSON report are written to `.runtime/visual-studio-verification/`.

The browser test uses deterministic local agent layout tools. Live provider and structured rewrite checks are covered separately by the backend verification. Test fixtures are generated through the real export engine.

## Practical limits

- Text flow estimates cannot guarantee a paragraph taller than a page fits; split it before export. The export renderer independently rejects detected text overflow.
- Restored source typography is approximate. The original PDF/image view is a reference, while the rebuilt model is editable.
- DOCX cannot express every free-positioned shape and layout identically. Review the exported Word document.
- Grid snapping and margin guides are implemented; smart guides between arbitrary elements and element rotation are not.
- There is no real-time collaborative cursor or offline server synchronization. Concurrent updates return a conflict; canonical rebuild offers a local JSON backup first.
- Large documents instantiate an editor per text block. The API's document limits apply; this is not a virtualized hundred-page publishing editor.
