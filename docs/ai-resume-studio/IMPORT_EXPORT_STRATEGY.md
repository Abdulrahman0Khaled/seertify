# Import and export

Preserve existing import services: PDF/DOCX/TXT/JSON and local image/OCR rebuild. The uploaded original remains immutable under user-scoped storage. Extracted uncertain facts retain their evidence/review status. Rebuild and approximate original geometry are distinct modes; no guarantee of recovering original font/graphics. Imported professional facts require explicit review before agent rewriting.

Content reconstruction feeds `StudioDocument.content` and stable field-referenced elements. Changing template does not reparse the source or drop fields. JSON project export retains content, evidence, geometry, tokens and hidden sections. Unknown schema versions are rejected rather than silently converted. Plain JSON Resume files use the existing import mapping and its explicit unsupported-content warnings.

PDF/HTML/PNG render positioned elements; PDF checks actual used text boxes and extracted token multiplicities. Browser preview and PDF use the same style/element geometry. A4 and Letter are supported. Font fallback and mixed-script reader extraction can differ. Explicit section hiding applies to visible/print output only, preserving master data and project JSON.

DOCX uses editable logical paragraphs with inline formatting and bidi XML. This preserves text/editability, not pixel-identical sidebar/free-position geometry. Word page wrapping can differ; review in the target Word application is still needed. Existing LaTeX workflows remain separate. No LaTeX rendering dependency was added.

Rendering is local in resource-limited subprocesses with sanitized environment, size/pixel/page/time limits and no arbitrary remote image fetches. No source or export is sent externally without the existing explicit OCR/provider controls. New template code is never executed.

Validation: focused document tests, real browser binary downloads, bilingual template export matrix and contact sheets. Record executed outcomes in TEST_EVIDENCE.md; do not carry earlier live-provider results forward as verification of new code.
