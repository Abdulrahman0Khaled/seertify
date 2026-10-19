# Security and privacy

Resume content includes personal data. The technical design uses server-derived identity, private per-user storage, owner checks, bounded uploads, temporary-file cleanup, no full-content logs, and no public export URLs. Apply output escaping in the editor; treat source resumes and job descriptions as untrusted data. Defend against traversal, malformed ZIP/XML, decompression bombs, parser timeouts, SSRF through conversion, cross-tenant caches, and prompt injection.

Optional external OCR sends selected sanitized PDF pages, including their visible
personal data, to the platform's active configured provider only after a choice
on that upload. Local imports/exports do not call AI. Provider and resume HTTP
telemetry omit document/response bodies. OCR results remain unconfirmed and use
a private per-user result cache; deleting their resume clears matching source
entries, and failed post-OCR mapping/storage discards orphan cache results.
Cache TTL limits reuse and expired entries are purged during later cache
activity; it is not a physical-erasure deadline. Gemini uses `store:false` and
OpenRouter uses native PDF parsing with data collection denied; these controls
do not imply zero provider retention. Processor locations/terms and transfers
must be assessed for the chosen account. See the detailed
[external processing contract](EXTERNAL_PROCESSING.md).

Retention behavior in the current store: resumes, their source files, version snapshots, exports, and suggestions remain until the owner deletes that resume. Deleting a resume removes its associated sources, versions, exports, and suggestions. A tailored resume is a separate record, so deleting its parent does not delete the tailored copy. The existing job tracker keeps a pointer such as `resume:<id>:r<revision>:<export-id>`; it does not copy resume text, and the pointer remains if the resume is deleted. Backup lifetime, log retention, physical erasure guarantees, and a production purge schedule have not been specified and need an operator/controller policy before deployment.

Saudi context: SDAIA's official PDPL material defines personal data broadly and describes controller/processor roles, data-subject rights, minimization, implementing rules and cross-border transfer requirements. Resume data may fall within this scope. This is a technical issue list, not a legal determination that this product is compliant. Before release, the controller must assess purposes and lawful basis, notices/rights, retention/deletion, processors, transfer locations, breach handling, and any required impact assessment with qualified counsel. Sources: [PDPL](https://dgp.sdaia.gov.sa/wps/portal/pdp/knowledgecenter/details/PDPL/%21ut/p/z0/04_Sj9CPykssy0xPLMnMz0vMAfIjo8ziPR1dzTwMgw2MDMOcTA3MjH39TE29jY0MQsz1g1Pz9L30o_ArAppiVOTr7JuuH1WQWJKhm5mXlq8fEeAS4KNfkO0eDgDZXeBe/), [Implementing Regulation](https://dgp.sdaia.gov.sa/wps/portal/pdp/knowledgecenter/details/PDPL2/%21ut/p/z0/04_Sj9CPykssy0xPLMnMz0vMAfIjo8ziPR1dzTwMgw2MDMOcTA3MjH39TE29jY0MQsz1g1Pz9L30o_ArAppiVOTr7JuuH1WQWJKhm5mXlq8fEeAS4GOkX5DtHg4A45XaIQ%21%21/), [SDAIA regulations index](https://sdaia.gov.sa/en/SDAIA/about/Pages/RegulationsAndPolicies.aspx).

No legal compliance review or production penetration test has been completed. The application-level delete behavior above is implemented; backup/log retention and physical erasure policy remain open. See [test plan](TEST_PLAN.md) and [implementation tracker](IMPLEMENTATION_TRACKER.md).

New imports persist full extracted text with a checksum in the existing private
source record, separate from editable fields. It is personal data with the
same owner/deletion lifecycle as the source file; source/body telemetry remains
omitted. SHA-256 detects accidental inconsistency and is not authentication
against an attacker who can rewrite both text and checksum in the database.
Literal source alignment and `verified` provenance mean source consistency and
user confirmation respectively, not verification by an employer or certificate
issuer. The readable-source report explicitly leaves real-world truth unknown.
