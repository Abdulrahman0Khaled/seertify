"""Read Bayt's public Saudi listings without a search-engine dependency."""
import re
from urllib.parse import quote, urlsplit

from portal_html import PortalHTML, from_schema, job_schemas
from portal_http import PortalFailure, PortalHTTP


def is_posting(url):
    return bool(re.search(r"-\d{4,}/?$", urlsplit(url).path))


def search(queries, limit=20, country_filter=True):
    queries = [str(query).strip() for query in (queries or []) if str(query).strip()][:6]
    if not queries:
        return [], [{"code": "SOURCE_QUERY_INVALID", "status": 400, "message": "A role is required."}], 0
    jobs, warnings, seen = [], [], set()
    try:
        with PortalHTTP("bayt") as client:
            for query in queries:
                slug = quote(re.sub(r"\s+", "-", query.strip().lower()), safe="-")
                text = client.text("/en/saudi-arabia/jobs/" + slug + "-jobs/")
                document = PortalHTML(text)
                structured = list(job_schemas(document.schemas))
                if structured:
                    for record in structured:
                        url = client.safe_url(record.get("url") or "")
                        if is_posting(url) and url not in seen:
                            job = from_schema(record, url, "bayt", query)
                            if job["title"]:
                                jobs.append(job)
                                seen.add(url)
                else:
                    links = []
                    for link in document.links:
                        try:
                            url = client.safe_url(link["url"])
                        except PortalFailure:
                            continue
                        if is_posting(url) and url not in seen and url not in links:
                            links.append(url)
                    if not links and not re.search(r"\b(?:no jobs|no results|0 jobs)\b", text, re.I):
                        raise PortalFailure()
                    for url in links[:max(1, min(20, limit))]:
                        page = PortalHTML(client.text(url))
                        records = list(job_schemas(page.schemas))
                        if not records:
                            raise PortalFailure()
                        job = from_schema(records[0], url, "bayt", query)
                        if job["title"]:
                            jobs.append(job)
                            seen.add(url)
    except PortalFailure as error:
        warnings.append(error.warning("bayt"))
    return jobs[:max(1, min(100, limit))], warnings, 0
