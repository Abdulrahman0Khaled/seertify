"""Small HTML readers for public listing cards and JobPosting JSON-LD."""
import json
from html.parser import HTMLParser

from portal_http import plain


class PortalHTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.cards, self.links, self.schemas = [], [], []
        self.card = self.anchor = None
        self.description_depth = 0
        self.ld = None
        self.has_results = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id") == "jobs_list":
            self.has_results = True
        if tag == "article" and attrs.get("data-job-id"):
            self.card = {**attrs, "description": ""}
        if tag == "div":
            if self.description_depth:
                self.description_depth += 1
            elif "job-card-description-source" in attrs.get("class", "").split():
                self.description_depth = 1
        if tag == "a" and attrs.get("href"):
            self.anchor = {"url": attrs["href"], "text": ""}
            self.links.append(self.anchor)
        if tag == "script" and attrs.get("type", "").lower() == "application/ld+json":
            self.ld = ""

    def handle_data(self, text):
        if self.card and self.description_depth:
            self.card["description"] += text
        if self.anchor:
            self.anchor["text"] += text
        if self.ld is not None:
            self.ld += text

    def handle_endtag(self, tag):
        if tag == "div" and self.description_depth:
            self.description_depth -= 1
        if tag == "article" and self.card:
            self.cards.append(self.card)
            self.card = None
            self.description_depth = 0
        if tag == "a":
            self.anchor = None
        if tag == "script" and self.ld is not None:
            try:
                self.schemas.append(json.loads(self.ld))
            except ValueError:
                pass
            self.ld = None


def job_schemas(value):
    if isinstance(value, list):
        for item in value:
            yield from job_schemas(item)
    elif isinstance(value, dict):
        kind = value.get("@type", [])
        if kind == "JobPosting" or isinstance(kind, list) and "JobPosting" in kind:
            yield value
        else:
            for key in ("@graph", "itemListElement", "item"):
                if key in value:
                    yield from job_schemas(value[key])


def from_schema(value, url, portal, query):
    organization = value.get("hiringOrganization") or {}
    place = value.get("jobLocation") or {}
    if isinstance(place, list):
        place = place[0] if place else {}
    address = place.get("address") or {}
    city = plain(address.get("addressLocality"))
    return {"id": ("bayt-" if portal == "bayt" else "") + url.rstrip("/").split("/")[-1],
            "title": plain(value.get("title")), "company": plain(organization.get("name")),
            "description": plain(value.get("description"))[:20000],
            "location": (city + ", Saudi Arabia") if city else "Saudi Arabia",
            "url": url, "date": str(value.get("datePosted") or "")[:10],
            "deadline": str(value.get("validThrough") or "")[:10] or None,
            "skills": [], "is_posting": True, "source_detail": portal + "_direct",
            "search_query": query}
