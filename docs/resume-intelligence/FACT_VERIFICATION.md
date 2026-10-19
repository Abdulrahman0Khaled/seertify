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
