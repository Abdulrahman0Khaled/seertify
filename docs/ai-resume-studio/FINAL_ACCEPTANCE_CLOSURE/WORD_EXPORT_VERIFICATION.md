# Editable Word output

**COMPLETE AND VERIFIED using LibreOffice. Actual Microsoft Word: NOT VERIFIED.**

Six representative files cover Arabic/English × ATS Classic, Modern Columns and Creative. They open in LibreOffice 24.2.7.2 and render to PDF without corruption. The files retain ordinary editable text runs, heading styles, editable bullet-list paragraphs, hyperlinks and embedded images. A normal text change was saved/re-rendered, and actual LibreOffice Writer UNO open → edit → DOCX save → reopen → PDF rendering is separately recorded in `uno-report.json`.

Visual inspection found and corrected two defects: RTL `w:jc` alignment was inverted, and image width followed the entire flow column. Paragraph alignment now accounts for Word's bidi interpretation, and embedded pictures fit both stored width and height. [Microsoft's bidi alignment clarification](https://learn.microsoft.com/hr-hr/openspecs/office_standards/ms-oe376/26ecf09a-0f0b-4574-9907-ebd1ddf3015f).

Rich paragraphs/lists remain separate editable paragraphs. Explicit flow breaks use Word page-break properties; mixed page sizes retain sections. Uniform-paper automatic PDF continuations stay one logical editable paragraph for Word to paginate. This avoids duplicating continuation text or inserting empty sections for each PDF fragment.

DOCX intentionally uses logical reading order, rather than duplicating absolute PDF/sidebar positioning. Lists, images and links remain usable, but sidebar geometry is not pixel-identical. System font matching substitutes Arial → Liberation Sans, Georgia → Noto Serif, and unavailable IBM Plex Sans Arabic → installed fallback families. PDF embeds the local Arabic fallback. Target Word font availability can differ.

Evidence: `closure-documents/report.json`, `word-contact-sheet.png`, original and edited DOCX/PDF files, `libreoffice.log`, `uno-report.json`, `closure-word-uno.log`. Contact sheets were visually inspected after corrections. The validation-only `python3-uno` OS package and temporary axe package are not app runtime dependencies.

Reproduce:

```sh
.runtime/resume-venv/bin/python -m tests.verify_studio_closure_documents
/usr/bin/python3 tests/verify_studio_word_uno.py
```

All six actual Writer edit/save/reopen examples retained one page before and after the edit. The source/report test scope is synthetic; no interactive Microsoft Word session was performed.
