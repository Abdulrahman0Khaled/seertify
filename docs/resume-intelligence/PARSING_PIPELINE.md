# Parsing pipeline

Target flow:

```text
upload → size/type/signature checks → isolated extraction → quality checks
       → conservative structured mapping + source evidence
       → user field review → save as a new resume revision
```

Implemented product input: PDF, DOCX, TXT, and canonical JSON. HTML and Markdown are export-only. PDF import offers local text extraction by default and an optional external OCR choice. In automatic mode, pages with fewer than 25 non-whitespace extracted characters are sent for OCR; explicit external mode requests OCR for all pages. The original PDF is inspected locally first, and only a sanitized PDF subset of requested pages is sent externally. Source files are capped at 5 MiB, PDFs at 15 pages, and the configured default OCR request is capped at 5 pages. Import is rebuild-only; arbitrary source DOCX layout is not preserved. Parsing and PDF preflight run in bounded subprocesses with time and resource limits. JSON imported provenance is reset to `extracted_unconfirmed`, even if the supplied JSON claimed `verified`.

Security checks must include extension/content mismatch, size and page limits, malformed files, encrypted PDFs, DOCX ZIP expansion and unsafe archive entries, parser timeouts, and temporary-file cleanup. All temporary data stays in a private workspace or bounded temporary directory. Source files remain byte-for-byte unchanged.

DOCX extraction should preserve paragraph/table ordering to the demonstrated extent. Unsupported headers, footers, text boxes, images and floating objects must be surfaced as limitations. OCR uses the explicitly configured active provider (Gemini directly or a native `google/gemini` model through OpenRouter); no local OCR model or Tesseract installation is required. Successful OCR must return nonempty text for exactly the requested pages; incomplete or mismatched responses fail the import. OCR-derived facts remain `extracted_unconfirmed`, and the original PDF bytes are retained. No provider accuracy or deployment readiness is claimed.

The existing `cv_parser.py` supplies heuristic mappings for extracted text; its output is treated as unconfirmed and reviewed by the user. The isolated ingestion wrapper handles PDF, DOCX, TXT and canonical JSON. Focused parser/OCR contract tests use synthetic inputs; extraction accuracy has not been evaluated against a human-adjudicated corpus, and no live provider accuracy or deployment result is claimed.
