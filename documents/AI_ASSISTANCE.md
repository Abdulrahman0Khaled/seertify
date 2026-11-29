# AI assistance architecture

`ai_service.py` adds server-side OpenRouter assistance using
`deepseek/deepseek-v4.1-flash`. Configure `OPENROUTER_API_KEY` in the server's
environment or private `.env` file. The key is never returned by the status API,
stored in SQLite, or included in model messages. No paid API calls were needed
to develop or test this integration.

The client supports nine bounded tasks. CV work, comparison and search refinement
run only through explicit user actions; they never add paid calls to opening a
job, saving a bookmark, exporting a draft or rendering a search result.

| Task | Purpose | Maximum output tokens | Reasoning |
| --- | --- | ---: | --- |
| `search_plan` | Up to four related job titles and skill keywords from confirmed profile evidence and observed preferences | 650 | Disabled |
| `evaluate` | Assess one to six shortlisted jobs, with language, eligibility and location gates | 3,200 | Low, when enabled |
| `cover_letter` | Draft a targeted letter using existing achievements | 1,800 | Disabled |
| `interview` | Produce likely questions, evidence-backed STAR outlines and a preparation plan | 2,800 | Low, when enabled |
| `career_insight` | Suggest related roles, practical next steps and skill gaps | 1,600 | Low, when enabled |
| `review_cv` | Review clarity, factual gaps and honest keyword coverage against an optional target job | 1,800 | Low, when enabled |
| `tailor_cv` | Generate a source-backed CV draft from existing CV/profile facts, optionally targeted to a job | 2,800 | Disabled |
| `compare_jobs` | Compare two to four selected jobs, including gates, priorities, tradeoffs and unresolved questions in one call | 3,200 | Low, when enabled |
| `refine_search` | Turn natural-language intent into at most four titles and eight keywords while retaining search filters | 700 | Disabled |

`AI_MAX_OUTPUT_TOKENS` can reduce these ceilings. The request's `max_tokens`
also bounds billed reasoning tokens. Low reasoning is a provider-controlled
allocation, not a guarantee of a particular number of reasoning tokens.
Reasoning is excluded from task responses and never stored in result caches.
`BoundedConversation` is an internal helper for future multi-turn workflows;
it preserves entire `reasoning_details` arrays without editing or truncating
their blocks, and rejects oversized turns.

Reusable methodology is read from selected sections of the canonical
`.claude/skills/job-application-assistant/` files at request time. Changes to
these instructions invalidate cache keys. Personalized setup entries and
candidate templates are omitted, and `CLAUDE.md` is never sent to OpenRouter.
Each request obtains actual candidate evidence from the authenticated user's
profile and relevant CV sections. Names, contact fields, links and common
secret patterns are redacted. Posting text and behavior are explicitly treated
as untrusted data; the model has no tools or submission authority.

Structured responses use `json_schema` with `require_parameters: true` and
independent local validation. Operators may explicitly select
`AI_STRUCTURED_MODE=json_object` for another compatible endpoint; local schema
validation still applies. There is no automatic retry or switch to a more
expensive model after an unsupported endpoint, timeout or invalid answer.
Hard gate failures remove scores. Unknown dimensions remain unknown rather
than being assigned invented values; weighted overall scores use the canonical
30/25/15/30 weights only when all four dimensions are available. Generated
letters remain editable drafts requiring human factual review.

CV assistance uses a registry of at most forty factual excerpts, each with a
stable `ev-…` identifier, a section and text. Supported source sections are
summary, skills, experience, education, projects, certifications, achievements
and languages. Declared profile languages and reported professional experience
years can also become cited sources when using the service without a CV. Sources
come from the authenticated user's CV and confirmed profile, never the
repository owner's personalized templates or a generated cover letter. If no
original CV exists, confirmed profile facts can support a new CV outline. No
source facts means the task asks for profile/CV information before any API call.

