# Horizon platform rollout

The approved pilot is applied to all seven production sections: search, evaluation, saved jobs, applications, salary references, profile/CV library and drafts, and administration, plus login and shared dialogs. The design uses navy `#0b3954`, teal `#087e8b`, ice `#bfd7ea`, coral `#ff5a5f`, and crimson `#c81d25`, with tonal adjustments for text contrast and dark mode.

`static/ui/horizon-platform.css` owns shared tokens, surfaces, typography, sidebar, headings, forms, tables, dialogs, responsive layouts, and job cards. `horizon-platform.js` owns optional word-mark hydration and real bookmark/tracker counters. `web_app.py` retains the application actions and identifiers. No synthetic pilot jobs or scores enter production. Real company logos appear only when supplied by a source; no initials or invented logos are used. Coral skill tags mean **not evidenced in the matching profile**, not proof that the candidate lacks that ability.

The application serves a precompiled Tailwind stylesheet, Font Awesome assets, and IBM Plex Sans Arabic locally. There are no external CDN or Google Fonts requests on page load. To rebuild utilities after adding classes:

```sh
npx --yes tailwindcss@3.4.17 -i static/ui/tailwind-input.css -c tools/design/tailwind.config.cjs -o static/ui/utilities.css --minify
```

Live word marks use the same Python mask pipeline as the approved pilot, with at most five weighted terms, transparent backgrounds, light/dark PNGs, and the readable borderless sizes from revision 05. They appear beside the job name, vary deterministically by title/description, and can be paused by clicking. Reduced motion suppresses animation. Missing descriptions do not fabricate a mark.

The authenticated `/api/jobs/cloud` endpoint accepts only bounded job text, never CV/profile data. Rendering is isolated in a subprocess, bounded to two concurrent workers with a 12-second timeout and a successful-result-only in-memory cache of 128 items. It writes no candidate files, invokes no paid model, and returns private/no-store responses. Browser hydration loads visible marks with a concurrency of two and caches successful results for the current account session. A grounded text mark remains if the optional renderer is unavailable. Install the renderer with:

```sh
tools/design/setup_cloud_runtime.sh
```

`WORDCLOUD_PYTHON` can override the isolated interpreter path. The default is `.runtime/wordcloud-venv/bin/python`. Dependencies stay outside the application's Python environment.

Review screenshots use a disposable test account and explicitly fictional jobs. They show the actual production template and static assets, not the standalone pilot:

- [Search / light](search-light.png), [search / dark](search-dark.png), [mobile](mobile-search.png)
- [Job card](job-card.png), [mobile card](mobile-job-card.png)
- [Evaluation](evaluator.png), [saved jobs](bookmarks.png), [applications](tracker.png)
- [Salary](salary.png), [profile and CV](profile.png), [administration](admin.png), [login](login.png)

Validation commands:

```sh
/usr/bin/python3 -m unittest discover -s tests -q
NODE_PATH=/tmp/ai-job-ui-browser/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/local/bin/chromium node tests/browser_horizon.cjs
NODE_PATH=/tmp/ai-job-ui-browser/node_modules PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/local/bin/chromium BROWSER_REAL_STYLES=1 node tests/browser_accessibility.cjs
```

Additional suites cover the existing search/AI workflows, multi-select controls, real mobile uploads/downloads and tracker operations, and axe checks in Arabic/English and light/dark modes. The browser fixture creates and removes its own data; production candidate workspaces are not used for screenshots.

Verified after deployment: 762 Python tests passed (3 skipped), all listed browser suites passed, and the Arabic/English light/dark axe audit reported zero violations. The live end-to-end suite returned 9/9 successful HTTP checks. The authenticated live cloud endpoint produced a real PNG in 1.19s and the cached response in 0.014s. The public root URL serves Horizon and the service error journal is empty after restart.
