# Live AI integration

**BLOCKED — mandatory acceptance gate remains open.**

The user renewed authorization for at most two synthetic generation attempts and $0.02 total on 2026-10-21. Both attempts were made through the actual guided UI → Flask → AIService → Gemini SDK → configured model path. No success response was mocked. No real candidate data was used.

## Diagnosis and evidence

- Reproduced an implementation defect offline: `_call_gemini` supplied a bare JSON schema as `response_format`. The documented Interactions format is `{type: "text", mime_type: "application/json", schema: ...}`. Corrected the adapter and added a deterministic transport-contract/accounting test; it failed before the correction and passed afterward. [Google's structured-output contract](https://ai.google.dev/gemini-api/docs/structured-output?lang=web).
- A read-only metadata request returned **HTTP 200** for `models/gemini-3.8-flash`. The configured credential authenticates and the model exists. Metadata does not establish successful generation or compatibility with Interactions.
- Both corrected live extraction attempts returned **HTTP 400**, surfaced as `upstream_bad_request`, wrapped by `BUILDER_AI_UNAVAILABLE`. The captured provider diagnostic for `/v1beta/interactions` is exactly: “Request contains an invalid argument.” No successful structured response reached schema parsing or persistence.
- **The remaining rejection's precise cause is unresolved.** Model existence and authentication have evidence; request/capability compatibility still requires diagnosis. Do not attribute the failure to an outage, billing restriction or bad key without evidence.
- The persistent synthetic ledger retains two reservations totaling **$0.012861** for this run, below $0.02. This is conservative reserved accounting, **not a known billed amount**. Neither rejection supplied token/cost totals. The two-call cap is exhausted. No reset, increased cap, fallback generation or further call was made.

| Acceptance component | Actual result |
|---|---|
| Credential/model metadata connectivity | COMPLETE AND VERIFIED — read-only HTTP 200 |
| Real structured extraction | BLOCKED — HTTP 400 on both attempts |
| Real AI field population/generation | BLOCKED — extraction failed before proposals |
| Real selected paragraph rewrite | COMPLETE BUT NOT VERIFIED — no authorized call remained |
| Real provider structured design plan | COMPLETE BUT NOT VERIFIED — not reached |
| Local structured multi-property edits | COMPLETE AND VERIFIED — real browser previews, apply, undo/redo |
| Approval and property-level reversion | COMPLETE AND VERIFIED locally; live-provider chain NOT VERIFIED |
| Literal extraction / skipped fields / manual-value protection | COMPLETE AND VERIFIED by backend and browser tests; not provider-success evidence |
| Conversation context | Previous answers, current fields and explicit skipped sections are passed; provider follow-up quality NOT VERIFIED |

Artifacts: `.runtime/ai-resume-studio-verification/provider-model-metadata.json`, `provider-rejection.json`, `live-ai-closure-first-attempt.json`, `live-ai-report.json`, `live-ai-closure.log`, `live-ai-closure-second.log`; private ledger `synthetic-live-ai.sqlite3`. Sanitized copies accompany this folder. Previous failure reports remain in `historical/` and `../evidence/`.

Resume only with renewed explicit generation authorization and a bounded budget. Retain this ledger; diagnose the rejected wire request/model-capability combination, then run extraction/population and selected rewrite through review, canonical persistence and reversion. A fallback or doubled transport cannot satisfy this gate.

## Offline investigation addendum — 2026-10-21

**GEMINI HTTP 400 UNRESOLVED — DIAGNOSTIC EVIDENCE REQUIRED**

No additional provider calls were made. The original two failures above remain unchanged. [GEMINI_400_DIAGNOSTICS.md](GEMINI_400_DIAGNOSTICS.md) records the request reconstruction, official contract comparison, corrections, test evidence and exact proposed future acceptance procedure.

Clarifications to the historical wording:

- `upstream_bad_request` is the application's HTTP-status mapping, not Google's original symbolic code. The original capture retained the generic message but discarded Google's code/details and the full request; the precise rejected argument remains unknown.
- The rendered API page omits temperature, but the downloadable OpenAPI and installed SDK still permit it as deprecated. Removing it simplifies the request; this is **not a verified explanation of either 400**. The wrapped reconstructed request passes the documented local profile.
- The $0.012861 historical reservation used configured accounting rates below current direct-Gemini standard prices. It is not a conservative bound at those current prices or an actual billed amount. The historical ledger is byte-for-byte unchanged: two calls, 17,722 tokens, 12,861,000 nanodollars.

Independent adapter defects were reproduced and fixed offline: non-completed interactions could be accepted as JSON success, and google-genai 2.31.0 made an extra 429/503 retry despite `attempts=1`. Installed-SDK HTTP attempt-count tests now confirm one attempt per application reservation. The adapter also pins v1beta, makes storage/background settings explicit, requests supported low thinking for the configured 3.8 Flash model when requested, and preserves structured private rejection diagnostics. Future synthetic capture appends sanitized records instead of overwriting earlier errors.

Validation: **127 affected Python tests passed**, including 15 real-SDK contract tests. Chromium provider-rejection/manual-recovery, the 16-check guided suite, and the closure suite with its WebKit draft check passed. The provider transport is doubled in the new contract/rejection tests; these are **offline evidence only**. No provider-backed extraction, rewrite or structured-design success is claimed.

Proposed next authorization, not requested or activated here: **at most three synthetic generation calls and $0.08 additional estimated cost**, same Gemini model/endpoint/credentials, stop at the first failure. Three calls separately cover extraction, selected rewrite and document-scope structured design; preview/approval/persistence/reversion reuse those responses. Current-price conservative token limits estimate $0.0765 before tax. The diagnostic report specifies persistent run accounting, no hidden retries, date-rollover handling, failure capture and the distinction between application estimates and a provider-enforced spending cap. The old two-call/$0.02 harness must not be rerun as if this new procedure were already authorized.
