# Version and variant comparison

**COMPLETE AND VERIFIED within the explicitly supported restoration scope.**

`studio_comparison.py` compares stable element/section IDs and individual canonical paths. The user-facing comparison dialog selects owned resumes and every retained version up to the existing 2,000-version quota. It supports historical versions, master/variant, variant/variant and an ephemeral current pending-operation view. The comparison endpoint never writes.

Differences include text, inline formatting, added/deleted sections/elements, reading/section order, visibility, element styles, URLs, page breaks, template, global design tokens/layout, paper geometry and canonical fields. Geometry is displayed as data, not a pixel-overlay fidelity claim.

Supported selective restore: text with its inline representation, individual style properties, element/section visibility and explicit breaks. The UI requires confirmation, names the target and changes only that target. Ownership is checked for both snapshots. A transaction checks current version plus the expected target property; a later conflicting edit returns 409, while unrelated edits survive. Structural/order/global/derived geometry changes are labelled review-only and can use full version restore. No unsupported difference is silently omitted.

Backend regressions cover historical comparison, independent style restoration, stale-property conflict, ownership denial and read-only pending-operation comparison. The actual Flask browser journey compares versions and two variants, restores a property through the UI and verifies the master remains unchanged. The measured history run creates 120 saved edits and compares the oldest/latest snapshots.

Reproduce: `python -m unittest tests.test_studio_closure -q` using the studio environment; `node tests/browser_studio_closure.cjs`; `python -m tests.verify_studio_reliability`. Exact artifacts: `closure-final-targeted.log`, `closure-browser/report.json`, `closure-reliability.json`.
