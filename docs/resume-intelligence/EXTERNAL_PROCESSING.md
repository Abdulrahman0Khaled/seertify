# Hybrid external document processing

Resume Studio uses local processing for cheap deterministic operations and the
platform's active external AI account for explicitly selected PDF transcription.
It does not require a local vision model, GPU, Tesseract or OCR language download.
This increment implements external OCR; it does not introduce every possible
external document-analysis, translation or semantic-matching operation.

## Routing and trust

```mermaid
flowchart LR
    A[Uploaded PDF] --> B[Bounded local inspection]
    B --> C[Native page text and quality checks]
    C --> D{External processing selected?}
    D -->|No| H[Conservative local field mapping; no AI request]
    D -->|Yes| E{Full external reread selected?}
    E -->|Yes| F[Sanitized subset of all pages]
    E -->|No| Q[Select pages still failing quality checks]
    Q -->|No poor pages| H
    Q -->|Poor pages| M[Sanitized poor pages]
    F --> M
    M --> N[Active Gemini or OpenRouter PDF-native model]
    N --> V[Readable exact-page response required]
    V --> H
    H --> I[Unconfirmed fields, transcript and immutable source]
    I --> K[User correction and confirmation]
```

The default import is local. The UI checkbox applies to the next upload and
resets on success. A bounded local quality helper assesses each PDF page using
sparsity (fewer than 25 non-whitespace characters), replacement and CID markers,
control/private-use glyphs, low letter density, fragmented single-character
tokens, repeated glyphs, and images with sparse text (fewer than 120 visible
characters). Pages that fail these heuristics first try local `pdfplumber`
layout extraction. `auto` sends only pages still failing quality checks, and
makes no AI request when every page is readable. `external` sends every page
only when the user explicitly chooses a full reread. Good native text may be
merged with OCR on an explicitly full reread; poor/corrupt native text is
replaced by OCR and is not merged, preventing corrupt glyphs from contaminating
the transcript. DOCX/TXT/JSON remain local. Existing optional narrow AI rewrite
is unchanged.

These quality checks are routing heuristics. They cannot prove that extraction
is complete or that a transcribed statement is true. OCR output is rejected if
it still fails readability checks, even when it is nonempty.

PDF inspection runs in a subprocess with an 18-second timeout, 15-second CPU
limit, 512 MiB address-space ceiling and two concurrent inspector slots. The
original is limited to 5 MiB and 15 pages; external requests default to at most
five pages. A fresh pypdf writer copies just those pages, omitting source
catalog metadata, attachments and page actions/annotations. Page contents
themselves, including personal contact details and visible links, remain in the
request. No URL fetching or provider file-upload service is used. Original bytes
are stored unchanged only after a successful complete import.

## Configuration

Use the existing provider selection and key (`GEMINI_API_KEY` or
`OPENROUTER_API_KEY`); OCR does not switch accounts automatically. For direct
Gemini install `pip install -r requirements-ocr.txt` in the application environment.
Use [`.env.example`](../../.env.example) for supported settings:

| Setting | Default | Purpose |
|---|---|---|
| `RESUME_OCR_ENABLED` | `true` | Make optional OCR available when the active account/model is configured. |
| `RESUME_OCR_MODEL` | active model | PDF-capable model override within the active provider; direct `gemini-*`, or `google/gemini-*` on OpenRouter. A text-only active model requires this override. |
| `RESUME_OCR_MAX_PAGES` | `5` | Maximum external pages per request, configurable 1–15. |
| `RESUME_OCR_INPUT_TOKEN_RESERVATION` | `32000` | Full input-token accounting reservation, configurable 4096–200000. |
| `RESUME_OCR_MAX_OUTPUT_TOKENS` | `8000` | Output cap, configurable 256–8000. |
| `RESUME_OCR_MAX_PROMPT_PRICE` | `1.00` | USD per million input tokens for routing/accounting. |
| `RESUME_OCR_MAX_COMPLETION_PRICE` | `5.00` | USD per million output/thought tokens for routing/accounting. |
| `RESUME_OCR_CACHE_TTL_SECONDS` | `3600` | User-private OCR cache validity, configurable 60–86400 seconds. |

