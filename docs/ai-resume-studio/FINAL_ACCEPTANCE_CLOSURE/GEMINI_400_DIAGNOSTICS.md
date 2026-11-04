# Gemini HTTP 400 investigation — 2026-10-21

**GEMINI HTTP 400 UNRESOLVED — DIAGNOSTIC EVIDENCE REQUIRED**

No new provider generation, token-counting or model-metadata requests were made in this investigation. Only public documentation was fetched. The two earlier authorized generation attempts remain failures. Offline hardening is verified, but the saved error cannot establish which argument Google rejected. Full AI Resume Studio acceptance remains open.

## Actual evidence and its limits

Reviewed the existing `FINAL_AUDIT_HANDOFF.md`, `LIVE_AI_INTEGRATION_RESULTS.md`, `GAP_CLOSURE_MATRIX.md`, `FULL_STACK_ACCEPTANCE.md`, `../FINAL_IMPLEMENTATION_REPORT.md`, historical reports/logs, provider adapter, builder/planner registrations, model metadata and private persistent ledger.

Both extraction attempts reached Gemini and returned HTTP 400. The preserved provider response summary in [provider-rejection.json](provider-rejection.json) contains:

```json
{"status":400,"path":"/v1beta/interactions","message":"Request contains an invalid argument."}
```

The message is Google's saved message. `upstream_bad_request` is an **application-generated mapping of HTTP 400**, and `BUILDER_AI_UNAVAILABLE` is the builder's wrapper. Neither is Google's original symbolic error code. The capture discarded the original error `code`, `status`, details/field violations, response headers and correlation identifiers. It also did not persist the full original serialized request. Those missing values cannot be recovered from the sanitized summary or invented from the HTTP status.

The earlier model metadata GET returned HTTP 200 for `models/gemini-3.8-flash`. This established authentication/model discovery then, not generation permission, billing readiness or acceptance of the request. The metadata's generation-method list alone does not establish the Interactions contract.

The private ledger `.runtime/ai-resume-studio-verification/synthetic-live-ai.sqlite3` was opened read-only. Before and after this work it has the same row and identical file SHA-256:

| UTC day | Reserved tokens | Reserved nanodollars | Calls |
|---|---:|---:|---:|
| 2026-10-21 | 17,722 | 12,861,000 | 2 |

File SHA-256: `12e11f26f2b2407f464792b90a7937865bf6ff83fbc204e8e2da138c972691f7`. See [before](gemini-offline-evidence/ledger-before.json) and [after](gemini-offline-evidence/ledger-after.json). The $0.012861 figure is reserved accounting at the previously configured rates, **not an actual invoice or a conservative bound at current Gemini prices**. No usage totals accompanied either failure. No row, file or allowance was reset.

## Request reconstruction

The [synthetic request fixture](../../../tests/fixtures/gemini/reconstructed-builder-request.json) was generated offline through the pre-investigation adapter, real builder registration, AIService and installed SDK. It uses the fictional browser input from the prior test. It captures the reproducible request **shape**, not the unavailable historical bytes. Its simulated 400 response reproduces error propagation, not the unknown server-side rejection condition.

| Component | Before this investigation / failed path |
|---|---|
| Adapter | `AIService._call_gemini` in `ai_service.py`; direct Gemini, no OpenRouter request |
| SDK | Installed `google-genai 2.31.0`; httpx 0.28.1, pydantic 2.14.1. Historical wire artifacts did not independently record the SDK version |
| Endpoint | `POST https://generativelanguage.googleapis.com/v1beta/interactions`; SDK default version was implicit |
| Model | Configured `gemini-3.8-flash`; unchanged |
| Input | JSON **string** containing `candidate_evidence` and `untrusted_task_data`; separate string `system_instruction` |
| Task | `studio_builder` is registered before `_run`; fields, records and follow-up required; literal values only |
| Response format | `{ "type":"text", "mime_type":"application/json", "schema": <builder schema> }` |
| Generation config | `{ "temperature":0.2, "max_output_tokens":2000 }` |
| Limits | Prior live fixture: input reservation ≤24,000 tokens, output ≤2,000, application attempts=1; request timeout=35 seconds |
| Output schema | Object with `fields[]` (`path`, `value`), `records[]` (`section`, `fields[]` of `key`, `value`), `follow_up`; allowlisted enums, required properties, bounded strings/arrays, no extra properties |
| Tools | No Gemini function/tool declarations, tool choice, agent identifier or remote tool execution |
| Editor actions | Planner operations are JSON response **data**, subsequently validated and approved locally; they are not Gemini function declarations |
| Storage/background | Omitted. Google documents storage enabled by default; no background request was specified |
| Parsing | SDK `.output_text`, optional fence removal, JSON decode; earlier adapter did not require terminal `completed` status |
| Usage | Input + visible output + thought tokens; cost calculated using configured rates; missing usage keeps the reservation |

