"""Evidence-backed insights over retrieved public job postings.

The corpus deliberately stores no users, candidate profiles, application notes,
bookmarks or CVs. Repeated retrieval and conservative cross-portal duplicates
count as one posting. These are observations about the retrieved sample, never
a census or an estimate of the whole labour market.
"""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cv_parser import _SKILL_PATTERNS, canonical_skill, extract_skills, split_sections, assess_extraction_quality
from market_taxonomy import (
    CERTIFICATIONS_CATALOG,
    CERTIFICATION_COMPILED_PATTERNS,
    classify_token_window_modality,
    ARABIC_SKILL_TRANSLATIONS,
)


MAX_DESCRIPTION = 24_000
MAX_REPORT_JOBS = 10_000
CERTIFICATION_PATTERNS = {name: spec.pattern for name, spec in CERTIFICATIONS_CATALOG.items()}
_CERT_PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in CERTIFICATION_PATTERNS.items()}

_REQUIRED = re.compile(r"\brequired\b|\bmust\b|mandatory|essential|prerequisite|minimum qualifications|requirements|need(?:ed)?\b|مطلوب|يشترط|إلزام|الزام|متطلبات", re.I)
_PREFERRED = re.compile(r"preferred|desirable|nice[- ]to[- ]have|a plus|an advantage|bonus|optional|ideally|beneficial|يفضل|يُفضل|ميزة إضافية|ميزة اضافية|اختياري", re.I)
_NEGATED = re.compile(r"not\s+(?:required|necessary|needed|mandatory)|no\s+(?:\w+\s+){0,3}(?:required|necessary|needed)|(?:do(?:es)?\s+not|don't|doesn't)\s+(?:need|require)|without\s+(?:\w+\s+){0,2}(?:experience|certification)|غير مطلوب|لا يشترط|ليس مطلوب|لا نحتاج", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_SECRET = re.compile(r"\b(?:sk-or-v1-|Bearer\s+)[A-Za-z0-9_-]{10,}|\b(?:api[_ -]?key|password|access[_ -]?token|secret)\s*[:=]\s*[^\s,;]+", re.I)
_ROLE_ALIASES = {
    "مطور برمجيات": "software developer", "مهندس برمجيات": "software engineer",
    "مطور ويب": "web developer", "مطور باك اند": "backend developer", "باك اند": "backend",
    "مطور فرونت اند": "frontend developer", "فرونت اند": "frontend", "عالم بيانات": "data scientist",
    "محلل بيانات": "data analyst", "مهندس بيانات": "data engineer", "تعلم آلي": "machine learning",
    "تعلم الي": "machine learning", "مدير مشروع": "project manager", "مدير مشاريع": "project manager",
    "مدير منتج": "product manager", "أمن سيبراني": "cyber security", "امن سيبراني": "cyber security",
}
_GENERIC_ROLE = frozenset(("engineer", "developer", "manager", "specialist", "officer", "senior", "junior", "lead", "principal", "staff", "associate", "graduate", "intern", "head", "of", "and", "the", "a", "job", "jobs"))


def _normal(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w+#.]+", " ", value)).strip()


def _utc(value=None):
    if isinstance(value, datetime):
        parsed = value
    elif value:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    else:
        parsed = datetime.now(timezone.utc)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _timestamp(value=None):
    parsed = _utc(value)
    return parsed.isoformat() if parsed else ""


def canonical_url(value):
    """Retain public HTTP identifiers; remove tracking and credential query data."""
    try:
        parsed = urlsplit(str(value or "").strip())
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or not host or parsed.username or parsed.password:
            return ""
        if host in ("localhost", "localhost.localdomain") or host.endswith((".localhost", ".local", ".internal")):
            return ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return ""
        except ValueError:
            pass
        if parsed.port not in (None, 80, 443):
            return ""
        ignored = re.compile(r"^(?:utm_.*|ref|refid|source|tracking.*|trk|fbclid|gclid|session.*|token|access_token|key|api_key|auth|signature)$", re.I)
        pairs = [(key, val) for key, val in parse_qsl(parsed.query) if not ignored.match(key)]
        return urlunsplit(("https", host, parsed.path.rstrip("/") or "/", urlencode(sorted(pairs)), ""))[:2000]
    except (TypeError, ValueError):
        return ""


def _public_text(value, limit=MAX_DESCRIPTION):
    text = html.unescape(str(value or ""))
    text = re.sub(r"</(?:p|div|li|h[1-6])\s*>|<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]*>", "", text)
    text = _EMAIL.sub("[contact omitted]", text)
    text = _SECRET.sub("[private]", text)
    text = re.sub(r"https?://\S+", "[link omitted]", text)
    # Explicit contact lines, rather than all numbers: dates and outcome metrics
    # remain useful public requirements evidence.
    text = re.sub(r"(?im)^\s*(?:phone|telephone|mobile|contact|هاتف|جوال)\s*[:：].*$", "[contact omitted]", text)
    if len(text) <= limit:
        return text.strip(), False
    edge = limit // 3
    spans = [(0, edge), (len(text) - edge, len(text))]
    remaining = limit - 2 * edge - 250
    patterns = "|".join((_REQUIRED.pattern, _PREFERRED.pattern, r"certif|شهاد|qualific"))
    for match in re.finditer(patterns, text, re.I):
        start, end = max(0, match.start() - 110), min(len(text), match.end() + 250)
        if any(start < right and end > left for left, right in spans):
            continue
        if end - start > remaining:
            break
        spans.append((start, end))
        remaining -= end - start
    return "\n[omitted public text]\n".join(text[left:right] for left, right in sorted(spans))[:limit], True


def _strings(values, limit=50):
    if isinstance(values, str):
        values = re.split(r"[,;\n]", values)
    return list(dict.fromkeys(str(item).strip()[:100] for item in (values or [])[:limit]
                              if isinstance(item, (str, int)) and str(item).strip()))


def _roles_match(title, positions):
    title = _normal(title).replace("back end", "backend").replace("front end", "frontend").replace("full stack", "fullstack")
    for role in positions:
        role = _normal(role)
        for arabic, english in _ROLE_ALIASES.items():
            role = role.replace(_normal(arabic), english)
        role = role.replace("back end", "backend").replace("front end", "frontend").replace("full stack", "fullstack")
        if role in title:
            return True
        meaningful = set(role.split()) - _GENERIC_ROLE
        # Two-token specialties (data scientist, product manager) keep their
        # functional qualifier, avoiding a match to every data/manager job.
        tokens = set(role.split()) - {"senior", "junior", "lead", "staff", "principal", "graduate", "intern"}
        if len(meaningful) == 1 and meaningful <= {"data", "product", "project", "business", "software"}:
            if tokens <= set(title.split()):
                return True
        elif meaningful and meaningful <= set(title.split()):
            return True
    return not positions


def _default_location_match(job, locations):
    location = _normal(job.get("location"))
    return not locations or any(_normal(item) in location for item in locations if _normal(item))


def _context_status(text, match):
    status, snippet = classify_token_window_modality(text, (match.start(), match.end()))
    if status == "hard_gate":
        return "required", snippet
    return status, snippet



def _mentions(text, pattern):
    mentions = [_context_status(text, match) for match in pattern.finditer(text)]
    if not mentions:
        return None
    for label in ("required", "preferred", "unspecified", "not_required"):
        for status, snippet in mentions:
            if status == label:
                return status, snippet
    return None


from recommendation_support import summarize_support


_REPORT_DISK_CACHE_DIR = None
_REPORT_DISK_CACHE_MAX_BYTES = 5_000_000


def _report_disk_cache_path(payload_key: str):
    """مسار ملف الذاكرة؛ None إن تعذّر استخدام القرص."""
    global _REPORT_DISK_CACHE_DIR
    try:
        if _REPORT_DISK_CACHE_DIR is None:
            from pathlib import Path as _P
            base = _P(__file__).resolve().parent / ".runtime" / "report_cache"
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
            _REPORT_DISK_CACHE_DIR = base
        digest = hashlib.sha256(payload_key.encode("utf-8")).hexdigest()[:32]
        return _REPORT_DISK_CACHE_DIR / f"{digest}.json"
    except OSError:
        return None


def _prune_report_cache(max_total_bytes=60_000_000):
    """يبقي مجلد الذاكرة تحت 60MB بحذف الأقدم استخدامًا."""
    directory = _REPORT_DISK_CACHE_DIR
    if directory is None:
        return
    try:
        files = sorted((f for f in directory.glob("*.json")), key=lambda f: f.stat().st_mtime)
        total = sum(f.stat().st_size for f in files)
        while files and total > max_total_bytes:
            victim = files.pop(0)
            total -= victim.stat().st_size
            victim.unlink(missing_ok=True)
    except OSError:
        pass


class MarketCorpus:
    def __init__(self, db_path):
        self.db_path = Path(db_path)

    def _connect(self):
        existed = self.db_path.parent.exists()
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not existed:
            os.chmod(self.db_path.parent, 0o700)
        connection = sqlite3.connect(self.db_path, timeout=10)
        os.chmod(self.db_path, 0o600)
        connection.row_factory = sqlite3.Row
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS public_jobs (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, company TEXT NOT NULL,
                location TEXT NOT NULL, work_mode TEXT NOT NULL, description TEXT NOT NULL,
                description_truncated INTEGER NOT NULL, skills TEXT NOT NULL,
                url TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                posted_at TEXT NOT NULL, deadline TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS public_job_sources (
                identity TEXT PRIMARY KEY, job_id TEXT NOT NULL, portal TEXT NOT NULL,
                url TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS market_job_last_seen ON public_jobs(last_seen);
            CREATE INDEX IF NOT EXISTS market_alias_job ON public_job_sources(job_id);
        """)
        return connection

    def record_jobs(self, jobs, source="", fetched_at=None):
        """Explicit ingestion for public portal results, using a field allowlist."""
        now = _timestamp(fetched_at)
        if not now:
            raise ValueError("Invalid retrieval date")
        stats = {"added": 0, "updated": 0, "ignored": 0}
        with closing(self._connect()) as connection, connection:
            for job in list(jobs or [])[:1000]:
                if not isinstance(job, dict):
                    stats["ignored"] += 1
                    continue
                title = _public_text(job.get("title") or job.get("role"), 240)[0]
                company = _public_text(job.get("company") or job.get("company_name"), 240)[0]
                if isinstance(job.get("company"), dict):
                    company = _public_text(job["company"].get("name"), 240)[0]
                location = _public_text(job.get("location") or job.get("city"), 240)[0]
                if isinstance(job.get("location"), dict):
                    location = ", ".join(str(job["location"].get(key) or "") for key in ("city", "country")).strip(", ")[:240]
                url = canonical_url(job.get("url") or job.get("job_url") or job.get("apply_url") or job.get("link"))
                portal = _normal(source or job.get("source") or job.get("portal"))[:80]
                source_id = str(job.get("job_id") or job.get("id") or "")[:160]
                if not title or not portal or not url:
                    stats["ignored"] += 1
                    continue
                identities = ["url:" + url]
                if source_id and not _EMAIL.search(source_id) and not _SECRET.search(source_id):
                    identities.append("source:" + portal + ":" + source_id)
                row = next((found for identity in identities if (found := connection.execute(
                    "SELECT job_id FROM public_job_sources WHERE identity=?", (identity,)).fetchone())), None)
                identity = row["job_id"] if row else None
                if not identity and company and location:
                    # Conservative fuzzy merge: exact company/location, near
                    # identical title, and no same-portal alias with another ID.
                    for existing in connection.execute("SELECT id,title,company,location FROM public_jobs WHERE last_seen>=?", (_timestamp(_utc(now) - timedelta(days=180)),)):
                        if _normal(existing["company"]) != _normal(company) or _normal(existing["location"]) != _normal(location):
                            continue
                        if SequenceMatcher(None, _normal(existing["title"]), _normal(title)).ratio() < .94:
                            continue
                        if connection.execute("SELECT 1 FROM public_job_sources WHERE job_id=? AND portal=? LIMIT 1", (existing["id"], portal)).fetchone():
                            continue
                        identity = existing["id"]
                        break
                description_parts = [job.get("description") or job.get("desc") or ""]
                requirements = job.get("requirements")
                if isinstance(requirements, list):
                    requirements = "\n".join(str(item) for item in requirements if isinstance(item, str))
                if isinstance(requirements, str) and requirements:
                    description_parts.append("Requirements\n" + requirements)
                description, truncated = _public_text("\n".join(str(item) for item in description_parts))
                skills = [canonical_skill(item) for item in _strings(job.get("skills")) if not _EMAIL.search(item) and not _SECRET.search(item)]
                if not skills and description:
                    skills = extract_skills(description)



                # Installed portal CLIs normalize publication dates to `date`.
                # Keep that source date distinct from when we retrieved a job;
                # otherwise an old listing looks fresh whenever it is searched.
                posted = next((parsed for key in ("posted_at", "posted_date", "date_posted", "published_at", "date", "postedDate", "publishDate")
                               if job.get(key) and (parsed := _timestamp(job[key]))), "")
                deadline = _timestamp(job.get("deadline")) if job.get("deadline") else ""
                mode = _public_text(job.get("work_mode"), 80)[0]
                if identity:
                    old = connection.execute("SELECT * FROM public_jobs WHERE id=?", (identity,)).fetchone()
                    # Search snippets cannot overwrite a fetched full posting.
                    if len(description) < len(old["description"]):
                        description, truncated = old["description"], bool(old["description_truncated"])
                        skills = sorted(set(skills) | set(json.loads(old["skills"])))
                    else:
                        fresh_skills = set(extract_skills(description)) if description else set()
                        skills = sorted(fresh_skills or set(skills))
                    connection.execute("UPDATE public_jobs SET title=?,company=?,location=?,work_mode=?,description=?,description_truncated=?,skills=?,last_seen=?,posted_at=?,deadline=? WHERE id=?", (title, company, location, mode or old["work_mode"], description, int(truncated), json.dumps(skills), now, posted or old["posted_at"], deadline or old["deadline"], identity))

                    stats["updated"] += 1
                else:
                    identity = "market-" + hashlib.sha256(identities[0].encode()).hexdigest()[:24]
                    connection.execute("INSERT INTO public_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (identity, title, company, location, mode, description, int(truncated), json.dumps(skills), url, now, now, posted, deadline))
                    stats["added"] += 1
                for alias in identities:
                    connection.execute("INSERT INTO public_job_sources VALUES (?,?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET last_seen=excluded.last_seen", (alias, identity, portal, url, now, now))
        return stats

    def backfill_from_job_archive(self, archive_path=None):
        """Backfill MarketCorpus with historical jobs from job_archive.sqlite3."""
        if archive_path is None:
            archive_path = Path(__file__).resolve().parent / "job_archive.sqlite3"
        archive_path = Path(archive_path)
        if not archive_path.exists():
            return {"added": 0, "updated": 0, "ignored": 0}

        now_str = _timestamp(datetime.now(timezone.utc))
        stats = {"added": 0, "updated": 0, "ignored": 0}

        with sqlite3.connect(archive_path, timeout=15) as arch_conn, closing(self._connect()) as connection, connection:
            arch_conn.row_factory = sqlite3.Row
            columns = {r[1] for r in arch_conn.execute("PRAGMA table_info(jobs)")}
            where = " WHERE COALESCE(is_duplicate,0)=0" if "is_duplicate" in columns else ""
            rows = arch_conn.execute("SELECT * FROM jobs" + where).fetchall()
            for r in rows:
                r_dict = dict(r)
                title = _public_text(r_dict.get("title"), 240)[0]
                company = _public_text(r_dict.get("company"), 240)[0]
                loc_val = r_dict.get("location") or r_dict.get("country") or r_dict.get("city")
                location = _public_text(loc_val, 240)[0]
                portal = _normal(r_dict.get("portal") or "archive")[:80]
                job_id = str(r_dict.get("job_id") or r_dict.get("id") or "")[:160]
                raw_url = r_dict.get("url") or f"https://archive.local.invalid/{portal}/{job_id}"
                url = canonical_url(raw_url)
                if not title or not portal or not url:
                    stats["ignored"] += 1
                    continue

                identities = ["url:" + url]
                if job_id and not _EMAIL.search(job_id) and not _SECRET.search(job_id):
                    identities.append("source:" + portal + ":" + job_id)

                row = next((found for identity_alias in identities if (found := connection.execute(
                    "SELECT job_id FROM public_job_sources WHERE identity=?", (identity_alias,)).fetchone())), None)
                identity = row["job_id"] if row else None

                description_raw = r["description"] or ""
                description, truncated = _public_text(description_raw)

                raw_skills = r_dict.get("skills")
                skills_list = []
                if raw_skills:
                    try:
                        parsed = json.loads(raw_skills)
                        if isinstance(parsed, list):
                            skills_list = [canonical_skill(s) for s in parsed]
                    except (ValueError, TypeError):
                        pass
                if description:
                    skills_list = sorted(set(skills_list) | set(extract_skills(description)))

                first_seen = _timestamp(r_dict.get("first_seen_at")) or now_str
                last_seen = _timestamp(r_dict.get("last_seen_at")) or now_str
                posted_val = r_dict.get("posted_date") or r_dict.get("date")
                posted = _timestamp(posted_val) if posted_val else ""
                deadline = _timestamp(r_dict.get("deadline")) if r_dict.get("deadline") else ""
                mode = _public_text(r_dict.get("work_mode"), 80)[0]

                if identity:
                    old = connection.execute("SELECT * FROM public_jobs WHERE id=?", (identity,)).fetchone()
                    if old and len(description) < len(old["description"]):
                        description, truncated = old["description"], bool(old["description_truncated"])
                        skills_list = sorted(set(skills_list) | set(json.loads(old["skills"])))
                    connection.execute(
                        "UPDATE public_jobs SET title=?,company=?,location=?,work_mode=?,description=?,description_truncated=?,skills=?,last_seen=?,posted_at=?,deadline=? WHERE id=?",
                        (title, company, location, mode or (old["work_mode"] if old else ""), description, int(truncated), json.dumps(skills_list), last_seen, posted or (old["posted_at"] if old else ""), deadline or (old["deadline"] if old else ""), identity)
                    )
                    stats["updated"] += 1
                else:
                    identity = "market-" + hashlib.sha256(identities[0].encode()).hexdigest()[:24]
                    connection.execute(
                        "INSERT INTO public_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (identity, title, company, location, mode, description, int(truncated), json.dumps(skills_list), url, first_seen, last_seen, posted, deadline)
                    )
                    stats["added"] += 1

                for alias in identities:
                    connection.execute(
                        "INSERT INTO public_job_sources VALUES (?,?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET last_seen=excluded.last_seen",
                        (alias, identity, portal, url, first_seen, last_seen)
                    )
        return stats

    def upsert(self, jobs, source="", fetched_at=None):
        return self.record_jobs(jobs, source, fetched_at)


    def report(self, positions=None, locations=None, skills=None, certifications=None, days=90, location_matcher=None, now=None):
        cached = self._report_from_disk(positions, locations, skills, certifications, days, now, location_matcher)
        if cached is not None:
            return cached
        result = self._report_compute(positions, locations, skills, certifications, days, location_matcher, now)
        self._report_to_disk(positions, locations, skills, certifications, days, now, result)
        return result

    def _report_cache_key(self, positions, locations, skills, certifications, days, now):
        try:
            stamp = self.db_path.stat().st_mtime_ns
        except OSError:
            stamp = 0
        payload = json.dumps({
            "db": str(self.db_path), "mtime": stamp,
            "positions": list(positions or []), "locations": list(locations or []),
            "skills": list(skills or []), "certs": list(certifications or []),
            "days": days, "now": str(now or ""),
        }, sort_keys=True, ensure_ascii=False)
        return payload

    def _report_from_disk(self, positions, locations, skills, certifications, days, now, location_matcher=None):
        if location_matcher is not None:
            return None
        path = _report_disk_cache_path(self._report_cache_key(positions, locations, skills, certifications, days, now))
        if not path or not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _report_to_disk(self, positions, locations, skills, certifications, days, now, result):
        path = _report_disk_cache_path(self._report_cache_key(positions, locations, skills, certifications, days, now))
        if not path:
            return
        try:
            blob = json.dumps(result, ensure_ascii=False)
            if len(blob.encode("utf-8")) <= _REPORT_DISK_CACHE_MAX_BYTES:
                path.write_text(blob, encoding="utf-8")
                _prune_report_cache()
        except (OSError, ValueError, TypeError):
            pass

    def _report_compute(self, positions=None, locations=None, skills=None, certifications=None, days=90, location_matcher=None, now=None):
        if type(days) is not int or not 1 <= days <= 365:
            raise ValueError("days must be an integer from 1 to 365")
        current = _utc(now)
        if current is None:
            raise ValueError("Invalid report date")
        cutoff = _timestamp(current - timedelta(days=days))
        positions, locations = _strings(positions, 8), _strings(locations, 20)
        candidate_skills = None if skills is None else {canonical_skill(item) for item in _strings(skills, 100)}
        candidate_cert_text = None if certifications is None else "\n".join(_strings(certifications, 100))
        matcher = location_matcher or _default_location_match
        with closing(self._connect()) as connection:
            rows = [dict(row) for row in connection.execute("SELECT * FROM public_jobs WHERE last_seen>=? ORDER BY last_seen DESC LIMIT ?", (cutoff, MAX_REPORT_JOBS + 1))]
            aliases = [dict(row) for row in connection.execute("SELECT job_id,portal,url FROM public_job_sources WHERE last_seen>=?", (cutoff,))]
        capped = len(rows) > MAX_REPORT_JOBS
        rows = rows[:MAX_REPORT_JOBS]
        matched = [row for row in rows if (not row["posted_at"] or row["posted_at"] >= cutoff)
                   and (not row["deadline"] or row["deadline"] >= _timestamp(current))
                   and _roles_match(row["title"], positions) and matcher(row, locations)]
        source_map = {}
        for alias in aliases:
            source_map.setdefault(alias["job_id"], set()).add(alias["portal"])
        portals = Counter(portal for job in matched for portal in source_map.get(job["id"], ()))
        demand, cert_demand = {}, {}
        job_examples = []
        for job in matched:
            job["source_portals"] = sorted(source_map.get(job["id"], ()))
            text = job["description"]
            if len(job_examples) < 8:
                job_examples.append({"job_id": job["id"], "title": job["title"], "company": job["company"], "location": job["location"], "url": job["url"], "snippet": text[:400]})
            stored_skills = json.loads(job["skills"]) if job.get("skills") else []
            observed = set(stored_skills) if stored_skills else set(extract_skills(text))
            for skill in observed:
                pattern = _SKILL_PATTERNS.get(skill) or re.compile(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", re.I)
                mention = _mentions(text, pattern) or ("unspecified", "Explicit skill listed by the public source; context unavailable.")
                self._add_demand(demand, skill, job, mention)
            for cert, pattern in _CERT_PATTERNS.items():
                if pattern.search(text):
                    mention = _mentions(text, pattern)
                    if mention:
                        self._add_demand(cert_demand, cert, job, mention)
        denominator = len(matched)
        skills_rows = self._demand_rows(demand, denominator, current, "skill", lambda name: None if candidate_skills is None else name not in candidate_skills)
        cert_rows = self._demand_rows(cert_demand, denominator, current, "certification", lambda name: None if candidate_cert_text is None else not _CERT_PATTERNS[name].search(candidate_cert_text))
        limitations = ["This is a sample of retrieved public postings, not a representative census or a claim about most jobs in the market.",
                       "Each deduplicated posting counts once per skill/certification; percentages use all matching postings as the denominator.",
                       "Required/preferred labels are text heuristics and may be uncertain; review the quoted posting wording.",
                       "Not evidenced means not recorded in the selected CV; it does not prove a lack of capability.",
                       "Listings may have changed or closed since retrieval; this report does not verify live availability."]
        missing_description = sum(not row["description"].strip() for row in matched)
        truncated = sum(bool(row["description_truncated"]) for row in matched)
        unknown_date = sum(not row["posted_at"] for row in matched)
        if missing_description or truncated:
            limitations.append(f"{missing_description} postings lack description text and {truncated} descriptions were shortened; missing requirements are unknown.")
        if unknown_date:
            limitations.append(f"{unknown_date} postings have no confirmed publication date; the date window uses their retrieval date.")
        if capped:
            limitations.append(f"Analysis was capped at the {MAX_REPORT_JOBS} most recently retrieved postings before role/location filtering.")
        if not matched:
            limitations.append("No matching public postings are stored yet. Run searches for the selected roles and locations to build the sample.")
        recommendations = []
        for kind, entries, field in (("skill", skills_rows, "skill"), ("certification", cert_rows, "certification")):
            for row in entries:
                if row["not_evidenced"] is not True or row["jobs"] == row["not_required_jobs"]:
                    continue
                action = ("If you already use this skill, add a truthful work/project example. Otherwise practise it in a relevant project and record the result." if kind == "skill" else "Check the quoted requirement against your target roles. If relevant, verify the current official prerequisites and syllabus before deciding whether to pursue it.")
                recommendations.append({"kind": kind, "name": row[field], "jobs": row["jobs"], "percent": row["percent"], "required_jobs": row["required_jobs"], "preferred_jobs": row["preferred_jobs"], "not_evidenced": True, "action": action, "evidence_job_ids": [entry["job_id"] for entry in row["support"]["examples"]], "support": row["support"], "priority": "recommended" if row["support"]["eligible_for_cv_targeting"] else "watchlist"})
        recommendations.sort(key=lambda row: (-row["required_jobs"], -row["jobs"], row["kind"], row["name"]))
        rep_result = {"sample": {"jobs": denominator, "denominator": denominator, "portals": [{"portal": portal, "jobs": count} for portal, count in sorted(portals.items())], "first_seen": min((row["first_seen"] for row in matched), default=None), "last_seen": max((row["last_seen"] for row in matched), default=None), "generated_at": _timestamp(current), "days": days, "positions": positions, "locations": locations, "matched_positions": sorted(set(row["title"] for row in matched))[:30], "scope": "retrieved_public_postings", "limitations": limitations, "retrieval_coverage": {"stored_in_window": len(rows), "matching_jobs": denominator, "with_description": denominator - missing_description, "truncated_descriptions": truncated, "unknown_publication_dates": unknown_date, "capped": capped}}, "skill_demand": skills_rows, "certification_demand": cert_rows, "recommendations": recommendations[:12], "job_examples": job_examples}
        rep_result["sample"]["company_count"] = len({row["company"].strip().casefold() for row in matched if row["company"].strip()})
        rep_result["sample"]["title_count"] = len({row["title"].strip().casefold() for row in matched})
        rep_result["sample"]["policy"] = {"min_supporting_jobs": 3, "min_sample_jobs": 5, "min_companies": 2,
            "meaning": "Evidence strength within the observed sample, not market representativeness or acceptance probability."}
        return rep_result

    @staticmethod
    def _add_demand(container, name, job, mention):
        status, snippet = mention
        row = container.setdefault(name, {"jobs": 0, "required_jobs": 0, "preferred_jobs": 0, "unspecified_jobs": 0, "not_required_jobs": 0, "examples": [], "_observations": []})
        row["_observations"].append({"job_id": job["id"], "title": job["title"], "company": job["company"],
            "url": job["url"], "snippet": snippet, "classification": status,
            "portals": job.get("source_portals", []), "first_seen": job["first_seen"], "last_seen": job["last_seen"],
            "posted_at": job["posted_at"], "has_description": bool(job["description"].strip()),
            "description_truncated": bool(job["description_truncated"])})
        row["jobs"] += 1
        row[{"required": "required_jobs", "preferred": "preferred_jobs", "unspecified": "unspecified_jobs", "not_required": "not_required_jobs"}[status]] += 1
        if len(row["examples"]) < 3:
            row["examples"].append({"job_id": job["id"], "title": job["title"], "url": job["url"], "snippet": snippet, "classification": status})

    @staticmethod
    def _demand_rows(container, denominator, current, field, missing):
        result = [{field: name, **{key: value for key, value in row.items() if key != "_observations"},
                   "support": summarize_support(row["_observations"], denominator, current), "percent": round(100 * row["jobs"] / denominator, 1) if denominator else 0, "not_evidenced": missing(name)} for name, row in container.items()]
        return sorted(result, key=lambda row: (-row["jobs"], -row["required_jobs"], row[field]))


# ─────────────────────────────────────────────────────────────────────────────
# 6-Dimension Bilingual CV Rubric & Evaluation Engine
# ─────────────────────────────────────────────────────────────────────────────

BILINGUAL_ACTION_VERBS = re.compile(
    r"(?:"
    r"\b(?:"
    # English action verbs
    r"built|designed|developed|implemented|reduced|increased|automated|audited|"
    r"negotiated|led|managed|optimized|saved|created|launched|streamlined|"
    r"spearheaded|engineered|architected|resolved|delivered|achieved|directed|"
    r"generated|transformed|established|orchestrated|executed|supervised|trained"
    r")\b"
    r"|"
    r"(?<![\w\u0600-\u06FF])(?:[وفبكل])?(?:"
    # Arabic action verbs
    r"طورت|صممت|نفذت|أنشأت|انشات|بنيت|أطلقت|اطلقت|نشرت|نشر|خفضت|قللت|وفرت|رفعت|"
    r"زدت|حسنت|أتمتت|اتمتت|دققت|راجعت|حققت|أنجزت|انجزت|أدرت|ادرت|قدت|"
    r"أشرفت|اشرفت|تفاوضت|وجهت|نظمت|هيكلت|حللت|استحدثت|ابتكرت|دربت"
    r")(?![\w\u0600-\u06FF])"
    r")",
    re.IGNORECASE | re.UNICODE,
)

QUANTIFIED_METRICS = re.compile(
    r"(?:"
    r"\b\d+(?:[.,]\d+)?\s*(?:[%٪]|(?:k|m|b|users|clients|customers|projects|hours|minutes|days|weeks|months|sar|usd|eur|ريال|دولار|مستخدم|عميل|مشروع|ساعة|يوم|شهر|أسبوع|نسبة|ألف|مليون|تقارير|تقرير|فروع|فرع|موظف|موظفين|أنظمة|نظام|أخطاء|خطأ|طلب|معاملة|reports|branches|employees|team|systems|errors|requests|transactions)\b)|"
    r"\b\d+x\b|"
    r"\b(?:\$|SAR|EUR|USD|ر\.س)\s*\d+(?:[.,]\d+)?\b"
    r")",
    re.IGNORECASE | re.UNICODE,
)


def resume_evaluation(profile, parsed, raw_text, market_report=None, target_job=None):
    """A transparent local 6-dimension bilingual (AR/EN) text assessment.

    Evaluates across 6 core dimensions (100 points total):
    1. readability: Readable text & ATS Parseability (15 pts)
    2. sections: Clear structure & required sections (15 pts)
    3. evidence: Evidence-to-Claim Ratio & dated experience (25 pts)
    4. outcomes: Concrete quantified outcomes & bilingual action verbs (25 pts)
    5. contact: Contact presence & validity (10 pts)
    6. skills: Explicit skills & market alignment (10 pts)
    """
    profile = profile if isinstance(profile, dict) else {}
    parsed = parsed if isinstance(parsed, dict) else {}
    text = str(raw_text or "")[:200_000]
    sections = split_sections(text)
    words = text.split()
    unknown = not text.strip()
    issues, strengths, dimensions = [], [], []
    declared_only_skills = []
    lines_needing_evidence = []

    def dimension(key, label, score, maximum, finding):
        status = "unknown" if score is None else "review" if score < maximum else "good"
        dimensions.append({
            "key": key,
            "label": label,
            "score": score,
            "maximum": maximum,
            "status": status,
            "finding": finding,
        })
        if score is not None and score < maximum:
            suggestion_map = {
                "readability": "Use a clean, text-based CV layout without complex multi-column tables or font corruptions.",
                "sections": "Use explicit Summary, Experience/Projects, Skills and Education headings in Arabic or English.",
                "evidence": "Back up claimed skills with concrete responsibilities and project examples inside work experience with dates.",
                "outcomes": "Enhance bullet points with quantified measures and strong action verbs (e.g. 'طورت النظام وخفضت زمن الاستجابة بنسبة 35%').",
                "contact": "Include clear contact information (email, phone, location) in the CV header.",
                "skills": "Ensure key industry skills are explicitly listed and connected to your target professional domain.",
            }
            issues.append({"section": label, "issue": finding, "suggestion": suggestion_map.get(key, "")})

    if unknown:
        for key, label, maximum in (
            ("readability", "Readable extracted text", 15),
            ("sections", "Clear sections", 15),
            ("evidence", "Experience/project evidence", 25),
            ("outcomes", "Concrete outcomes", 25),
            ("contact", "Contact presence", 10),
            ("skills", "Explicit skills", 10),
        ):
            dimension(key, label, None, maximum, "Original CV text is unavailable; this check is unknown.")
    else:
        # 1. Readability & ATS Parseability (15 pts)
        ext_quality = parsed.get("extraction_quality")
        if not ext_quality:
            entries = parsed.get("experience_entries") or []
            titles = parsed.get("all_titles") or []
            certs = parsed.get("certifications") or []
            if entries or titles:
                ext_quality, _ = assess_extraction_quality(text, text, sections, entries, titles, certs)
            else:
                ext_quality = {"suspect": False, "wrapped_line_ratio": 0.0}
        corrupted = bool(re.search(r"\(cid:\d+\)|\ufffd", text))
        is_suspect = bool(ext_quality.get("suspect", False))
        high_wrap = float(ext_quality.get("wrapped_line_ratio", 0.0)) >= 0.25

        if not corrupted and not is_suspect and not high_wrap and len(words) >= 60:
            read_score = 15
            read_finding = "Extracted text has high parsing fidelity and clear section progression with zero extraction-error markers."
        elif not corrupted and not is_suspect and len(words) >= 30:
            read_score = 11
            read_finding = "Extracted text is readable but has minor formatting or length limitations."
        elif len(words) >= 20 and not corrupted:
            read_score = 7
            read_finding = "Text is short or extraction quality is suboptimal; review source document formatting."
        else:
            read_score = 0
            read_finding = "Text contains extraction corruption or is too brief to parse reliably."
        dimension("readability", "Readable extracted text", read_score, 15, read_finding)

        # 2. Structure & Sections (15 pts)
        present = [k for k in ("summary", "experience", "skills", "education") if sections.get(k)]
        if "experience" not in present and sections.get("projects"):
            present.append("projects")
        # Recognise Arabic section equivalents
        if "summary" not in present and any(kw in text for kw in ["النبذة", "ملخص", "الهدف المهني", "نبذة مهنية", "الملخص"]):
            present.append("summary")
        if "experience" not in present and any(kw in text for kw in ["الخبرات", "الخبرة المهنية", "خبرات العمل", "سجل التوظيف"]):
            present.append("experience")
        if "skills" not in present and any(kw in text for kw in ["المهارات", "الكفاءات", "المهارات الفنية", "المهارات المهنية"]):
            present.append("skills")
        if "education" not in present and any(kw in text for kw in ["التعليم", "المؤهلات", "المؤهل الدراسي"]):
            present.append("education")
        present = list(set(present))
        sec_score = 15 if len(present) >= 4 else 12 if len(present) == 3 else 8 if len(present) == 2 else 4 if present else 0
        dimension("sections", "Clear sections", sec_score, 15, "Detected sections: " + (", ".join(present) or "no recognised section headings") + ".")

        # Experience & Evidence Extraction
        experience_text = "\n".join(sections.get(k, "") for k in ("experience", "projects") if sections.get(k))
        if not experience_text.strip():
            experience_text = text
        evidence_lines = [ln.strip() for ln in experience_text.splitlines() if len(ln.split()) >= 5]
        has_dates = bool(re.search(r"\b(?:19|20)\d{2}\b|\b(?:present|current)\b|حالي|الآن|الان", experience_text, re.I))

        # 3. Evidence-to-Claim Ratio (25 pts)
        declared_skills = [canonical_skill(item) for item in _strings(parsed.get("skills"), 100)]
        if not declared_skills and sections.get("skills"):
            declared_skills = list(extract_skills(sections["skills"]).keys())
        if not declared_skills:
            declared_skills = [canonical_skill(s) for s in profile.get("skills", []) if s]

        exp_skills = set(extract_skills(experience_text).keys())
        evidenced_skills = set()
        for sk in declared_skills:
            ar_aliases = [ar for ar, en in ARABIC_SKILL_TRANSLATIONS.items() if en == sk]
            if (sk in exp_skills) or re.search(r"\b" + re.escape(sk) + r"\b", experience_text, re.I) or any(ar in experience_text for ar in ar_aliases):
                evidenced_skills.add(sk)
        declared_only_skills = [sk for sk in declared_skills if sk not in evidenced_skills]

        evidence_ratio = (len(evidenced_skills) / max(1, len(declared_skills))) if declared_skills else (1.0 if evidence_lines else 0.5)

        # Keyword stuffing penalty: many declared skills but low evidence ratio
        is_keyword_stuffed = len(declared_skills) >= 15 and evidence_ratio < 0.35

        lines_base = 10 if len(evidence_lines) >= 3 else 6 if evidence_lines else 0
        date_base = 5 if has_dates else 0
        ratio_base = round(10 * evidence_ratio)

        if is_keyword_stuffed:
            ev_score = min(8, lines_base + date_base + ratio_base)
            ev_finding = (
                f"فجوة إثبات حادة (Evidence-to-Claim Gap): {len(declared_only_skills)} مهارة من أصل "
                f"{len(declared_skills)} معلنة في قسم المهارات دون ذكرها في الخبرات أو المشاريع."
            )
        else:
            ev_score = min(25, lines_base + date_base + ratio_base)
            ev_finding = (
                f"Found {len(evidence_lines)} experience lines with {len(evidenced_skills)}/{max(1, len(declared_skills))} "
                f"skills evidenced ({int(evidence_ratio * 100)}% ratio); dated evidence {'is present' if has_dates else 'was not identified'}."
            )
        dimension("evidence", "Experience/project evidence", ev_score, 25, ev_finding)

        # 4. Concrete Quantified Outcomes & Bilingual Action Verbs (25 pts)
        strong_outcomes = [ln for ln in evidence_lines if BILINGUAL_ACTION_VERBS.search(ln) and QUANTIFIED_METRICS.search(ln)]
        action_bullets = [ln for ln in evidence_lines if BILINGUAL_ACTION_VERBS.search(ln)]
        metric_bullets = [ln for ln in evidence_lines if QUANTIFIED_METRICS.search(ln)]
        lines_needing_evidence = [ln for ln in evidence_lines if ln not in strong_outcomes and len(ln.split()) >= 6]

        if len(strong_outcomes) >= 2 or (len(action_bullets) >= 2 and len(metric_bullets) >= 2):
            outcomes_score = 25
        elif len(strong_outcomes) >= 1 or (len(action_bullets) >= 1 and len(metric_bullets) >= 1):
            outcomes_score = 18
        elif action_bullets or metric_bullets:
            outcomes_score = 10
        else:
            outcomes_score = 0

        outcomes_finding = (
            f"Detected {len(strong_outcomes)} quantified achievement bullets with verified AR/EN action verbs and impact metrics."
        )
        dimension("outcomes", "Concrete outcomes", outcomes_score, 25, outcomes_finding)

        # 5. Contact Presence (10 pts)
        has_contact = bool(_EMAIL.search(text) or re.search(r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)", text))
        contact_score = 10 if has_contact else 0
        dimension(
            "contact",
            "Contact presence",
            contact_score,
            10,
            "A contact method is visible in the source text." if has_contact else "A contact method was not detected in the source text.",
        )

        # 6. Explicit Skills & Market Alignment (10 pts)
        ar_skills = {en for ar, en in ARABIC_SKILL_TRANSLATIONS.items() if ar in text}
        cv_skills = set(extract_skills(text)) | {canonical_skill(item) for item in _strings(parsed.get("skills"), 100)} | ar_skills
        skills_score = 10 if len(cv_skills) >= 4 and ("skills" in present or sections.get("skills")) else 7 if len(cv_skills) >= 2 else 4 if cv_skills else 0
        dimension(
            "skills",
            "Explicit skills",
            skills_score,
            10,
            f"Detected {len(cv_skills)} named skills; {'a Skills section is present' if 'skills' in present else 'a Skills section was not identified'}.",
        )

        strengths = [item["label"] for item in dimensions if item["status"] == "good"]

    keyword_coverage = {"covered": [], "missing": [], "denominator": 0, "source": None}
    if target_job and isinstance(target_job, dict):
        target_text = str(target_job.get("description") or target_job.get("desc") or "")
        demanded = set(extract_skills(target_text)) | {canonical_skill(item) for item in _strings(target_job.get("skills"), 100)}
        confirmed = set(extract_skills(text)) | {canonical_skill(item) for item in _strings(parsed.get("skills"), 100)}
        keyword_coverage = {
            "covered": sorted(demanded & confirmed),
            "missing": sorted(demanded - confirmed) if not unknown else [],
            "denominator": len(demanded),
            "source": "target_posting",
            "status": "unknown" if unknown else "assessed",
        }

    assessed = [item for item in dimensions if item["score"] is not None]
    total_score = sum(item["score"] for item in assessed) if assessed else None

    return {
        "method": "bilingual_6d_evidence_rubric_v2",
        "score": total_score,
        "maximum": 100,
        "dimensions": dimensions,
        "summary": (
            "Original CV text is unavailable; text quality checks are unknown."
            if unknown
            else "Local 6D quality checks describe the extracted CV text. Review findings against your original document."
        ),
        "strengths": strengths,
        "issues": issues,
        "keyword_coverage": keyword_coverage,
        "market_gaps": (market_report or {}).get("recommendations", [])[:8],
        "declared_only_skills": sorted(declared_only_skills),
        "lines_needing_evidence": lines_needing_evidence[:8],
        "cautions": [
            "This heuristic quality score is not an ATS acceptance score or a hiring probability.",
            "The check cannot assess the original PDF layout, visual reading order or employer-specific ATS behaviour.",
            "A missing keyword or credential means not evidenced in this CV, not a proven lack of ability.",
            "The parser may miss unfamiliar skills, section headings or languages; review the source CV.",
        ],
        "text_available": not unknown,
    }

