# Remaining work and release gates

This branch implements a reviewed structured Studio increment, not every product
capability in the original specification. Do not represent it as production-ready.

| Priority | Outstanding capability | Reason / next acceptance step |
|---|---|---|
| P1 | External OCR billing, provider behavior and accuracy validation | Optional external OCR is implemented behind configured AIService provider/budget/cache controls (Gemini or native `google/gemini` through OpenRouter), with local sparse-page detection, sanitized subsets and exact-page validation. No live-provider accuracy has been assessed. Verify actual provider billing/limits and measure an adjudicated Arabic/English/mixed scan corpus, including faint, rotated and mixed text-layer pages. |
| P1 | Real PDF conversion and office/font layout verification | Gotenberg/LibreOffice are unavailable here. Configure an isolated pinned converter, test text round trips and inspect PDF/Word pagination, Arabic glyphs, contact details and mixed-direction dates across all templates. Mock or failure-path tests do not certify this. |
| P1 | Human-reviewed fact/import quality corpus | Current checks are synthetic. Measure field precision/recall, unsupported-claim detection and retention on reviewed external-style documents, including complex layouts; do not infer semantic correctness from heuristic rewrite screens. |
| P1 | Dependency SBOM, legal review, production retention/backup controls | Project metadata and private storage controls were reviewed, not a complete transitive vulnerability/license or Saudi PDPL assessment. Define production processors, transfers, backup expiry and physical deletion expectations. |
| P2 | Complete AI interview, empty-summary generation and whole-document translation/localization | The delivered AI path rewrites a selected confirmed passage; local prompts ask about missing facts. A conversational fact-collection wizard, empty-summary generation and coordinated translation of every section are not implemented or validated. Add typed operations and reviewed bilingual factual fixtures before exposing them. |
| P2 | Original DOCX layout preservation | Rebuild is the only supported mode. Arbitrary run/table-preserving edits need dedicated fixtures and a limited supported-construct contract; current preserve requests are rejected explicitly. |
| P2 | Advanced extraction of all career/custom sections | The existing parser maps selected structured fields; education may remain a raw detail. Headers, footnotes, embedded objects, nested tables and every award/research/custom section are not fully classified. Original bytes remain available; review and manually complete missing sections. |
| P2 | Docling/MarkItDown comparative PoC and complex-column reading order | These were assessed as optional heavier dependencies, not installed or benchmarked here. Current pipeline uses pypdf with conditional pdfplumber and python-docx. Run corpus/RSS/latency comparisons before replacing it. |
| P2 | Resumable background jobs, user cancellation and server-scale load tests | Imports and local PDF preflight use short bounded subprocesses; external OCR has page, byte, provider-budget and cache controls. Versions and create retries are transactional/idempotent. There is no durable heavy-processing queue or UI cancellation. Add these when measured OCR/conversion workloads justify them and benchmark aggregate resource quotas. |
| P2 | Semantic matching/calibrated content-quality measures | Current match is explainable normalized/bilingual keyword evidence, with line-cue requirement categories; tenure is not inferred. RapidFuzz/embeddings and calibrated professional language measures remain future evaluated additions. |

The existing CV library and legacy drafts remain separate sources during this
explicit-copy transition; no automatic migration/activation or profile overwrite
was performed. Production deployment and external application submission were
not performed. See [final report](FINAL_IMPLEMENTATION_REPORT.md) and
[independent review handoff](INDEPENDENT_REVIEW_HANDOFF.md).