OpenRouter-only `messages`, `reasoning`, `provider.max_price` and `response_format.json_schema` exist in `_run`'s shared cache/budget payload but are **not sent to Gemini**. `reasoning_enabled=False` previously did not map to a Gemini thinking setting. There was no transmitted `thinking_level="minimal"` in the failed request.

## Official compatibility findings

1. The [Interactions reference](https://ai.google.dev/api/interactions-api) explicitly lists `gemini-3.8-flash` under the v1beta endpoint. The [model page](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash) supports structured text output, a 65,536-token output limit and low/medium/high thinking. `minimal` is unsupported for this model. A 2,000-token cap is below the documented maximum; truncation can still occur.
2. The [structured-output guide](https://ai.google.dev/gemini-api/docs/structured-output) uses the JSON text wrapper already present in the two failed calls. The earlier bare-schema correction remains in place. The guide permits the builder/planner's type/enum/object/array features; string-length constraints are ignored by the provider and enforced by our application. It warns that schema complexity can cause rejection but gives no proof that this particular schema was rejected.
3. The [downloadable OpenAPI](https://ai.google.dev/static/api/interactions.openapi.json) includes `GenerationConfig.temperature` and `top_p` with `deprecated:true`, although the rendered reference omits them. The installed SDK also includes them. Google's [SDK restoration commit](https://github.com/googleapis/python-genai/commit/9c9b084) confirms their deprecated restoration. **Deprecation/omission is not evidence that temperature caused the 400.** The original wrapped request passes the local projection of this published contract.
4. The OpenAPI `ResponseFormat` union permits arbitrary dictionaries, and SDK models are permissive. Neither SDK acceptance nor JSON Schema validation reproduces Google's full semantic validation. Our strict JSON-text profile intentionally rejects a bare schema, but this does not prove that a live server returns 400 for it. See [fixture provenance](../../../tests/fixtures/gemini/README.md).
5. The [error reference](https://ai.google.dev/gemini-api/docs/api-errors) associates multiple causes with 400, including unknown parameters and unmet prerequisites. With the original symbolic code and field details missing, neither invalid parameters, schema complexity nor a prerequisite/billing restriction can be confirmed or excluded from this error alone.
6. The [Interactions overview](https://ai.google.dev/gemini-api/docs/interactions-overview) permits stateless requests with `store=false`; background execution requires storage. This application supplies current context on each independent request, so explicitly synchronous/stateless operation fits its workflow. No stored-interaction continuation or previous thought history is replayed.

There is no evidence that Interactions fundamentally cannot support this operation. Switching to generateContent would introduce another unverified path, so no API interface, provider, model, billing project or credential was switched.

## Changes verified offline

- `ai_service.py`: pins v1beta, omits deprecated temperature, explicitly sends `store=false` and `background=false`, checks `status==completed`, rejects unexpected function calls, retains bounded structured remote error codes/field paths in private monitor events, and advances the cache version. Browser errors remain safe application messages.
- On the exact configured 3.8 Flash model, `reasoning_enabled=False` now requests documented `thinking_level=low`. It does not attempt to disable thinking or send unsupported `minimal`. Other model identifiers receive no new thinking parameter.
- **Confirmed independent budget defect:** google-genai 2.31.0's Interactions bridge interprets `HttpRetryOptions(attempts=1)` as one extra retry. Setting zero also fails because the parent client normalizes it back to one. Before the change, real-SDK fixture responses 429/503 produced two HTTP attempts per application reservation. The adapter now sets this client's generated `interactions.sdk_configuration.retry_config=None`, which disables retries. HTTP attempt-count tests prove one attempt, including timeout handling. This version-specific configuration is covered by regression tests and fails closed if the control is absent. It does not explain the historical 400, which was not a retryable status.
- `tests/gemini_synthetic_diagnostics.py` and `tests/resume_browser_server.py`: future explicitly authorized synthetic runs append uniquely named rejection records with remote code, redacted message, field paths, request shape, schema/body hashes and limits. They omit headers, credentials and prompt content. Earlier records are preserved. No live mode was invoked here.
- `tests/test_gemini_interactions_contract.py`, fixture/profile files, `tests/test_studio_closure.py`, `tests/test_observability.py`: installed-SDK contract/parser checks and safe error/retry assertions.
- `tests/browser_gemini_rejection.cjs`: real Flask/Chromium/SQLite failure and manual-recovery journey with only the Gemini HTTP transport doubled. No production UI changes.

These are verified local corrections and simplifications. **A verified root-cause fix for the two historical 400s has not been established.**

## Offline verification results

| Check | Result and evidence |
|---|---|
| Before-change regressions | Status acceptance, unexpected function call, missing remote-code capture and hidden retry assertions fail against the previous adapter; [log](gemini-offline-evidence/pre-fix-tests.log) |
| Real installed SDK | 15 contract tests pass; real serialized HTTP request and `steps → model_output.content.text → output_text` parser, not a substituted `genai.Client`; [final log](gemini-offline-evidence/final-contract-tests.log) |
| Representative errors | Missing/empty/malformed/oversized JSON, schema-invalid extraction, nonterminal/partial status, unexpected function calls, 400/403/429/503 and timeout; no generated fallback reported as provider output |
| Workflow integration | Doubled real-SDK extraction → literal field/record proposals → approval → draft finish; selected rewrite → preview → approval → canonical persistence → property reversion; separate structured design plan → preview → approval → reopened SQLite content; exactly three doubled HTTP requests |
| Affected application suite | **127 tests pass**: Gemini contract, AIService, observability, builder, editor, closure and OCR transport; [log](gemini-offline-evidence/application-tests.log) |
| Proposed settings | Same three-request workflow passes offline with 24k input/2k output, low thinking and current accounting rates; [serialized shapes](gemini-offline-evidence/corrected-request-shapes.json) |
| Browser rejection | Chromium passes: real SDK rejection reaches browser, no proposals/implicit fallback, manual completion persists through reload, one doubled transport attempt; [report](gemini-offline-evidence/browser-offline-rejection.json) |
| Existing browser checks | Guided Chromium passes 16 checks; closure Chromium passes with WebKit Arabic draft-save check; [guided](gemini-offline-evidence/browser-guided.log), [closure](gemini-offline-evidence/browser-closure.log) |
| Historical accounting | File hash and rows unchanged; no extra provider calls |

Reproduce the application suite:

```sh
.runtime/resume-venv/bin/python -m unittest tests.test_gemini_interactions_contract tests.test_ai_service tests.test_observability tests.test_studio_builder tests.test_studio_editor tests.test_studio_closure tests.test_resume_ocr_transport -v
node tests/browser_gemini_rejection.cjs
RESUME_BROWSER_LIVE_AI=false RESUME_VERIFY_LIVE_AI=false node tests/browser_guided_resume_studio.cjs
RESUME_BROWSER_LIVE_AI=false RESUME_VERIFY_LIVE_AI=false node tests/browser_studio_closure.cjs
```

The schema checks use jsonschema 4.10.3 against an explicitly limited local projection, not Google's production validator. Offline fixtures cannot establish live structured-output quality, latency, model access, billing readiness, accepted schema complexity or provider acceptance. No new full-product completion claim follows from these checks.

## Proposed next acceptance — NOT AUTHORIZED OR EXECUTED

The exact next generation authorization proposed is **at most three synthetic calls and $0.08 additional estimated provider cost**, stopping on the first failure. Keep direct Gemini `gemini-3.8-flash` at the same v1beta endpoint, project and credential. No preliminary generation probe, OCR, search, tools or fallback service. Three separate calls are needed because selected-paragraph scope deliberately rejects additional design operations; combining unrelated design edits with that rewrite would violate the product's selection guard.

| Ordered generation | Input and mandatory success criteria | Checks reusing its response |
|---|---|---|
| 1: guided extraction | Fictional Mira Synthetic identity, a literal Python-services summary, one explicit employment record. Require completed, schema-valid fields + employment record, literal values and useful follow-up; missing required proposals is failure | Preview unchanged draft, approve intended proposals in UI, finish, reopen and verify canonical fields. No second extraction/follow-up generation |
| 2: selected rewrite | Select the created summary through paragraph hover controls; request shorter wording using its confirmed evidence. Require one bounded `replace_text`, same element/range, no invented facts and an actual wording change | Preview unchanged canonical state, approve, reload, verify canonical synchronization, individually revert through history and verify original text. No regenerated rewrite for undo/reload |
| 3: related design actions | A document-scope instruction naming two stable element IDs and explicit visual properties, deliberately outside the local command grammar. Require at least two intended allowlisted style operations and unchanged professional content | Review one combined proposal, approve, reload, verify both styles, selectively revert and preserve unrelated manual changes. No extra generation for preview/apply/history |

Budget calculation: the [current standard pricing](https://ai.google.dev/gemini-api/docs/pricing.md) is $0.75/M input and $3.75/M output including thinking through 2026-12-31. With each request limited to a conservative input reservation of 24,000 and combined thinking/output of 2,000, the estimated bound is:

`3 × ((24,000 × $0.75 + 2,000 × $3.75) / 1,000,000) = $0.0765`.

The [thinking guide](https://ai.google.dev/gemini-api/docs/thinking) states that the output cap includes thinking. Use low thinking, not unsupported minimal; a truncated response is a paid failure and must stop the run. The measured offline inputs were 6,893 / 17,172 / 16,986 conservative reservation tokens; use the larger configured bound for authorization. Tax or changed pricing is not covered by that estimate. Recheck prices immediately before a newly authorized run; stop if these assumptions no longer hold.

Required technical procedure before sending that future run:

1. Obtain explicit new authorization for these three calls/$0.08; the earlier two-call authorization remains exhausted. Do not rerun `browser_studio_live_ai.cjs` as-is: it still represents the old two-call/$0.02 test and does not cover call 3.
2. Record an immutable run ID, exact UTC date, approved settings and the historical ledger path/hash. Create a **new additive persistent run ledger** linked to the historical ledger; retain both. Reuse that run's database and synthetic user on restart, never recreate it to replenish allowance. Abort at UTC date rollover so the daily guard cannot silently refresh the same authorization.
3. Configure only that isolated acceptance service with `daily_calls=3`, `daily_usd=.08`, `daily_tokens=78000`, `max_input_tokens=24000`, `max_output_tokens=2000`, `max_attempts=1`, rates `.75/3.75`, `reasoning_enabled=False`. Keep the real application settings unchanged. Preserve a private persistent monitor DB for this run, rather than the temporary test monitor.
4. Before each send, require the approved run ID/date/model/endpoint; verify the input bound and persisted call/cost budget. AIService atomically reserves a call and conservative cost before transport; the corrected SDK transport makes one attempt. Preserve uncertain reservations after errors/timeouts and never reset them. Stop immediately on application budget/circuit rejection.
5. Enable the appended synthetic rejection capture before any wire request; persist request/schema hashes and limits for successes too. Capture safe application incident ID and usage plus remote structured diagnostic on failure. A timeout has no Google error body: record that absence instead of inventing a code. Save existing responses/proposals for replay of local approval/persistence/reversion checks.
6. On any HTTP error, timeout, non-completed interaction, missing usage, invalid JSON/schema, unexpected operation, missing required action, failed evidence guard, or persistence/reversion mismatch: save the sanitized evidence and stop. No automatic retry or debugging generation, no fourth call, no alternative model/endpoint trial. Additional diagnosis/authorization would be a new decision.

This is an estimated application budget with real token/call controls, **not a provider-enforced dollar spending cap or a guarantee about invoices**. The future harness configuration and its authorization are still pending. No higher cap, new live ledger or additional generation was activated in this assignment.

## Remaining uncertainty

The original rejected field/provider reason remains unknown. Existing project-side request/error logs, if retained and available without generation, could supply the missing Google symbolic code and field violation now. Otherwise the next explicitly authorized attempt must capture those details before any further retry is considered. Offline success, a deprecated parameter removal and an HTTP 200 model listing cannot close that evidence gap.
