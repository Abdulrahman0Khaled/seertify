# Parsing pipeline

Target flow:

```text
upload → size/type/signature checks → isolated extraction → quality checks
       → conservative structured mapping + source evidence
       → user field review → save as a new resume revision
```

Implemented product input: PDF, DOCX, TXT, and canonical JSON. HTML and Markdown are export-only. PDF must contain extractable text; OCR is unavailable and scanned files without a text layer fail explicitly. Import is rebuild-only; arbitrary source DOCX layout is not preserved. Files are capped at 5 MiB and parsing runs in a bounded subprocess with timeout/resource limits. JSON imported provenance is reset to `extracted_unconfirmed`, even if the supplied JSON claimed `verified`.

Security checks must include extension/content mismatch, size and page limits, malformed files, encrypted PDFs, DOCX ZIP expansion and unsafe archive entries, parser timeouts, and temporary-file cleanup. All temporary data stays in a private workspace or bounded temporary directory. Source files remain byte-for-byte unchanged.

DOCX extraction should preserve paragraph/table ordering to the demonstrated extent. Unsupported headers, footers, text boxes, images and floating objects must be surfaced as limitations. OCR languages `ara` and `eng` are not installed or verified in this environment. No OCR accuracy is claimed.

The existing `cv_parser.py` supplies heuristic mappings for extracted text; its output is treated as unconfirmed and reviewed by the user. The new isolated ingestion wrapper handles PDF, DOCX, TXT and canonical JSON. Focused parser tests pass, but extraction accuracy has not been evaluated against a human-adjudicated corpus.
