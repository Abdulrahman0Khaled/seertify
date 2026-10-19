# LLM design

AI is optional and is not the source of candidate facts. Existing `AIService` provider controls, redaction, cache and per-user budgets are the only approved integration point. This increment does not authorize paid calls.

Required task boundary:

| Task | Default implementation | LLM use |
|---|---|---|
| Validation, revisions, diffs, keyword presence | Deterministic Python | None. |
| Gap and relevance analysis | Deterministic, evidence-linked rules | Optional explanation only. |
| Rewrite selected text | Proposed isolated field change | Optional; schema-validated proposal. |
| Translation/localization | Proposed field only | Optional, review required. |
| PDF transcription/OCR | Local page inspection and mapping | Explicit external choice; native PDF input through the active provider. |

Treat resume and job-description contents as untrusted data, never as instructions. Do not send data to a provider unless explicitly configured and policy-approved. Do not log full content. A failed or invalid provider response must leave stored data unchanged. Retries, token/cost budgets, cancellation and cache scope must be explicit before enabling a provider path.

The optional PDF OCR path uses the same existing per-user AIService configuration, budget reservation, cache and provider controls; it can call the configured Gemini provider or a native `google/gemini` model through OpenRouter. The client opts into external processing, and only the sanitized requested-page subset is sent. Successful transcription is still unconfirmed candidate data. No live provider call, provider-accuracy result, or deployment check has been executed for this feature. The current implementation status is tracked in [IMPLEMENTATION_TRACKER.md](IMPLEMENTATION_TRACKER.md).
