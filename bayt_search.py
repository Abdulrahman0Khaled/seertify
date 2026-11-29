"""Public bayt adapter: direct pages/API with optional local WARP transport."""
from bayt_direct import search


def search_index(queries, limit=20, country_filter=True):
    """Read indexed Bayt postings without requesting Bayt's blocked pages.

    Keep the direct search interface intact for existing callers. An unconfigured
    or unavailable index returns the same results/warnings/cache tuple.
    """
    import json
    import os
    import re
    from urllib.parse import urlencode, urlsplit
    from urllib.request import Request, urlopen

    key = os.environ.get("BRAVE_SEARCH_API_KEY") or os.environ.get("BRAVE_API_KEY")
    if not key:
        return [], [{"code": "SOURCE_CONFIGURATION", "status": 503, "provider": "bayt"}], 0
    jobs, warnings, seen = [], [], set()
    for query in list(queries or [])[:6]:
        params = urlencode({"q": f'site:bayt.com/en/saudi-arabia/jobs/ {query}' if country_filter
                            else f'site:bayt.com {query}', "count": max(1, min(20, limit))})
        request = Request("https://api.search.brave.com/res/v1/web/search?" + params,
                          headers={"X-Subscription-Token": key, "Accept": "application/json"})
        try:
            with urlopen(request, timeout=20) as response:
                data = json.load(response)
            for item in data.get("web", {}).get("results", []):
                url = item.get("url") or ""
                parsed = urlsplit(url)
                if (parsed.hostname not in ("bayt.com", "www.bayt.com") or parsed.scheme != "https"
                        or not re.search(r"-\d{4,}/?$", parsed.path) or url in seen):
                    continue
                seen.add(url)
                jobs.append({"id": "bayt-" + parsed.path.rstrip("/").split("/")[-1],
                             "title": item.get("title") or "", "company": "", "location": "",
                             "description": item.get("description") or "", "url": url, "portal": "bayt"})
        except Exception as error:
            status = getattr(error, "code", 502)
            warnings.append({"code": "SOURCE_INDEX_FAILED", "status": status if isinstance(status, int) else 502,
                             "provider": "bayt"})
            break
    return jobs[:max(1, min(100, limit))], warnings, 0
