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

from cv_parser import _SKILL_PATTERNS, canonical_skill, extract_skills, split_sections


MAX_DESCRIPTION = 24_000
MAX_REPORT_JOBS = 10_000
CERTIFICATION_PATTERNS = {
    "AWS Certified Solutions Architect": r"AWS\s+Certified\s+Solutions?\s+Architect(?:\s*[-–:]?\s*(?:Associate|Professional))?|\bSAA-C0[1-9]\b|\bSAP-C0[1-9]\b",
    "AWS Certified Developer": r"AWS\s+Certified\s+Developer(?:\s*[-–:]?\s*Associate)?|\bDVA-C0[1-9]\b",
    "AWS Certified Cloud Practitioner": r"AWS\s+Certified\s+Cloud\s+Practitioner|\bCLF-C0[1-9]\b",
    "Azure AZ-900": r"\bAZ[- ]?900\b|Microsoft\s+Certified\s*:\s*Azure\s+Fundamentals",
    "Azure AZ-104": r"\bAZ[- ]?104\b|Microsoft\s+Certified\s*:\s*Azure\s+Administrator(?:\s+Associate)?",
    "Azure AZ-305": r"\bAZ[- ]?305\b|Microsoft\s+Certified\s*:\s*Azure\s+Solutions\s+Architect\s+Expert",
    "Certified Kubernetes Administrator (CKA)": r"\bCKA\b|Certified\s+Kubernetes\s+Administrator",
    "Certified Kubernetes Application Developer (CKAD)": r"\bCKAD\b|Certified\s+Kubernetes\s+Application\s+Developer",
    "Project Management Professional (PMP)": r"\bPMP\b|Project\s+Management\s+Professional(?:\s+certification)?",
    "Certified ScrumMaster (CSM)": r"Certified\s+Scrum\s*Master|\bCSM\s+(?:certification|certificate)\b",
    "Professional Scrum Master (PSM)": r"Professional\s+Scrum\s+Master|\bPSM\s*(?:I{1,3}|[123]|certification|certificate)\b",
    "CompTIA Security+": r"(?:CompTIA\s+)?\bSecurity\s*\+",
    "CISSP": r"\bCISSP\b|Certified\s+Information\s+Systems\s+Security\s+Professional",
    "ITIL certification": r"ITIL\s+(?:[vV]?\d\s+)?(?:Foundation|certified|certification|certificate)|(?:certified|certification\s+in)\s+ITIL",
}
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
    # Keep the same clause, including a nearby heading for line-list entries.
    left = max(text.rfind("\n", 0, match.start()), text.rfind(";", 0, match.start()), text.rfind(". ", 0, match.start())) + 1
    ends = [end for marker in ("\n", ";", ". ") if (end := text.find(marker, match.end())) >= 0]
    right = min(ends) if ends else len(text)
    clause = text[left:right]
    relative = match.start() - left
    if _NEGATED.search(clause):
        return "not_required", clause.strip()[:280]
    required = list(_REQUIRED.finditer(clause))
    preferred = list(_PREFERRED.finditer(clause))
    if required or preferred:
        marks = [(abs(item.start() - relative), "required") for item in required] + [(abs(item.start() - relative), "preferred") for item in preferred]
        return min(marks)[1], clause.strip()[:280]
    previous = text[max(0, left - 350):left].splitlines()
    for line in reversed(previous[-4:]):
        if len(line.strip()) <= 100:
            if _PREFERRED.search(line):
                return "preferred", clause.strip()[:280]
            if _REQUIRED.search(line):
                return "required", clause.strip()[:280]
    return "unspecified", clause.strip()[:280]


