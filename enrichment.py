"""Job enrichment: fill in description-level fields from permitted sources.

Policy
------
* **Primary source is the employer** — their career page or ATS (Greenhouse,
  Lever, Workable, Ashby, SmartRecruiters). These pages are public, indexable,
  and publish `JobPosting` structured data (schema.org).
* **LinkedIn is used for discovery only.** linkedin.com/robots.txt explicitly
  forbids automated access without written permission, so job detail pages are
  NOT fetched. When a LinkedIn posting needs detail we resolve the employer's
  own posting (same title + company) and enrich from there.
* Nothing is inferred as fact: every field carries its source and a confidence
  level. Absent fields stay absent — the card simply shows "بيانات غير متاحة".

No LLM, no paid API. Extraction is deterministic rules over the posting text.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

UA = "Mozilla/5.0 (compatible; SeertifyEnrichment/1.0; +https://seertify.qutb.dev)"

# ── قواميس محلية للاستخراج ────────────────────────────────────────────────
SKILLS = {
    "python", "sql", "java", "javascript", "typescript", "c#", ".net", "go", "rust", "php",
    "react", "angular", "vue", "node", "django", "flask", "spring", "laravel",
    "kubernetes", "docker", "terraform", "ansible", "aws", "azure", "gcp", "linux",
    "kafka", "rabbitmq", "redis", "postgresql", "mysql", "oracle", "mongodb", "sql server",
    "power bi", "tableau", "excel", "sap", "salesforce", "jira", "git", "ci/cd",
    "machine learning", "deep learning", "nlp", "pytorch", "tensorflow", "pandas", "numpy",
    "figma", "photoshop", "illustrator", "ux", "ui", "seo", "google analytics",
    "pmp", "cissp", "cism", "iso 27001", "itil", "cfa", "cpa", "acca", "soc", "siem",
}

CERTS = {
    "pmp": "PMP", "cissp": "CISSP", "cism": "CISM", "cfa": "CFA", "cpa": "CPA",
    "acca": "ACCA", "iso 27001": "ISO 27001", "itil": "ITIL", "aws certified": "AWS Certified",
    "azure certified": "Azure Certified", "ccna": "CCNA", "cisa": "CISA",
}

EMPLOYMENT = {
    "full_time": r"full[\s-]?time|دوام كامل",
    "part_time": r"part[\s-]?time|دوام جزئي|دوام جزئى",
    "contract": r"contract|temporary|مؤقت|بعقد",
    "internship": r"intern(?:ship)?|تدريب",
}

WORK_MODE = {
    "remote": r"\bremote\b|work from home|عن بعد|عن بُعد",
    "hybrid": r"\bhybrid\b|هجين",
    "onsite": r"\bon[\s-]?site\b|in[\s-]?office|من المكتب|حضوري",
}

ELIGIBILITY = {
    "saudi_national": r"saudi national|سعودي(?:ة)? فقط|للسعوديين",
    "iqama_transfer": r"iqama transfer|نقل كفالة",
    "visa_sponsorship": r"visa sponsorship|sponsor(?:ship)? (?:of )?visa|تأشيرة",
}

SALARY = re.compile(
    r"(?:SAR|SR|ريال)\s*([\d,.]{3,12})(?:\s*(?:-|–|to)\s*(?:SAR|SR|ريال)?\s*([\d,.]{3,12}))?"
    r"|([\d,.]{3,12})\s*(?:SAR|SR|ريال)", re.I)

YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?|سنوات|سنة|اعوام|أعوام)", re.I)


@dataclass
class Field:
    value: object
    source: str
    confidence: float  # 0..1 — 1.0 = declared in structured data


@dataclass
class Enriched:
    url: str
    source: str
    fields: dict[str, Field] = field(default_factory=dict)
    error: str | None = None


def _text(html: str) -> str:
    import html as _html
    html = _html.unescape(html or "")
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """لا نتبع التحويلات: قد تنتهي على LinkedIn أو نطاق محجوب."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
MAX_BYTES = 2_000_000


def fetch(url: str, timeout: int = 25) -> tuple[str, str | None]:
    if "linkedin.com" in urllib.parse.urlparse(url).netloc.lower():
        return "", "linkedin_policy"
    current = url
    for _hop in range(3):
        if "linkedin.com" in urllib.parse.urlparse(current).netloc.lower():
            return "", "linkedin_policy"
        req = urllib.request.Request(current, headers={"User-Agent": UA, "Accept-Language": "ar,en;q=0.8"})
        try:
            with _OPENER.open(req, timeout=timeout) as resp:
                return resp.read(MAX_BYTES).decode("utf-8", "replace"), None
        except urllib.error.HTTPError as exc:  # noqa: PERF203
            if exc.code in (301, 302, 303, 307, 308) and exc.headers.get("Location"):
                # نتبع التحويل يدوياً بعد التحقق من الوجهة (لا LinkedIn ولا نطاق محجوب).
                target = exc.headers["Location"]
                current = urllib.parse.urljoin(current, target)
                continue
            return "", f"http:{exc.code}"
        except Exception as exc:  # noqa: BLE001
            return "", f"http:{type(exc).__name__}"
    return "", "http:redirect_limit"


