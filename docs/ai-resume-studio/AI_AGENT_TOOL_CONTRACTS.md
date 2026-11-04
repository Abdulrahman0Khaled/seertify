# Agent tool contracts

Existing allowed operations are enumerated by `studio_model.TOOL_FIELDS`, applied transactionally by `apply_operations` and validated again before persistence. The planner schema in `studio_agent.py` limits provider arguments. Unknown tools/keys, invalid styles, missing stable IDs and stale versions fail without partial writes.

| Operation | Arguments | Effect / guard |
|---|---|---|
| get structure / selected text / layout | Existing `/inspect` tool plus stable element ID and Unicode character bounds | Private read; mismatched selection rejected. |
| replace_text | element_id, text, optional start/end/rich_text | Synchronizes canonical field. AI requires confirmed/user-supplied evidence and fact validation. |
| set_element_style | element_id, validated style | Reversible per-element style. |
| set_document_theme | tokens and/or style | Validated accent, type and spacing. Heading hierarchy survives body size updates. |
| set_layout / set_columns / set_page_size | validated layout, positive fractions summing to 1, A4 or Letter | Reflow preserves text. |
| reorder_sections / reorder_elements | Full list of unique existing IDs | Explicit logical ordering, no fragile text matching. |
| add_section / delete_section / set_section_visibility | Stable section ID or validated new section; boolean visibility | Content deletion is previewed/confirmed; hiding preserves canonical data. AI cannot invent facts for a new section. |
| apply_template / create_template | Registry ID or validated data-only definition | No uploaded script/HTML execution, no career text copied from a template. |
| fit_pages | page_count 1–10 | Attempts denser readable layout, preserves all text and reports infeasibility. |
| preview/apply/reject | current version, proposal ID | Private stored proposal; accept creates a new version; reject leaves current state intact. |
| revert-change | current version, applied proposal ID, operation index | Reverts one text/style operation only when its target properties have not subsequently changed; preserves unrelated later edits. |
| set_page_break | stable element_id, enabled boolean | Explicit flow break retained during later text edits; free mode uses manual page placement. |
| restore / undo | current version and old version | Creates a fresh snapshot; previous history retained. |
| variant | current version, title, target job | New independently owned resume with parent reference; master unchanged. |
| export | current version and allowed format | Existing private binary response and overflow/text verification. No external publication. |

The UI currently requires acceptance for all agent document proposals, including formatting. Manual edits autosave. Wizard extraction proposals are separate from document editing: they never mutate a draft on the server until the user approves selected fields and the UI saves the new draft. Provider values must be exact spans of the supplied message; unsupported inferred values are discarded. Internal observations/recommendations do not create career evidence.

Keyboard: Enter on a focused block edits it; Shift+F10 focuses paragraph actions. Precise selections keep the existing inline toolbar. Hover actions use the entire paragraph's codepoint range. All paths retain the existing same-origin, private-response and authenticated ownership guards.

Wizard provider records are section-typed and bounded. Every record value must occur literally in the user message; invalid/invented records are omitted. The remaining-completion action proposes what the supplied conversation supports, never fills factual gaps with invented history. New provider-schema live verification remains pending.

Closure additions: `set_element_visibility(element_id, visible)` preserves the canonical field and image bytes. `POST /api/studio/compare` accepts two owned snapshot references (`resume_id`, optional `version_id`, optional validated pending `operations`) and never writes. `POST /api/studio/resumes/<id>/restore-difference` requires current `version_id`, source and expected references, plus a returned change ID. Supported text/inline/style/visibility/break restoration rejects changed target properties with 409. Structural and derived geometry differences are explicitly review-only. Builder extraction accepts validated `skipped_sections`; both literal and provider proposals are filtered, and skipped sections are included in provider context.
