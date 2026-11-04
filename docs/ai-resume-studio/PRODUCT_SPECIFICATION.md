# Product specification

The attached 21-section implementation request is the acceptance authority. This document describes the implemented behavior, not a reduced definition of done.

Entry: `/resume-studio/visual`. New CV opens a choice of guided questions, conversation, existing-file rebuild, professional profile or template. Previously saved drafts are resumable. Eleven stages cover purpose, identity, optional level, work, education, skills, credentials, projects, additional sections/languages, design and review. Back, skip, per-step navigation and save-later are available. Entries are repeatable; section visibility does not delete content. No employment/metrics/credentials are inferred. A finished document requires at least a supplied personal or career detail.

Assistant: literal offline extraction works without credentials. Optional provider extraction locates fields in unlabelled Arabic/English prose through the platform budget service. Both show proposals; manual values are not overwritten without selecting them. Provider-assisted extraction also proposes repeatable career/education/credential/project/language/custom records from literal source spans. A delegation action reuses the current conversation; unprovided facts remain unanswered. Live-provider acceptance of this new schema has not been verified.

Canvas: existing inline Tiptap editing and selection formatting remain. Hover, focus and Shift+F10 expose paragraph editing/AI/format/movement/duplicate/delete controls. Global typography/color/spacing/margins/paper controls complement element properties. Templates, layout, elements, typography, spacing, page and career context use independent drawers. Assistant stays reachable, collapsible and resizable. On mobile, settings and assistant have explicit controls.

Templates: 20 original presets across four composition algorithms and distinct type hierarchy/density/heading treatments. Search, category/ATS/column filters, favorites, recent usage, own-content thumbnails and full preview. Switching changes presentation only. Existing private saved templates remain available. ATS is a single-column/reading-order design label, not an external ATS certification.

Variants: create independent job-labelled documents retaining exact master content/design/evidence; edit or ask AI to tailor the copy. Existing structured tailoring remains available. Career context reads confirmed evidence; requested missing skills remain gaps.

Rendering: existing PDF/DOCX/TXT/JSON import plus image/OCR paths remain; sources immutable. Existing PDF/DOCX/HTML/JSON/PNG export remains. Printable output honors explicit visibility. Project JSON preserves all content. PDF and Word have different layout guarantees.

All 19 requested QA scenarios are tracked in TEST_EVIDENCE.md. Missing capabilities remain listed without claiming completion.