def _mentions(text, pattern):
    mentions = [_context_status(text, match) for match in pattern.finditer(text)]
    if not mentions:
        return None
    for label in ("required", "preferred", "unspecified", "not_required"):
        for status, snippet in mentions:
            if status == label:
                return status, snippet
    return None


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
                    connection.execute("UPDATE public_jobs SET title=?,company=?,location=?,work_mode=?,description=?,description_truncated=?,skills=?,last_seen=?,posted_at=?,deadline=? WHERE id=?", (title, company, location, mode or old["work_mode"], description, int(truncated), json.dumps(skills), now, posted or old["posted_at"], deadline or old["deadline"], identity))
                    stats["updated"] += 1
                else:
                    identity = "market-" + hashlib.sha256(identities[0].encode()).hexdigest()[:24]
                    connection.execute("INSERT INTO public_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (identity, title, company, location, mode, description, int(truncated), json.dumps(skills), url, now, now, posted, deadline))
                    stats["added"] += 1
                for alias in identities:
                    connection.execute("INSERT INTO public_job_sources VALUES (?,?,?,?,?,?) ON CONFLICT(identity) DO UPDATE SET last_seen=excluded.last_seen", (alias, identity, portal, url, now, now))
        return stats

    def upsert(self, jobs, source="", fetched_at=None):
        return self.record_jobs(jobs, source, fetched_at)

    def report(self, positions=None, locations=None, skills=None, certifications=None, days=90, location_matcher=None, now=None):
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
            text = job["description"]
            if len(job_examples) < 8:
                job_examples.append({"job_id": job["id"], "title": job["title"], "company": job["company"], "location": job["location"], "url": job["url"], "snippet": text[:400]})
            observed = set(extract_skills(text)) | set(json.loads(job["skills"]))
            for skill in observed:
                pattern = _SKILL_PATTERNS.get(skill) or re.compile(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", re.I)
                mention = _mentions(text, pattern) or ("unspecified", "Explicit skill listed by the public source; context unavailable.")
                self._add_demand(demand, skill, job, mention)
            for cert, pattern in _CERT_PATTERNS.items():
                mention = _mentions(text, pattern)
                if mention:
                    self._add_demand(cert_demand, cert, job, mention)
        denominator = len(matched)
        skills_rows = self._demand_rows(demand, denominator, "skill", lambda name: None if candidate_skills is None else name not in candidate_skills)
        cert_rows = self._demand_rows(cert_demand, denominator, "certification", lambda name: None if candidate_cert_text is None else not _CERT_PATTERNS[name].search(candidate_cert_text))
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
                recommendations.append({"kind": kind, "name": row[field], "jobs": row["jobs"], "percent": row["percent"], "required_jobs": row["required_jobs"], "preferred_jobs": row["preferred_jobs"], "not_evidenced": True, "action": action, "evidence_job_ids": [entry["job_id"] for entry in row["examples"]]})
        recommendations.sort(key=lambda row: (-row["required_jobs"], -row["jobs"], row["kind"], row["name"]))
        return {"sample": {"jobs": denominator, "denominator": denominator, "portals": [{"portal": portal, "jobs": count} for portal, count in sorted(portals.items())], "first_seen": min((row["first_seen"] for row in matched), default=None), "last_seen": max((row["last_seen"] for row in matched), default=None), "generated_at": _timestamp(current), "days": days, "positions": positions, "locations": locations, "matched_positions": sorted(set(row["title"] for row in matched))[:30], "scope": "retrieved_public_postings", "limitations": limitations, "retrieval_coverage": {"stored_in_window": len(rows), "matching_jobs": denominator, "with_description": denominator - missing_description, "truncated_descriptions": truncated, "unknown_publication_dates": unknown_date, "capped": capped}}, "skill_demand": skills_rows, "certification_demand": cert_rows, "recommendations": recommendations[:12], "job_examples": job_examples}

    @staticmethod
    def _add_demand(container, name, job, mention):
        status, snippet = mention
        row = container.setdefault(name, {"jobs": 0, "required_jobs": 0, "preferred_jobs": 0, "unspecified_jobs": 0, "not_required_jobs": 0, "examples": []})
        row["jobs"] += 1
        row[{"required": "required_jobs", "preferred": "preferred_jobs", "unspecified": "unspecified_jobs", "not_required": "not_required_jobs"}[status]] += 1
        if len(row["examples"]) < 3:
            row["examples"].append({"job_id": job["id"], "title": job["title"], "url": job["url"], "snippet": snippet, "classification": status})

    @staticmethod
    def _demand_rows(container, denominator, field, missing):
        result = [{field: name, **row, "percent": round(100 * row["jobs"] / denominator, 1) if denominator else 0, "not_evidenced": missing(name)} for name, row in container.items()]
        return sorted(result, key=lambda row: (-row["jobs"], -row["required_jobs"], row[field]))


def resume_evaluation(profile, parsed, raw_text, market_report=None, target_job=None):
    """A transparent local text assessment, with no ATS acceptance prediction."""
    profile = profile if isinstance(profile, dict) else {}
    parsed = parsed if isinstance(parsed, dict) else {}
    text = str(raw_text or "")[:200_000]
    sections = split_sections(text)
    words = text.split()
    unknown = not text.strip()
    issues, strengths, dimensions = [], [], []
    def dimension(key, label, score, maximum, finding):
        dimensions.append({"key": key, "label": label, "score": score, "maximum": maximum, "status": "unknown" if score is None else "review" if score < maximum else "good", "finding": finding})
        if score is not None and score < maximum:
            issues.append({"section": label, "issue": finding, "suggestion": {"readability": "Use a text-based CV and review extracted text in reading order.", "sections": "Use explicit Summary, Experience/Projects, Skills and Education headings where relevant.", "evidence": "Add concrete, truthful responsibilities and project examples with dates where applicable.", "outcomes": "Add verified outcomes, measures or deliverables to existing work/project bullets when available.", "contact": "Keep a readable contact method in the original CV; contact values stay private.", "skills": "List the skills you can substantiate and connect them to work or projects."}[key]})
    if unknown:
        for key, label, maximum in (("readability", "Readable extracted text", 20), ("sections", "Clear sections", 20), ("evidence", "Experience/project evidence", 20), ("outcomes", "Concrete outcomes", 15), ("contact", "Contact presence", 10), ("skills", "Explicit skills", 15)):
            dimension(key, label, None, maximum, "Original CV text is unavailable; this check is unknown.")
    else:
        corrupted = bool(re.search(r"\(cid:\d+\)|�", text))
        dimension("readability", "Readable extracted text", 20 if len(words) >= 80 and not corrupted else 10 if len(words) >= 20 and not corrupted else 0, 20, "Extracted text is substantial and has no common extraction-error markers." if len(words) >= 80 and not corrupted else "Text is short or contains extraction-error markers; review the original document.")
        present = [key for key in ("summary", "experience", "skills", "education") if sections.get(key)]
        if "experience" not in present and sections.get("projects"):
            present.append("projects")
        dimension("sections", "Clear sections", len(present) * 5, 20, "Detected sections: " + (", ".join(present) or "no recognised section headings") + ".")
        experience = "\n".join(sections.get(key, "") for key in ("experience", "projects"))
        evidence_lines = [line for line in experience.splitlines() if len(line.split()) >= 6]
        has_dates = bool(re.search(r"\b(?:19|20)\d{2}\b|\b(?:present|current)\b|حالي|الآن|الان", experience, re.I))
        dimension("evidence", "Experience/project evidence", (10 if evidence_lines else 0) + (10 if has_dates else 0), 20, f"Found {len(evidence_lines)} substantial experience/project lines; dated evidence {'is present' if has_dates else 'was not identified'}.")
        outcomes = [line for line in evidence_lines if re.search(r"\b\d+(?:[.,]\d+)?\s*(?:%|users|customers|hours|minutes|projects|teams|million|thousand)\b|\b(?:reduced|increased|improved|delivered|launched|saved|built|implemented|published)\b|خفض|زيادة|زادت|حسنت|تحسين|أطلقت|اطلقت|نفذت|طورت", line, re.I)]
        dimension("outcomes", "Concrete outcomes", 15 if len(outcomes) >= 2 else 8 if outcomes else 0, 15, f"Found {len(outcomes)} work/project lines with a concrete deliverable, outcome verb or measure. These facts are not independently verified.")
        has_contact = bool(_EMAIL.search(text) or re.search(r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)", sections.get("header", "")))
        dimension("contact", "Contact presence", 10 if has_contact else 0, 10, "A contact method is visible in the source text." if has_contact else "A contact method was not detected in the source text.")
        cv_skills = set(extract_skills(text)) | {canonical_skill(item) for item in _strings(parsed.get("skills"), 100)}
        dimension("skills", "Explicit skills", 15 if cv_skills and sections.get("skills") else 8 if cv_skills else 0, 15, f"Detected {len(cv_skills)} named skills; {'a Skills section is present' if sections.get('skills') else 'a Skills section was not identified'}.")
        strengths = [item["label"] for item in dimensions if item["status"] == "good"]
    keyword_coverage = {"covered": [], "missing": [], "denominator": 0, "source": None}
    if target_job and isinstance(target_job, dict):
        target_text = str(target_job.get("description") or target_job.get("desc") or "")
        demanded = set(extract_skills(target_text)) | {canonical_skill(item) for item in _strings(target_job.get("skills"), 100)}
        confirmed = set(extract_skills(text)) | {canonical_skill(item) for item in _strings(parsed.get("skills"), 100)}
        keyword_coverage = {"covered": sorted(demanded & confirmed), "missing": sorted(demanded - confirmed) if not unknown else [], "denominator": len(demanded), "source": "target_posting", "status": "unknown" if unknown else "assessed"}
    assessed = [item for item in dimensions if item["score"] is not None]
    return {"method": "local_text_heuristics_v1", "score": sum(item["score"] for item in assessed) if assessed else None, "maximum": 100, "dimensions": dimensions, "summary": "Original CV text is unavailable; text quality checks are unknown." if unknown else "Local quality checks describe the extracted CV text. Review findings against your original document.", "strengths": strengths, "issues": issues, "keyword_coverage": keyword_coverage, "market_gaps": (market_report or {}).get("recommendations", [])[:8], "cautions": ["This heuristic quality score is not an ATS acceptance score or a hiring probability.", "The check cannot assess the original PDF layout, visual reading order or employer-specific ATS behaviour.", "A missing keyword or credential means not evidenced in this CV, not a proven lack of ability.", "The parser may miss unfamiliar skills, section headings or languages; review the source CV."], "text_available": not unknown}
