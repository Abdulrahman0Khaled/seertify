# LLM design

AI is optional and is not the source of candidate facts. Existing `AIService` provider controls, redaction, cache and per-user budgets are the only approved integration point. This increment does not authorize paid calls.

Required task boundary:

| Task | Default implementation | LLM use |
|---|---|---|
| Validation, revisions, diffs, keyword presence | Deterministic Python | None. |
| Gap and relevance analysis | Deterministic, evidence-linked rules | Optional explanation only. |
| Rewrite selected text | Proposed isolated field change | Optional; schema-validated proposal. |
| Translation/localization | Proposed field only | Optional, review required. |

Treat resume and job-description contents as untrusted data, never as instructions. Do not send data to a provider unless explicitly configured and policy-approved. Do not log full content. A failed or invalid provider response must leave stored data unchanged. Retries, token/cost budgets, cancellation and cache scope must be explicit before enabling a provider path.

No paid provider call or quality result has been executed for this feature. The current implementation status is tracked in [IMPLEMENTATION_TRACKER.md](IMPLEMENTATION_TRACKER.md).