Draft responses contain a headline, a summary with source identifiers, existing
profile skills, and sections whose individual items cite their evidence. Local
validation rejects unknown/duplicate citations, unconfirmed skills, unsupported
numbers/dates and recognizable credential or employer additions. It preserves
in-progress qualification status and declared language levels: CEFR, fluent or
native claims must be supported by the cited evidence for that same language.
It blocks tailoring when a supplied job
assessment already has a failed hard gate. Review responses contain strengths,
issues with source references, missing information and keyword coverage. A
keyword cannot be marked covered without appearing in the candidate evidence,
or marked missing when that exact term is already present. Exact phrase
boundaries distinguish Java from JavaScript and Go from Django. Caller-provided
excerpt truncation flags remain visible even if the excerpt is within the
service's character cap. There is no generic
keyword-coverage score when no target job was supplied.

Citation and lexical checks provide traceability, not proof of every semantic
claim. Users must still review factual wording, translated credentials and
dates before applying. Drafts remain separate from the original CV; a text
draft does not claim compiled PDF layout or verified ATS extraction. PDF
generation continues to require the canonical compile/visual/text checks.

For these workflows, the service fits context using conservative UTF-8 byte
accounting before reserving budget. CV facts represented by evidence are not
duplicated in the profile message. If needed, it retains relevant excerpts
while preserving section coverage, fairly shortens all comparison postings,
and marks omitted/shortened evidence in cautions and `evidence_omitted`. The
remaining identifiers never change. Unseen or omitted text is treated as
unknown rather than evidence that a qualification is missing.

Comparison reuses canonical evaluation dimensions and local weighted scores
without a second evaluation call. It validates all current job identifiers,
preserves existing failed gates, and removes blocked jobs from the suggested
order. Missing dimensions retain null scores; explicit user priorities guide
tradeoff explanations while behavioral history remains a weak preference
signal. Search refinement returns role/keyword suggestions for the user to
apply; the caller keeps location and work-mode filters. Industry English
titles can express Arabic intent without changing those constraints.

Each authenticated user's private workspace contains `ai.sqlite3`. Its cache
and accounting records are also explicitly scoped by user ID. Cache identity
includes sanitized profile and job evidence, behavior, language, task, model,
canonical prompt content and configuration. Results expire after 24 hours by
default. No prompts, raw CV text, keys or reasoning are stored. The file's
permissions are restricted to its owner. Forgetting behavioral history deletes
that user's generated cache and prevents old in-flight completions from
repopulating it; billing accounting is retained.

Before each request, a SQLite transaction reserves the conservative maximum
token and dollar allowance and claims a request lock. Concurrent identical
requests cannot be billed twice, and concurrent distinct requests cannot race
past the daily budget. Valid reported token/cost usage settles the reservation.
Timeouts, missing usage, accounting failures and process crashes fail closed:
uncertain reservations remain charged for the UTC day because a remote request
may have been processed even when no answer arrived. Cache hits do not consume
additional quota. The defaults are $0.10, 200,000 tokens and 60 calls per user per
UTC day; budgets and current usage are available from `/api/ai/status`.

OpenRouter routing prefers price, requires supported parameters, rejects
provider data collection by default, and enforces ceilings of $0.50 per million
input tokens and $1.50 per million output tokens with no per-request fee.
These are operator-set price ceilings, not a promise about current model rates.
Missing keys, exhausted budgets and network/provider failures return a safe
failure envelope so the application can continue with its local tools.

The meaningful mocked tests in `tests/test_ai_service.py` cover transport
authentication, schema validation, private caches, configuration invalidation,
accounting failures, concurrent deduplication, budget races, gate enforcement,
contact/secret filtering and intact reasoning-context preservation.
`tests/test_ai_workflows.py` adds grounded CV drafts and reviews, unsupported
facts and credentials, in-progress qualifications, batch comparison identity
and gate enforcement, filter-preserving refinement, large Arabic context
fitting, and exclusion of owner-specific CV templates. All use mocked provider
responses and incur no API charge.

References: [OpenRouter reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens),
[structured output](https://openrouter.ai/docs/guides/features/structured-outputs),
[provider routing and price limits](https://openrouter.ai/docs/guides/routing/provider-selection),
[current model listing](https://openrouter.ai/deepseek/deepseek-v4.1-flash).