Model-name checks restrict the transport family; they do not verify provider
availability or certify every Gemini variant's PDF/structured-output support.
Capability discovery reads configuration without a paid probe. Select a
PDF-native, structured-output model and verify the selected provider/model in
the intended account before release.

## Cost and retries

`AIService` shares the existing per-user daily money/token/call budgets,
transactional in-flight deduplication and circuit breaker with other AI tasks.
One OCR attempt reserves the full configured input allowance plus output cap;
default reservation is 40,000 tokens and USD 0.072. Page/prompt admission also
uses a conservative 4096-token-per-page heuristic. Neither is a universally
valid maximum for every media resolution/model. Operators must calibrate rates
and reservation against the selected model. Direct Gemini cost reconciliation
is a configured-rate **estimate**, not a provider-enforced dollar ceiling.

OpenRouter receives explicit prompt/completion routing price limits, no request
fee allowance, `data_collection: deny`, no fallback providers, and file-parser
engine `native`. It must fail if the chosen model cannot read PDFs natively;
there is no automatic separately billed Mistral OCR fallback. Direct Gemini
uses `thinking_level: low`, suppresses thought summaries and sets the output
cap. App and SDK retries are disabled for OCR. Ambiguous failures retain their
reservation. Valid reported usage reconciles it; missing/invalid usage is never
treated as zero. A private cache hit reports `charged:false`.

## Data, failure and deletion

Schema validation requires exactly one readable entry for every requested
original page, with no extra/duplicate pages, 20,000 characters per page and
100,000 total. An unreadable/empty page fails validation. The app saves no
partial resume and reports that a reservation may still have been charged.
Local mapping remains heuristic and every imported fact remains
`extracted_unconfirmed`, including provider transcriptions. The full extracted
transcript is stored as `resume_sources.extraction.text` with its SHA-256
checksum, separate from editable canonical fields and available after reload.
This uses the existing source record; no database schema migration is needed.
Source alignment is shown separately from factual truth. Malformed or reversed
professional dates and conflicting evidence block `/verify`; rewrite checks are
repeated when a proposal is accepted or edited. These are conservative review
gates, not semantic or external fact verification.

Telemetry records source hash, byte/page counts, model, task, duration and
numeric usage. PDF/base64 bytes, filenames, OCR text and resume API bodies are
omitted at both provider and HTTP logging boundaries. Provider errors use safe
codes without remote body text. The owner-private result cache stores OCR
plaintext plus source fingerprint, not uploaded PDF bytes, and is partitioned
by user, model/configuration, credential scope, pages, language and source hash.

Deleting a resume clears OCR cache entries for its sources. A failed local
mapping/store operation discards its orphan OCR cache. TTL controls reuse;
expired entries are purged on subsequent AI cache activity, so it is not a
guaranteed wall-clock physical-erasure timer. If cleanup storage fails, the
original import error remains and reuse still expires. Backups and provider
retention require the deployment's policy. Gemini `store:false` disables
interaction history storage; it does not promise zero provider retention or
establish legal compliance. See [privacy](SECURITY_PRIVACY.md).

## Verified scope

Offline tests exercise provider wire formats, the real installed Gemini SDK
with mocked HTTP, budgets, missing usage, cache isolation/deletion, exact page
coverage, mixed native/scanned sources, original-byte retention, HTTP logging,
and UI/API integration with a fake external provider. No paid provider call,
billing verification, Arabic OCR accuracy measurement or production deployment
was performed. Human-reviewed Arabic/English/mixed scan fixtures, model billing
checks and operational load/retention checks remain release work.

Primary provider references checked during implementation:
[Gemini PDF input](https://ai.google.dev/gemini-api/docs/document-processing),
[structured output](https://ai.google.dev/gemini-api/docs/structured-output),
[Interactions API](https://ai.google.dev/api/interactions-api),
[thinking controls and output caps](https://ai.google.dev/gemini-api/docs/thinking),
[OpenRouter native PDF routing](https://openrouter.ai/docs/guides/overview/multimodal/pdfs).
