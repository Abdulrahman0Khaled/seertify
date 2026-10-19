"""Read Jadarat's anonymous public search, using its current frontend protocol."""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, unquote

from portal_http import PortalFailure, PortalHTTP, plain


BOOTSTRAP = "screenservices/Jadarat/ActionGetPreloginIdentifier"
SEARCH = "screenservices/UEP_CW/PrivateJobs_CW/PostsBlockOld/DataActionGetData"


def api_version(script, endpoint):
    match = re.search(re.escape('"' + endpoint + '"') + r',\s*"([^"\s]{1,100})"', script)
    if not match:
        raise PortalFailure("SOURCE_SCHEMA_CHANGED", 502)
    return match.group(1)


def parse_jobs(data, query, limit):
    content = data.get("data")
    if not isinstance(content, dict) or content.get("ResponseStatus", {}).get("OK") is False:
        raise PortalFailure()
    try:
        rows = content["JobPosts"]["Data"]["List"]
    except (KeyError, TypeError):
        raise PortalFailure() from None
    if not isinstance(rows, list):
        raise PortalFailure()
    jobs = []
    for row in rows[:limit]:
        if not isinstance(row, dict):
            raise PortalFailure()
        identity = row.get("JobIdEncrypted")
        arabic = bool(re.search(r"[\u0600-\u06ff]", query))
        fields = ("ContractJobTitleAr", "JobTitleAr", "ContractJobTitleEn", "JobTitleEn") if arabic else (
            "ContractJobTitleEn", "JobTitleEn", "ContractJobTitleAr", "JobTitleAr")
        title = plain(next((row.get(field) for field in fields if row.get(field)), ""))
        if not identity or not title:
            continue
        cities = row.get("Cities", {}).get("List", [])
        city = ", ".join(plain(item.get("NameEn") or item.get("Name")) for item in cities if isinstance(item, dict))
        date = str(row.get("PublishDateGregorianForSort") or row.get("PublishDateGregorian") or "")[:10]
        if date == "1900-01-01":
            date = ""
        jobs.append({"id": "jadarat-" + str(identity)[:80], "source_job_id": str(row.get("JobId") or ""), "title": title,
            "company": plain(row.get("EmployerName") or row.get("AobEntityNameAr")),
            "description": plain("\n".join(str(row.get(key) or "") for key in
                ("JobDescription", "KeyDutiesTasks", "ContractJobTitleEn")))[:20000],
            "location": (city + ", Saudi Arabia") if city else "Saudi Arabia",
            "url": "https://jadarat.sa/JobDetails?Param=" + quote(identity, safe=""),
            "date": date, "skills": [], "is_posting": True,
            "source_detail": "jadarat_direct", "search_query": query})
    return jobs


def search(queries, limit=20, country_filter=True):
    queries = [str(query).strip() for query in (queries or []) if str(query).strip()][:6]
    if not queries:
        return [], [{"code": "SOURCE_QUERY_INVALID", "status": 400, "message": "A role is required."}], 0
    jobs, warnings, seen = [], [], set()
    try:
        with PortalHTTP("jadarat") as client:
            # Version identifiers are public frontend metadata, fetched rather
            # than pinned to a deployment. No user login or stored credentials.
            module = client.json("/moduleservices/moduleversioninfo", static=True).get("versionToken")
            if not isinstance(module, str) or not module:
                raise PortalFailure("SOURCE_SCHEMA_CHANGED", 502)
            controller = client.text("/scripts/Jadarat.controller.js", static=True)
            search_script = client.text("/scripts/UEP_CW.PrivateJobs_CW.PostsBlockOld.mvc.js", static=True)
            bootstrap_version = api_version(controller, BOOTSTRAP)
            search_version = api_version(search_script, SEARCH)
            client.session.headers.update({"X-CSRFToken": "", "OutSystems-Locale": "ar-SA"})
            client.json(BOOTSTRAP, payload={"versionInfo": {"moduleVersion": module, "apiVersion": bootstrap_version},
                                          "viewName": "*", "inputParameters": {}})
            csrf = ""
            for cookie in client.session.cookies:
                if cookie.name == "nr2Users":
                    match = re.search(r"(?:^|;)crf=([^;]*)", unquote(cookie.value).strip('"'))
                    if match:
                        csrf = match.group(1)
            if not csrf:
                raise PortalFailure("SOURCE_SESSION_FAILED", 502)
            client.session.headers["X-CSRFToken"] = csrf
            cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).date().isoformat()
            for query in queries:
                arabic = bool(re.search(r"[\u0600-\u06ff]", query))
                locale = "ar-SA" if arabic else "en-US"
                client.session.headers["OutSystems-Locale"] = locale
                payload = {"versionInfo": {"moduleVersion": module, "apiVersion": search_version},
                    "viewName": "MainFlow.ExploreJobs", "screenData": {"variables": {
                        "FilterJobPost": {"KeyWord": query, "PageNumber": 0, "PageSize": max(1, min(100, limit)),
                            "SortBy": "1", "IsAscending": False, "PublishFromDate": cutoff},
                        "IsFiltered": True, "IsFilterApplied": True}},
                    "clientVariables": {"Locale": locale, "IsRTL": arabic}}
                data = client.json(SEARCH, payload=payload)
                for job in parse_jobs(data, query, max(1, min(100, limit))):
                    if job["id"] not in seen:
                        seen.add(job["id"])
                        jobs.append(job)
    except PortalFailure as error:
        warnings.append(error.warning("jadarat"))
    return jobs[:max(1, min(100, limit))], warnings, 0
