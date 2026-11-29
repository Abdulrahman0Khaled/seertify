# Database and migrations

Resume records belong in a per-user `resume_studio.sqlite3` under that user's workspace. The database contains resume data and version snapshots only. It must not contain a second jobs table or shadow copy of the job archive.

Migration contract:

- Numbered, idempotent schema migrations with a recorded schema version.
- SQLite transactions for schema and revision writes.
- Store permissions restrictive to the owning account; no paths derived from untrusted IDs.
- Immutable revision snapshots; expected revision prevents lost updates.
- Foreign-key or application-level ownership checks on every operation.
- Backup/recovery behavior tested using temporary databases.
- Existing profile, CV library, CV drafts, tracker and job databases remain untouched by resume migrations.

Current implementation records schema version 2 with `PRAGMA user_version`. Migration 1 creates the private resume/source/version/export/suggestion schema and adds source extraction metadata to the synthetic legacy source table. Migration 2 adds the per-user idempotency-key table with a cascading owner-scoped resume reference. The migration test uses temporary databases and checks repeatability/version metadata; no user database was migrated. Application deletion removes a selected resume and its source, version, export and suggestion rows. Tailored resumes are independent records and survive parent deletion. A tracker entry is a non-content pointer and is not removed with the resume. Backup expiry, log retention and physical-erasure behavior remain operational policy decisions.
