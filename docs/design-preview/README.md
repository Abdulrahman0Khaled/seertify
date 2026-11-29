# Horizon — single-page design pilot

This implements the Search & Results pilot from [the redesign study](../../DESIGN_REDESIGN_STUDY.md). “أفق” is the proposed visual identity for this preview.

Open `/static/redesign/index.html` on the existing Flask application. Flask already serves `static/`, so this requires no route changes, service restart, Node build, or external CDN. Source: `static/redesign/index.html`, `horizon.css`, and `horizon.js`. IBM Plex Sans Arabic is served locally with its SIL OFL license.

The pilot uses four explicitly fictional job records and sample fit scores. It makes no API calls. Search, source/city/company/seniority/score filters, sorting, bookmark toggling, expandable score explanations, details dialog, empty states, and light/dark themes work locally. Bookmarks and theme use separate `horizon-demo-*` browser storage keys. Existing application pages, authentication, and candidate data are unchanged by this pilot.

Browser verification: Chromium at 320, 390, 768, 1024, 1440, and 1920 CSS pixels; no horizontal overflow, including expanded filters. Verified search/filter combinations, sorting, save/unsave persistence, theme persistence, score explanation, dialog Escape and focus return, no JavaScript/resource errors, and zero API requests. Screenshots at desktop 1440px and mobile 390px:

- [Desktop / light](desktop-light.png)
- [Desktop / dark](desktop-dark.png)
- [Mobile / light](mobile-light.png)
- [Mobile / dark](mobile-dark.png)

## Approved design refinements — revision 02

The user approved the visual direction and requested these refinements first. This revision applies them to the same isolated pilot:

- Navy `#0b3954` for the sidebar, structure, and primary light-mode text; teal `#087e8b` for primary interaction and fit scores; ice `#bfd7ea` for secondary surfaces/borders; coral `#ff5a5f` for missing skills; crimson `#c81d25` reserved for destructive/error states. Light/dark surfaces and text use accessible tonal variations.
- Removed all invented company initials. Actual HTTPS company-logo URLs are supported; missing or failed logos leave no placeholder. Source badges remain explicit.
- Three to five work phrases extracted directly from each description, with restrained typography variation. Search includes description text.
- Direct card actions for external application and CV tailoring. Fictional examples deliberately have no application URL, so application is visibly unavailable. HTTPS application links open directly in a new tab when a real URL is supplied. Tailoring opens a clearly labeled local workflow preview for the chosen job, with editable notes; it does not generate a real account draft.
- Larger job titles and fit percentages; uniformly sharp hero text; generous section and card spacing retained.

The four screenshots above have been refreshed for revision 02. Production pages and live-data integration are outside this refinement pass.


## Shaped word clouds — revision 03

The description now produces a genuine masked WordCloud rather than an inline row of phrases. Four different, deterministic shapes (orbit, horizon, compass, wave) use the approved navy/teal/ice palette. Shape and packing stay stable when sorting/filtering. Each cloud has independent slow CSS motion, an explicit pause/resume button, pause on hover/focus, and automatic suppression under `prefers-reduced-motion`. Both themes include equivalent screen-reader descriptions. PNGs are transparent local assets and are loaded lazily; Python is never invoked on page requests.

`static/redesign/jobs.json` is the input source. `jobs-data.js` and `clouds/*.png` are generated artifacts. The generator removes annotations and demo boilerplate, normalizes Unicode and Arabic diacritics, expands common English contractions, filters NLTK Arabic/English stopwords plus domain noise, and weights grounded work phrases. Cloud size means visual relevance, **not** a measured frequency, fit score, or a claim about the candidate. There are 12–14 unique placements in these sample descriptions, including 3–5 leading work phrases. Nothing is repeated just to fill a shape.

Build independently from the web environment:

```sh
/usr/bin/python3 -m venv /tmp/horizon-cloud-venv
/tmp/horizon-cloud-venv/bin/pip install -r tools/design/requirements.txt
/tmp/horizon-cloud-venv/bin/python -m nltk.downloader stopwords
/tmp/horizon-cloud-venv/bin/python tools/design/generate_clouds.py
/tmp/horizon-cloud-venv/bin/python -m unittest discover -s tools/design -v
```

Optional `--mask path/to/silhouette.png` composites transparency onto white and thresholds near-white background to 255 before placement. Optional `--colors path/to/reference.png` uses `ImageColorGenerator` to map a reference image's colors. Defaults deliberately preserve the approved identity. Arabic uses Pillow RAQM where available; otherwise reshaping and bidi are applied once. Applying both on RAQM builds would reverse the text.

Reference: [WordCloud mask configuration](https://amueller.github.io/word_cloud/generated/wordcloud.WordCloud.html) and [Arabic handling](https://amueller.github.io/word_cloud/auto_examples/arabic.html).

Validation: four Python tests cover metadata/contraction cleanup, stopwords, transparent/near-white masks, and distinct silhouettes. Browser checks cover all eight PNGs decoding, four distinct silhouettes, independent pause/resume, reduced motion, theme selection, screen-reader terms, and the existing six-width interaction checks. [Close-up of the updated card](cloud-card.png).


## Compact word-cloud emblems — revision 04

Moved each cloud into the job heading beside the name, as an opportunity-specific visual mark. Removed the dedicated cloud section and its visible caption, restoring compact card height. Emblems measure 88×58 CSS pixels on desktop and 64×48 on mobile. The four silhouettes, theme variants, and accessible term descriptions remain. Clicking the emblem pauses/resumes its subtle motion; reduced-motion preference disables the animation while keeping the emblem visible.

## Readable, borderless emblems — revision 05

Enlarged each emblem to 176×114 CSS pixels on desktop (144×94 at intermediate widths), and 126×84 on mobile (112×76 on narrow phones). Regenerated the artwork with at most five high-value terms, a narrower mask, and larger glyphs instead of scaling down dense clouds. Removed both the button's rectangular background/border and the raster silhouette tint: only words are visible on a transparent background. Emblems remain beside the job title. On mobile, the fit score sits below the title to preserve space for both the name and the larger cloud. Updated screenshots and rechecked all six viewport widths, animation controls, themes, transparency, and image decoding.