def parse_jobposting(html: str) -> dict | None:
    """schema.org JobPosting من JSON-LD — أدق مصدر متاح."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        queue = list(items)
        while queue:
            item = queue.pop(0)
            if not isinstance(item, dict):
                continue
            types = item.get("@type")
            types = types if isinstance(types, list) else [types]
            if "JobPosting" in types:
                return item
            graph = item.get("@graph")
            if isinstance(graph, list):
                queue.extend(graph)
    return None


def extract_fields(text: str) -> dict[str, Field]:
    """استخراج حتمي من نص الإعلان. لا استنتاج لما لم يُذكر."""
    low = text.lower()
    out: dict[str, Field] = {}

    skills = sorted({s for s in SKILLS if re.search(rf"(?<![\w.]){re.escape(s)}(?![\w])", low)})
    if skills:
        out["skills"] = Field(skills[:40], "text-rules", 0.7)

    certs = sorted({v for k, v in CERTS.items() if k in low})
    if certs:
        out["certifications"] = Field(certs, "text-rules", 0.75)

    ranges = re.findall(r"(\d{1,2})\s*(?:-|–|to|إلى)\s*\d{1,2}\s*\+?\s*(?:years?|yrs?|سنوات|سنة)", text, re.I)
    years = [int(y) for y in ranges if 0 < int(y) <= 30] or \
            [int(y) for y in YEARS.findall(text) if 0 < int(y) <= 30]
    if years:
        out["min_years"] = Field(min(years), "text-rules", 0.65)

    for name, pattern in EMPLOYMENT.items():
        if re.search(pattern, text, re.I):
            out["employment_type"] = Field(name, "text-rules", 0.8)
            break

    # «No remote work» ليست دعماً للعمل عن بعد — نحترم النفي.
    negated = re.compile(r"(no|not|without|غير|لا|بدون)\s+(remote|هجين|عن بعد)|not remote", re.I)
    modes = [m for m, pattern in WORK_MODE.items()
             if re.search(pattern, text, re.I) and not negated.search(text)]
    if modes:
        out["work_mode"] = Field(modes[0], "text-rules", 0.7)

    for name, pattern in ELIGIBILITY.items():
        if re.search(r"(no|not|without|لا|بدون)\s+" + pattern, text, re.I):
            continue
        if re.search(pattern, text, re.I):
            out["eligibility"] = Field(name, "text-rules", 0.6)
            break

    match = SALARY.search(text)
    if match:
        low_val = match.group(1) or match.group(3)
        high_val = match.group(2)
        try:
            currency_match = re.search(r"\b(SAR|SR|ريال|USD|EUR|AED)\b", text, re.I)
            period_match = re.search(r"\b(monthly|per month|annual|yearly|per year|شهري|سنوي)\b", text, re.I)
            currency = {"ريال": "SAR", "sr": "SAR"}.get((currency_match.group(1).lower() if currency_match else ""),
                                                        (currency_match.group(1).upper() if currency_match else None))
            value = {"currency": currency, "min": float(low_val.replace(",", "")),
                     "max": float(high_val.replace(",", "")) if high_val else None,
                     "period": period_match.group(1).lower() if period_match else None}
            if 500 <= value["min"] <= 200_000:
                out["salary"] = Field(value, "text-rules", 0.55 if not value["currency"] else 0.65)
        except (TypeError, ValueError):
            pass

    return out


def _norm_employment(value: str) -> str:
    low = re.sub(r"[^a-z]", "", value.lower())
    return {"fulltime": "full_time", "parttime": "part_time", "contract": "contract",
            "temporary": "contract", "internship": "internship",
            "intern": "internship", "permanent": "full_time"}.get(low, value.lower())


def _get_json(url: str):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        return None


def fetch_ats_api(url: str) -> Enriched | None:
    """واجهات ATS العامة (JSON) — أدق وأرخص من تحليل HTML."""
    parsed = urllib.parse.urlparse(url)
    host, path = parsed.netloc.lower(), parsed.path
    parts = [p for p in path.split("/") if p]

    if "greenhouse.io" in host and len(parts) >= 3 and parts[1] == "jobs":
        org, job_id = parts[0], parts[2]
        data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{org}/jobs/{job_id}")
        if isinstance(data, dict) and data.get("title"):
            out = Enriched(url=url, source="greenhouse-api")
            desc = _text(data.get("content") or "")
            if len(desc) > 120:
                out.fields["description"] = Field(desc[:12000], "greenhouse-api", 1.0)
            if data.get("location", {}).get("name"):
                out.fields["city"] = Field(str(data["location"]["name"]).split(",")[0], "greenhouse-api", 0.9)
            # updated_at هو تاريخ التعديل لا النشر — لا نخلط بينهما.
            for name, extra in extract_fields(desc).items():
                out.fields.setdefault(name, extra)
            return out if out.fields else None

    if "ashbyhq.com" in host and len(parts) >= 2:
        org = urllib.parse.unquote(parts[0])
        data = _get_json(f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(org)}")
        if isinstance(data, dict):
            for job in data.get("jobs", []):
                if job.get("id") == parts[1] or str(job.get("jobUrl", "")).endswith(parts[-1]):
                    out = Enriched(url=url, source="ashby-api")
                    desc = _text(job.get("descriptionHtml") or job.get("descriptionPlain") or "")
                    if len(desc) > 120:
                        out.fields["description"] = Field(desc[:12000], "ashby-api", 1.0)
                    if job.get("employmentType"):
                        out.fields["employment_type"] = Field(
                            _norm_employment(str(job["employmentType"])), "ashby-api", 1.0)
                    if job.get("publishedAt"):
                        out.fields["posted_at"] = Field(str(job["publishedAt"])[:10], "ashby-api", 1.0)
                    if job.get("location"):
                        out.fields["city"] = Field(str(job["location"]).split(",")[0], "ashby-api", 0.9)
                    for name, extra in extract_fields(desc).items():
                        out.fields.setdefault(name, extra)
                    return out if out.fields else None

    if "lever.co" in host and len(parts) >= 2:
        data = _get_json(f"https://api.lever.co/v0/postings/{parts[0]}/{parts[1]}")
        if isinstance(data, dict) and data.get("text"):
            out = Enriched(url=url, source="lever-api")
            desc = _text(data.get("descriptionPlain") or data.get("description") or "")
            if len(desc) > 120:
                out.fields["description"] = Field(desc[:12000], "lever-api", 1.0)
            if data.get("categories", {}).get("location"):
                out.fields["city"] = Field(str(data["categories"]["location"]).split(",")[0], "lever-api", 0.9)
            if data.get("categories", {}).get("commitment"):
                out.fields["employment_type"] = Field(
                    _norm_employment(str(data["categories"]["commitment"])), "lever-api", 0.9)
            if data.get("createdAt"):
                from datetime import datetime, timezone
                ts = int(data["createdAt"]) / 1000
                out.fields["posted_at"] = Field(datetime.fromtimestamp(ts, timezone.utc).date().isoformat(),
                                                "lever-api", 1.0)
            for name, extra in extract_fields(desc).items():
                out.fields.setdefault(name, extra)
            return out if out.fields else None
    return None


def enrich(url: str) -> Enriched:
    """إثراء رابط واحد من صفحة صاحب العمل أو ATS."""
    host = urllib.parse.urlparse(url).netloc.lower()
    if "linkedin.com" in host:
        return Enriched(url=url, source="linkedin", error="linkedin_policy")
    api = fetch_ats_api(url)
    if api and api.fields:
        return api
    html, error = fetch(url)
    if error:
        return Enriched(url=url, source=host, error=error)
    posting = parse_jobposting(html)
    out = Enriched(url=url, source=host)
    if posting:
        desc_html = posting.get("description") or ""
        desc = _text(desc_html)
        if len(desc) > 120:
            out.fields["description"] = Field(desc[:12000], "json-ld", 1.0)
        if posting.get("employmentType"):
            value = posting["employmentType"]
            value = value[0] if isinstance(value, list) else value
            out.fields["employment_type"] = Field(str(value).lower(), "json-ld", 1.0)
        if posting.get("datePosted"):
            out.fields["posted_at"] = Field(str(posting["datePosted"])[:10], "json-ld", 1.0)
        if posting.get("validThrough"):
            out.fields["deadline"] = Field(str(posting["validThrough"])[:10], "json-ld", 1.0)
        loc = posting.get("jobLocation")
        if isinstance(loc, list):
            loc = loc[0] if loc else None
        if isinstance(loc, dict):
            address = loc.get("address") or {}
            city = address.get("addressLocality") if isinstance(address, dict) else None
            if city:
                out.fields["city"] = Field(str(city), "json-ld", 0.9)
        if posting.get("baseSalary"):
            salary = posting["baseSalary"]
            if isinstance(salary, dict) and salary.get("value"):
                val = salary["value"]
                out.fields["salary"] = Field(
                    {"currency": salary.get("currency", "SAR"),
                     "min": val.get("minValue") if isinstance(val, dict) else val,
                     "max": val.get("maxValue") if isinstance(val, dict) else None},
                    "json-ld", 1.0)
        # استخراج إضافي من الوصف نفسه (مصدره النص، لا الاستنتاج)
        for name, extra in extract_fields(desc).items():
            out.fields.setdefault(name, extra)
    else:
        # لا نستخدم نص الصفحة العام: قد يكون صفحة فهرس أو موافقة، فيلوّث الحقول.
        out.error = "no_structured_data"
    if not out.fields:
        out.error = "no_fields"
    return out


def resolve_employer_posting(company: str, title: str, brave_key: str | None = None) -> str | None:
    """يجد إعلان الشركة نفسها على ATS/موقعها — بديل مسموح لصفحة LinkedIn."""
    key = brave_key
    if not key:
        from pathlib import Path
        env = Path.home() / ".hermes" / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("BRAVE_SEARCH_API_KEY="):
                    key = line.split("=", 1)[1].strip()
    if not key or not company:
        return None
    query = f'"{company}" "{title}" (site:jobs.lever.co OR site:boards.greenhouse.io OR site:jobs.ashbyhq.com OR site:apply.workable.com)'
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": 5})
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "X-Subscription-Token": key, "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode())
    except Exception:  # noqa: BLE001
        return None
    company_norm = re.sub(r"[^a-z0-9\u0600-\u06ff ]", " ", (company or "").lower())
    company_key = company_norm.split()
    title_key = [w for w in re.sub(r"[^a-z0-9\u0600-\u06ff ]", " ", (title or "").lower()).split()
                 if len(w) > 3][:4]
    for item in data.get("web", {}).get("results", []):
        candidate = item.get("url") or ""
        if not is_posting_url(candidate):
            continue
        haystack = f"{item.get('title','')} {item.get('description','')} {candidate}".lower()
        hay_norm = re.sub(r"[^a-z0-9\u0600-\u06ff ]", " ", haystack)
        # اسم الشركة كاملاً (أو أول كلمتين) يجب أن يظهر، مع تطابق عنوان قوي.
        if company_key:
            phrase = " ".join(company_key[:2])
            if phrase not in hay_norm and (len(company_key) == 1 and company_key[0] not in hay_norm):
                continue
        if title_key:
            matches = sum(1 for word in title_key if word in hay_norm)
            if matches < max(2, len(title_key) - 2):
                continue
        return candidate
    time.sleep(1.0)
    # محاولة ثانية: موقع صاحب العمل نفسه (careers.<company> ...)
    return _resolve_company_site(company, title, key)


def _resolve_company_site(company: str, title: str, key: str) -> str | None:
    tokens = [w for w in re.sub(r"[^a-z0-9 ]", " ", company.lower()).split() if len(w) > 2]
    if not tokens:
        return None
    query = f'"{title}" "{company}" (careers OR jobs) apply'
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": 6})
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "X-Subscription-Token": key, "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode())
    except Exception:  # noqa: BLE001
        return None
    for item in data.get("web", {}).get("results", []):
        candidate = item.get("url") or ""
        host = urllib.parse.urlparse(candidate).netloc.lower()
        # يجب أن يكون نطاق الشركة نفسها، لا وسيطاً أو لوحة أخرى.
        if any(token in host for token in tokens) and "linkedin.com" not in host:
            return candidate
    return None


POSTING_SHAPES = {
    "jobs.lever.co": r"^/[^/]+/[0-9a-f-]{16,}/?$",
    "boards.greenhouse.io": r"^/[^/]+/jobs/\d+",
    "job-boards.greenhouse.io": r"^/[^/]+/jobs/\d+",
    "apply.workable.com": r"^/[^/]+/j/[A-Z0-9]+",
    "jobs.ashbyhq.com": r"^/[^/]+/[0-9a-f-]{16,}",
    "careers.smartrecruiters.com": r"^/[^/]+/[^/]+/\d+",
}


def is_posting_url(url: str) -> bool:
    """صفحة إعلان فعلية، لا جذر لوحة شركة."""
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower()
    for ats_host, pattern in POSTING_SHAPES.items():
        if ats_host in host:
            return re.match(pattern, parsed.path) is not None
    return False
