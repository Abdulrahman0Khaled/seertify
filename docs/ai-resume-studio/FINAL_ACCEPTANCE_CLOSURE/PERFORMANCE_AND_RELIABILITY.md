# Performance and reliability

**COMPLETE AND VERIFIED for the measured single-host synthetic scope.** This is not a production capacity claim.

`tests.verify_studio_reliability` records its CPU/architecture/Python/OS, elapsed times and all concurrent HTTP statuses in `closure-reliability.json`. It uses actual SQLite stores and Flask routes with a synthetic authenticated owner, without external AI or production data.

Coverage: 35 experience entries / 156 elements / six pages; large DOCX import with immutable source bytes and retained last-entry text; 120 saved edits and full history access; oldest/latest comparison; 16 simultaneous writes to the same version; PDF export while a later version commits; eight repeated structured local-agent proposals/applications preserving canonical facts.

Exactly one concurrent write must commit and 15 must return 409. The export consumes an immutable version snapshot, so a concurrent write cannot mix content/design versions. The browser suite additionally exercises interrupted autosave, reload, unavailable-provider handling and real browser-process restart with explicit recovery.

Recovery records use per-user/resume/tab localStorage keys, remain bounded, surface quota failures and are removed after confirmed save/recovery. Stale recovery never overwrites a newer saved version; a backup can be downloaded. Multiple tabs retain separate records. Storage disabled by browser policy remains a surfaced environment limitation.

Do not run all render-heavy suites concurrently on this one-CPU environment. Earlier concurrent rendering timeouts are preserved in prior reports. No render timeouts were hidden by increasing the application's worker limits. Only observed issues were changed: lazy template previews from earlier work, full retained-history access and persistent recovery in closure.

Measurements below are generated from the final run; inspect JSON for individual request latency.

| Measurement | Observed |
|---|---|
| Environment | aarch64; 1 CPU; Python 3.12.3 |
| Initial document | 0.034 s; 156 elements; 6 pages |
| 120 edits | median 0.059 s; p95 0.093 s |
| Historical comparison | 0.010 s |
| Export during write | 1.801 s; consistent snapshot |
| Large DOCX import | 1.082 s; 3960 characters; final entry retained |
