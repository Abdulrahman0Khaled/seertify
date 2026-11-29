# Visual Resume Studio backend

## Implemented and exercised

`studio_model.py` defines a strict, versioned visual document schema and an allowlisted
command interpreter. `studio_store.py` stores user-scoped snapshots, versions,
private templates and pending proposals in the existing private SQLite database.
`studio_agent.py` uses deterministic local commands for unambiguous design requests
and the existing budgeted/cached AI service for structured planning.
`studio_routes.py` exposes authenticated endpoints; source import/export are in
`studio_io_routes.py` and `studio_documents.py`.

A visual document has `document_id`, integer `version_id`, `language`, `pages`,
`sections`, `elements`, `content`, `styles`, `layout`, `source_references`,
`template_id`, `agent_operations`, `warnings`, and `schema_version`.

`content` uses the existing canonical `ResumeDocument` career schema. Every
professional text block carries a stable `field_path` into it; immutable source
references independently preserve extraction text and coordinates. Element IDs
survive text edits, moves and resizing. Position/size lives in `element.layout`;
font, color, direction and paragraph spacing live in `element.style`.

Tiptap rich-text JSON supports bounded paragraphs, headings, lists, text and
allowlisted marks. Executable nodes/attributes, arbitrary HTML, remote images,
unsafe links/CSS and unknown fields are rejected. Embedded PNG/JPEG/WebP data is
bounded. These constraints are checked again at the persistence boundary.

## Transactions and ownership

Every persisted row is scoped by the server-authenticated user ID. Canonical
resume existence/ownership is checked before visual access, including proposals,
history, templates saved from a document, and restores. Existing canonical deletion
also removes related visual rows.

A command batch is validated in memory before writing. `BEGIN IMMEDIATE`, an
expected integer `version_id`, and canonical revision tracking prevent partial
updates and concurrent overwrites. Changed career fields are written to canonical
`resumes` and `resume_versions` in the same transaction as the visual snapshot.
Manual inserted text becomes user-supplied canonical custom-section content.

Edits made through the structured editor produce `409 CANONICAL_VERSION_CONFLICT`
with `current_version`. Explicit `/sync` rebuilds from the latest career data;
older visual layouts remain recoverable from history. This operation deliberately
reflows the latest source rather than attempting an ambiguous three-way layout
merge.

Proposals do not change the document or template library until acceptance. Reject
preserves the document. Applying a proposal checks its base version again. Restore
creates a new revision rather than erasing history. Undo restores the preceding
snapshot; the browser tracks redo targets using the restore API.

## APIs

All routes require the existing login/session mechanism and reject cross-origin
mutations. Responses are private and uncached.

| Route | Input / result |
| --- | --- |
| `GET /api/studio/resumes/<id>` | Lazily reconstruct; return bare visual document |
| `PATCH /api/studio/resumes/<id>` | `{version_id, operations}`; return committed document |
| `POST .../title` | `{version_id,title}`; rename and return new visual version |
| `POST .../verify` | `{version_id,confirmed:true,field_paths?}`; review facts without changing layout |
| `POST .../preview` | `{version_id,operations}`; pending proposal and comparison |
| `POST .../agent` | `{version_id,instruction,selection?,job?}`; proposal or analysis |
| `POST .../proposals/<proposal_id>/apply` | `{version_id}`; committed document |
| `POST .../proposals/<proposal_id>/reject` | Reject pending proposal |
| `GET .../versions` | Latest 100 version descriptors |
| `POST .../restore` | `{version_id,restore_version}`; new snapshot |
| `POST .../undo` | `{version_id}`; restore previous snapshot |
| `POST .../sync` | `{version_id}`; explicit canonical refresh |
| `POST .../inspect` | Inspect document/layout/element/selection or analyze/compare |
| `GET /api/studio/templates` | Built-in and user's private templates |
| `POST /api/studio/templates` | `{name,document_id}` or `{template:<safe schema>}` |
| `GET /api/studio/capabilities` | Schema version, command names and modes |

`selection` is `{element_id,start,end,text?}`. Offsets count Unicode codepoints,
not browser UTF-16 code units. Bounds and optional exact selected text are
validated before planning. Selected context-menu requests permit exactly one
`replace_text` operation on the selected range.

## Editor / agent tools

Read tools: `inspect_document`, `inspect_layout`, `get_element`,
`get_selected_text`, `analyze_resume`, and `compare_job`.

