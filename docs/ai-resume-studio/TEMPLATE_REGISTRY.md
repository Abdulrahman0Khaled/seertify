# Template registry

Authoritative definitions: `studio_templates.py`. Original layouts, no copied third-party template assets. Schema version 1.0. All allow Arabic/English content; Arabic column geometry mirrors while explicit paragraph direction survives switching. ATS labels indicate linear reading order, not vendor certification.

| ID | Name | Composition | Columns | Typography | Heading treatment |
|---|---|---|---|---|---|
| `ats-classic` | Minimal Professional | linear | 100% | Arial, 14 px body, 28 px name | plain |
| `executive` | Executive | linear | 100% | Georgia, 14 px body, 36 px name | rule |
| `modern-columns` | Modern Corporate | sidebar | 67% / 33% | Arial, 14 px body, 34 px name | tint |
| `consulting` | Consulting Brief | linear | 100% | Arial, 13 px body, 28 px name | rule |
| `technology` | Technology | sidebar | 72% / 28% | Arial, 14 px body, 38 px name | bar |
| `engineering` | Engineering Ledger | labelled | 24% / 76% | Arial, 14 px body, 30 px name | rule |
| `academic` | Academic Record | linear | 100% | Times New Roman, 15 px body, 30 px name | rule |
| `research` | Research Index | labelled | 20% / 80% | Georgia, 13 px body, 32 px name | plain |
| `creative` | Creative Portfolio | sidebar | 60% / 40% | Arial, 14 px body, 46 px name | tint |
| `editorial` | Elegant Editorial | linear | 100% | Georgia, 14 px body, 44 px name | rule |
| `luxury` | Luxury Minimal | linear | 100% | Georgia, 13 px body, 38 px name | plain |
| `traditional` | Traditional | linear | 100% | Times New Roman, 14 px body, 26 px name | rule |
| `contemporary` | Contemporary | sidebar | 62% / 38% | Arial, 14 px body, 40 px name | bar |
| `compact` | Single Page Focus | linear | 100% | Arial, 12 px body, 25 px name | rule |
| `balanced` | Balanced Columns | balanced | 50% / 50% | Arial, 14 px body, 34 px name | rule |
| `arabic-professional` | عربي احترافي | linear | 100% | IBM Plex Sans Arabic, 15 px body, 36 px name | tint |
| `bilingual` | Bilingual / ثنائي اللغة | sidebar | 58% / 42% | IBM Plex Sans Arabic, 14 px body, 32 px name | rule |
| `portfolio` | Project Showcase | balanced | 57% / 43% | Arial, 14 px body, 42 px name | tint |
| `graduate` | Graduate Story | linear | 100% | Arial, 14 px body, 34 px name | bar |
| `leadership` | Leadership Dossier | labelled | 27% / 73% | Georgia, 14 px body, 40 px name | tint |

Distinctness is validated using resulting element geometry and typography on the same synthetic document; the 20 signatures are unique. Visual review is documented separately, rather than assuming numeric uniqueness proves quality.

Adding a preset requires a unique ID, validated name/layout/style/tokens and metadata. Content and provenance never belong in presets. Personal templates can also save semantic field geometry and source-free decoration. Resetting a theme or element changes presentation and clears selected inline overrides only when explicitly requested.

Own-content previews use the same backend apply_template operation without persistence. Thumbnails load near the visible inspector viewport with two concurrent requests and bounded cache; stale thumbnails are discarded. Full previews retain version checks.
