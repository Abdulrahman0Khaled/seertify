# UX v2 routes

The v2 routes are a separate authenticated shell. Existing pages remain available; these mappings describe the closest destinations, not automatic redirects from the old workspace.

| Existing route | UX v2 destination |
| --- | --- |
| `/` (signed-in workspace) | `/app/home` |
| `/preview/search`, `/jobs.html` | `/app/jobs?tab=all` |
| `/preview/bookmarks` | `/app/jobs?tab=saved` |
| `/preview/evaluator` | `/app/jobs?tab=recommended` |
| `/resume-studio`, `/resume-studio/visual` | `/app/resumes` |
| `/preview/tracker` | `/app/applications` |
| `/preview/career` | `/app/career` |
| `/preview/salary` | `/app/career?sub=salary` |
| `/preview/profile` | `/app/profile` |
| Workspace account settings | `/app/settings` |
| `/preview/admin` | `/app/admin` (admin only) |

`/jobs.html` previously returned 404 in this checkout; it now redirects to the existing `/preview/search` page. `/app` redirects to `/app/home`. Invalid tab values fall back to the first tab.

## Public landing verification

Before and after the change, an unauthenticated Flask test client received HTTP 200 for `/`, with identical SHA-256 of the response HTML: `ff10f1580e052402b19be5c9e1d368125437d4fe7836b643aca49d334ca6e359`.

The requested live `curl` comparison could not be performed: the sandbox rejected opening a listening socket for the isolated server on port 5099 (`PermissionError: Operation not permitted`); curl consequently returned connection error 7 and status 000. No running service was restarted.