Mutation tools: `replace_text`, `insert_text`, `add_element`, `delete_element`,
`add_section`, `delete_section`, `move_element`, `resize_element`,
`set_element_style`, `set_columns`, `reorder_sections`, `apply_template`,
`create_template`, `add_page`, `delete_page`, `set_mode`, `set_layout`, and
`fit_pages`. Preview/apply/undo/export are explicit routes, never arbitrary code
execution.

`fit_pages` estimates readable flow, compacts spacing, preserves all content,
keeps body text at least 11 px, and removes only unused pages. If the target cannot
be reached, it returns an explicit warning and retains every experience. An
oversized paragraph is reported for manual splitting rather than silently
truncated.

Natural-language template creation returns a validated layout/style schema and
may apply it in the same reviewed batch. The template becomes reusable only after
acceptance. Professional text is stripped from reusable scaffolds; semantic field bindings retain styles and positions when the design is reused with another resume. Unbound blocks become empty placeholders. Free-design scaffolds keep their saved geometry. AI-generated
templates cannot contain document text or executable HTML/JavaScript.

## AI / privacy and fact checks

The new `studio_agent` structured-output task uses the existing AIService transport,
provider configuration, budgets, pricing ceilings, cache, monitoring and canonical
writing methodology. Its JSON schema uses the existing validator's supported
nullable `type` lists; nullable values are removed before command validation.

Only the authenticated editor instruction is an instruction. Imported document
text, source references and job descriptions remain untrusted data. The model has
no code/file/network tools. It receives bounded text, stable IDs and layout/style
state, never source bytes through the text planner. Context is limited to 120
blocks / 24,000 text characters; the existing AI input budget adds a stricter final
limit. Large documents require a selected paragraph or section.

Unconfirmed imported career text must be reviewed before AI rewriting. The visual `/verify` action uses the existing professional fact blockers, requires explicit confirmation, and preserves the current design. This check
exists both before calling the model and at the command execution boundary.
Rewrites pass the existing conservative facts screen for numbers, dates,
certificates, skills, employers, qualifications and ownership escalation. It is a
screen, not proof of semantic equivalence; every AI edit still requires review.
AI may create empty standard sections but cannot insert fabricated career text or
hide claims in new section headings.

Local parsing accepts only fully recognized affirmative presentation clauses.
Negated requests or mixed requests with unknown clauses go to the structured
planner instead of partially executing a guessed interpretation. Local advice and
known layout commands cost no model tokens. No credentials or professional text
are included in technical operation logs; private snapshots contain the intended
resume content.

## Verification and limits

`python3 -m unittest tests.test_studio_editor -v` exercises 23 backend/API scenarios:
selected edits, canonical synchronization, stale writes, atomic rollback,
preview/reject/accept, undo/restore, page moves, private templates and user
isolation, safe markup/styles, word marks, manual additions, fact invention,
canonical conflicts, deterministic multi-step planning, selection scoping,
nullable schema compatibility, reviewed template generation, and feasible /
infeasible readable page fitting, reusable semantic template positions, physical column movement, and visual fact confirmation without layout loss.

Source/PDF/image/DOCX and export verification are covered separately by
`tests/test_studio_documents.py` and `tests/verify_visual_documents.py`.
Independent live probes by the root integration task succeeded for native Gemini synthetic-PDF OCR and a guarded DeepSeek selected rewrite. Exact model IDs, usage, costs and results are recorded in `LIVE_PROVIDER_PROBE.json`; broader provider reliability and model-catalog availability remain separate operational checks.

Flow geometry estimates character/font dimensions; it is not a browser shaping
engine. PDF pagination and Arabic shaping must be checked in the export/browser
verification. Exact PDF typography reconstruction and free-layout DOCX equivalence
are not guaranteed. An oversized individual paragraph is flagged rather than
split automatically, because splitting would require a versioned multi-element
range mapping. Translated independent resume creation is not a dedicated agent
tool yet; users can duplicate a resume and request reviewed translations. Protected
entity checks can conservatively reject valid translations of job titles or
credentials. AI-generated template support is currently layout/typography data,
not arbitrary generated decorative illustrations.

Storage quotas bound abuse: 100 private templates, 100 pending proposals, 2,000
visual versions per user, at most 50 pages, 1,500 elements and 100 commands per
batch. Document JSON uses the existing 2 MB serialized storage bound.
