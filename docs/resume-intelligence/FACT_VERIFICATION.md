# Fact verification

Every imported or generated material statement must remain reviewable against source evidence. A claim with no supporting evidence is a question or suggestion, never a resume fact.

Required invariants:

- Preserve employer names, titles, dates, credentials, contact data, and numeric quantities unless the user edits them.
- Do not convert duties into measured outcomes without evidence.
- Compare proposed text against the selected source field and list changed claims.
- Keep source text and source file unchanged; record extraction location where available.
- Mark imported fields `extracted_unconfirmed`; user review must explicitly change the status.
- Reject malformed evidence links and unknown evidence IDs.
- Do not treat lexical overlap or model confidence alone as entailment.

Acceptance corpus must be synthetic and bilingual, with adversarial changes to amounts (`$500K`, `3x`, `25%`), dates, company/title names, credentials, negation and translated wording. Report precision/recall only after human adjudication; no current accuracy percentage is claimed.

## Implemented gates

Extraction and factual review are distinct stages. `resume_quality.py` checks
per-page readability before mapping; suspect PDF pages receive a local layout
fallback, then optional external OCR. An OCR response containing corrupt glyph
markers or other detected readability failures is rejected. A readable result
still has `requires_user_review:true` and `completeness_verified:false`.

The complete transcript and its SHA-256 are persisted independently of editable
canonical fields in `resume_sources.extraction`. Source text is unchanged by
field edits and is checked for integrity before serving source-backed review.
Old imports without stored transcripts are not retroactively backfilled or
represented as source-aligned. No database schema migration is needed.

`resume_fact_guard.review_professional_facts` reports current evidence,
normalized literal source alignment, conflicts, identity/employer/title,
education, certificate and date issues. It never sets factual truth to verified.
`user_confirmed` means the user confirmed the current value; `source_supported`
means only that the value appears literally in the source. Names inside longer
words are not matches. Field/issue display limits have explicit truncation
counts. A separate full canonical-limit scan gates confirmation regardless of
those display limits. Invalid/reversed dates and conflicting evidence return
`FACT_REVIEW_REQUIRED` before creating a new revision; users can correct fields
or confirm unaffected fields explicitly.

AI can propose a summary or a single permitted narrative field. Identity,
employers, titles, dates and credential fields remain outside that write surface.
Both proposal creation and acceptance (including user-edited proposal text)
compare the proposed wording with the original passage and protected structured
facts. The comparison exposes added/removed/changed numeric facts, units and
nearby metric context, dates, qualifications, credential-in-progress status,
negation, protected names and unsupported seniority/proficiency markers. Other
existing technology, leadership and outcome-escalation screens still apply.
Rejected proposals leave the resume revision unchanged.

These deterministic screens are deliberately conservative and may reject a
legitimate paraphrase. They do not prove semantic equivalence, detect every
possible fabricated claim, or verify employment or certificates against issuers.
Every accepted proposal still requires human review, and imported facts stay
unconfirmed until explicit user confirmation. Live OCR accuracy and a
human-adjudicated unsupported-claim corpus remain release work.
