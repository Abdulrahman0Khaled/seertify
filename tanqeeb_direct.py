"""Read Tanqeeb's published category pages and real listing cards directly."""
import re
from datetime import datetime, timedelta
from urllib.parse import unquote, urlencode, urlsplit
from zoneinfo import ZoneInfo

from portal_html import PortalHTML
from portal_http import PortalFailure, PortalHTTP, plain


def normalized(value):
    text = unquote(plain(value)).lower()
    text = re.sub("[إأآ]", "ا", text).replace("ى", "ي")
    text = re.sub(r"[\u064b-\u065f]", "", text)
    return " ".join(re.findall(r"[\w]+", text))


def tokens(value):
    return [word.rstrip("s") if word.isascii() and len(word) > 3 else word
            for word in normalized(value).split()
            if word not in {"jobs", "job", "required", "وظائف", "مطلوب", "في", "in", "and", "the", "و"}]


def matches(query, text):
    haystack = normalized(text)
    words = set(haystack.split())
    return all((word in words if len(word) < 3 else word in haystack) for word in tokens(query))


def categories(pages):
    found = {}
    for page in pages:
        for link in PortalHTML(page).links:
            path = urlsplit(link["url"]).path
            if path.startswith(("/s/jobs/", "/ar/s/")):
                found[path] = plain(link["text"]) + " " + unquote(path.split("/")[-1])
    return found


def category_for(query, index):
    wanted = tokens(query)
    aliases = {"software engineer": "programmer", "backend developer": "programmer",
               "frontend developer": "programmer", "full stack developer": "programmer",
               "مطور برمجيات": "مبرمج", "محاسب": "accountant", "محاسبة": "accountant"}
    alternate = tokens(aliases.get(normalized(query), query))
    ranked = []
    for path, label in index.items():
        available = normalized(label)
        score = max(sum(word in available for word in wanted) / max(1, len(wanted)),
                    sum(word in available for word in alternate) / max(1, len(alternate)))
        if score:
            ranked.append((-score, len(tokens(label)), len(path), path))
    return min(ranked)[-1] if ranked else "/jobs/search"


def posted_date(raw, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Riyadh"))
    raw = str(raw).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    for arabic, english in zip(
            ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"),
            ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")):
        raw = raw.replace(arabic, english)
    for fmt in ("%d %B %Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    if raw.lower() in ("today", "اليوم"):
        return now.date().isoformat()
    if raw.lower() in ("yesterday", "أمس", "امس"):
        return (now - timedelta(days=1)).date().isoformat()
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    arabic_days = ("الاثنين", "الثلاثاء", "الاربعاء", "الخميس", "الجمعة", "السبت", "الاحد")
    if normalized(raw) in arabic_days:
        raw = weekdays[arabic_days.index(normalized(raw))]
    if raw.lower() in weekdays:
        age = (now.weekday() - weekdays.index(raw.lower())) % 7
        return (now - timedelta(days=age)).date().isoformat()
    return ""


def parse_cards(text, query, client, country_filter=True):
    document = PortalHTML(text)
    if not document.has_results:
        raise PortalFailure()
    jobs = []
    for card in document.cards:
        if card.get("data-job-closed") == "1":
            continue
        url = client.safe_url(card.get("data-job-url", ""))
        path = urlsplit(url).path.removeprefix("/ar")
        if not re.fullmatch(r"/jobs-in-[^/]+/[^/]+/jobs/\d+\.html", path):
            continue
        if country_filter and not path.startswith("/jobs-in-saudi/"):
            continue
        title = plain(card.get("data-job-name"))
        description = plain(card.get("description"))
        searchable = " ".join((title, card.get("data-job-name-alt", ""), description,
                               card.get("data-job-keywords", "")))
        if not title or not matches(query, searchable):
            continue
        state = plain(card.get("data-job-state"))
        # Keep the historical public identifier when replacing the transport,
        # so existing archive rows and saved opportunities retain their identity.
        jobs.append({"id": path.rsplit("/", 1)[-1], "source_job_id": str(card["data-job-id"]), "title": title,
            "company": plain(card.get("data-job-company")), "description": description[:20000],
            "location": (state + ", Saudi Arabia") if state else "Saudi Arabia",
            "url": client.safe_url(path), "date": posted_date(card.get("data-job-date", "")),
            "salary": plain(card.get("data-job-salary")),
            "work_mode": {"On-site": "onsite", "Remote": "remote", "Hybrid": "hybrid"}.get(card.get("data-job-workplace")),
            "skills": [], "is_posting": True, "source_detail": "tanqeeb_direct",
            "search_query": query})
    return jobs


def search(queries, limit=20, country_filter=True):
    queries = [str(query).strip() for query in (queries or []) if str(query).strip()][:6]
    if not queries:
        return [], [{"code": "SOURCE_QUERY_INVALID", "status": 400, "message": "A role is required."}], 0
    jobs, warnings, seen = [], [], set()
    try:
        with PortalHTTP("tanqeeb") as client:
            index = categories([client.text("/", static=True), client.text("/ar", static=True)])
            for query in queries:
                path = category_for(query, index)
                for page in (1, 2):
                    # Use published categories; the site's disallowed keyword
                    # query URLs are not used. Filter the actual cards locally.
                    text = client.text(path + "?" + urlencode({"search_period": 14, "page": page}))
                    found = parse_cards(text, query, client, country_filter)
                    for job in found:
                        if job["id"] not in seen:
                            jobs.append(job)
                            seen.add(job["id"])
                    if len(jobs) >= max(1, limit) or not PortalHTML(text).cards:
                        break
    except PortalFailure as error:
        warnings.append(error.warning("tanqeeb"))
    return jobs[:max(1, min(100, limit))], warnings, 0
