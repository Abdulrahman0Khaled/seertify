# Intelligence and discovery findings

Verified from source and isolated fixtures on 2026-10-15. This review covered
`ai_service.py`, `search_sources.py`, `market_insights.py`, `personalization.py`,
the web matching/search integration, the installed portal output contracts, and
the canonical evaluation methodology. No paid model request, live portal search,
candidate record inspection, or production deployment was performed.

## Capabilities worth preserving

| Capability | Evidence and practical boundary |
| --- | --- |
| Six portal adapters | `search_sources.build_commands` uses each CLI's actual keyword/pagination options. Search is parallel, with four global workers, a 24-slot capacity limit, 22-second subprocess timeouts, a five-minute public-results cache, and partial failure responses. A local HTTP fixture exercises the real Freehire CLI. This does not establish live portal availability. |
| Private preference memory | `PreferenceStore` separates interest signals from qualifications, bounds events to 300/90 days, permits disable/reset, and stores bookmarks per user. Explicit target roles precede inferred interests. |
| Grounded AI workflows | `AIService` supports search planning/refinement, evaluation, comparison, cover letters, interview preparation, career insights, CV review, and CV tailoring. It reads canonical rules at request time, validates structured output, verifies result identifiers, strips contact/secret fields, and provides safe fallback envelopes. |
| Bounded AI spending | `_claim` uses transactional reservations before requests; failed/unknown usage stays charged conservatively. Per-user cache, in-flight deduplication, daily budgets and no-key fallback have regression coverage. |
| CV evidence controls | Draft items cite stable source IDs; validators reject unknown citations, unconfirmed skills, unsupported numbers, some credentials, employer claims and language levels. Human factual review remains necessary: these checks do not prove semantic entailment for every sentence. |
| Public market sample | `MarketCorpus` stores allowlisted public fields with URL/source aliases, conservative duplicate merging, posting/retrieval timestamps and source-backed skill/certification examples. Reports explicitly describe a retrieved sample, not the overall market. |

## Fixes implemented during this review

1. **Unknown is no longer a fabricated dimension.** `evaluate_job_match` now
   returns null for unsupported dimensions, always treats local behavioral fit
   as unknown, labels local totals as heuristic ranking, and explains missing
   evidence. Entirely absent candidate/posting evidence produces `Needs review`
   and a null total. Numeric ordering for otherwise populated local results is
   retained for compatibility and still uses legacy assumptions; it is not a
   calibrated suitability measure or hiring probability.
2. **AI uncertainty survives the API.** `_evaluate_for_user` preserves null AI
   dimensions and null totals rather than substituting local estimates. It
   returns `score_source=insufficient_evidence` and `Needs review` when the
   evidence cannot support the complete assessment.
3. **Prior hard failures survive every AI evaluation entry point.**
   `AIService._postprocess` now preserves supplied FAIL gates for both evaluation
   and comparison, clears blocked scores, caps incomplete/truncated-evidence
   confidence at low, and retains caller truncation flags. The prompt/cache
   version changes so previous cached assessments cannot bypass this behavior.
4. **Source publication dates survive ingestion.** All installed portal CLIs
   normalize publication dates to `date`, which `MarketCorpus.record_jobs`
   previously ignored. It now accepts that contract and existing aliases.
   Recently retrieved old postings are excluded from the selected publication
   window. Normal future retrieval backfills previously unknown dates; no stored
   data was migrated or historical date guessed.
5. **Regression test corpus isolation.** The web intelligence suite now points
   `MARKET_DB` to its temporary directory. Suite-level environment isolation is
   also required before importing the web application to protect runtime auth
   state and other tests' shared-corpus writes.

## Remaining problems and opportunities

| Priority | Verified gap | Smallest useful next step and validation |
| --- | --- | --- |
| P1 | Local technical matching treats all detected skills alike; it does not separate essential requirements, preferred skills or negated mentions. Experience is inferred from title and years, not demonstrated functions. | Build a requirement/evidence ledger with quoted source spans and explicit unknowns. Evaluate on a labeled English/Arabic fixture set before changing ranking weights. |
| P1 | Local ranking still assigns defaults internally, lacks outcome calibration, and is oriented toward technology keywords. Target goals and transferable work are not represented reliably. | Keep the heuristic disclosure; collect voluntary relevance judgments with explicit role/market cohorts. Evaluate precision of a shortlist and the rate of unsupported conclusions before introducing semantic ranking. |
| P1 | `MarketCorpus` retains the longest observed description and unions skills when a job is refreshed. Removed requirements can therefore survive later updates. | Distinguish search snippets from full source versions, preserve provenance, and compare revisions rather than assuming longer means newer. Test removed qualifications and stale full-text updates. |
| P1 | `_context_status` applies negation to an entire clause. A sentence such as “Python required but AWS not required” can misclassify both mentions as not required. | Use bounded requirement clauses or conservatively mark ambiguous shared clauses unspecified; test mixed requirements and negation in both interface languages. |
| P1 | Cross-portal fuzzy merging uses company, location and title similarity; it cannot prove that near-identical openings are the same requisition. | Keep source IDs visible and audit false merges on labeled duplicate pairs. Prefer verified employer requisition identifiers when available. |
| P1 | Every CLI has a subprocess timeout, but queued combinations have no overall HTTP-request deadline. Sixteen searches can take several worker waves. Market ingestion also occurs synchronously. | Measure source/queue/ingestion durations, then use a request deadline or incremental retrieval if measured latency warrants it. Preserve partial results. |
| P2 | Dismissals are remembered as a set across retained events. A later save does not undo a dismissal; correction currently requires broad history reset or expiry. | Add per-opportunity undo and an inspectable preference history; retain explicit preferences over inferred interests. Test save-after-dismiss and user deletion. |
| P2 | CV evidence IDs and deterministic validators do not guarantee every rewritten claim is entailed by its cited text. | Show source-to-draft claim diffs and require user review; create adversarial unsupported-claim fixtures before expanding automation. |
| P2 | Source excerpt/full-text provenance and retrieval freshness are not uniformly carried across search, detail, bookmarks and evaluation. | An opportunity evidence panel should distinguish source facts, missing data and interpretations and survive each transition without claiming current availability. |

The product already has substantive AI and workflow infrastructure. The strongest
direction is to connect source facts, candidate evidence, uncertainty and the next
useful action. A second chatbot or a replacement search architecture would
duplicate working capability without resolving these gaps.

## Validation actually executed

An isolated run of eight suites passed **123 tests**: `test_ai_service`,
`test_ai_workflows`, `test_web_ai_workflows`, `test_web_intelligence`,
`test_market_insights`, `test_web_cv_market_endpoints`,
`test_user_isolation_and_cv`, and `test_search_source_integration`.
The run set temporary `MARKET_DB` and `AUTH_STATE_DIR` paths and disabled the
provider key before imports. Tests use mocked model responses; the portal
integration test uses a local HTTP fixture. No live AI quality, real hiring
outcomes, production latency, or live source reliability was measured.
