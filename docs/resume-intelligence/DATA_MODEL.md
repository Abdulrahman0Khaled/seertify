# Data model

`resume_model.py` defines the current Pydantic v2 model. It follows JSON Resume section names where useful, with platform extensions:

| Field | Purpose |
|---|---|
| `schema_version`, `language`, `career_level` | Version and presentation context. |
| `basics` | Name, label, contact, location, summary, profiles. |
| `work`, `education`, `certificates`, `skills`, `projects`, `languages` | Structured professional history and qualifications. |
| `sections`, `section_order` | User-defined sections and presentation order. |
| `evidence` | Field path, source, source id, original text, status, confidence, location, timestamp. |

Evidence statuses are `verified`, `extracted_unconfirmed`, `user_supplied`, `conflicting`, and `missing`. An extraction confidence is not proof. AI text is a proposal until the user reviews it and every material claim can be traced to evidence. Learning plans and job requirements are not candidate facts.

The canonical resume schema is version `1.0`; database schema migrations are independently versioned (currently version 2). Validation rejects unknown keys and bounds collection/text lengths. Dates remain strings for exchange compatibility. `make_evidence()` creates provenance for populated leaf strings; it is not a truth verifier. Profile and import adapters are covered by mappings/provenance tests, but ambiguous source extraction still requires user review.

JSON Resume remains the interoperability reference, not a guarantee that every extension validates against its external schema. A versioned adapter must preserve unknown standard-compatible data only when validated and must not silently discard extensions.

Source records now retain the complete extracted transcript in
`extraction.text` (maximum 200,000 characters), its `text_sha256`, extraction
quality diagnostics and the initial fact-review report. These are independent
of the editable canonical document. The store calculates a fresh `fact_review`
for reads and analysis; it does not reuse stale import review after edits.
Integrity checks reject modified transcripts before source-backed review. The
existing version-2 source metadata column is reused, so no schema migration is
required. Older records may lack a transcript. The derived review report is API
metadata, not an additional canonical resume field.
