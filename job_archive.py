"""أرشيف الوظائف الدائم — يحفظ كل وظيفة عُرضت في المنصة للتحليل المستقبلي.

لماذا: الإعلانات تنتهي وتُحذف من البوابات، فتضيع معها معرفة «ما يطلبه السوق».
هذا الأرشيف يحفظ الوظيفة كما رآها المستخدم (بوصفها الكامل) ويستخرج متطلباتها
(المهارات، الشهادات، الدرجات العلمية، سنوات الخبرة، اللغات) ليصبح سؤال
«ما أكثر المهارات المطلوبة؟» قابلاً للإجابة لاحقاً.

لا يُعرض للمستخدم: يُكتب من مسار البحث فقط، ويُقرأ عبر أدوات التحليل في ops/.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from cv_parser import extract_skills

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id       TEXT PRIMARY KEY,
    portal       TEXT,
    title        TEXT,
    company      TEXT,
    location     TEXT,
    country      TEXT,
    city         TEXT,
    description  TEXT,
    url          TEXT,
    posted_date  TEXT,
    deadline     TEXT,
    work_mode    TEXT,
    salary       TEXT,
    skills       TEXT,
    fit_score    INTEGER,
    ai_score     INTEGER,
    first_seen_at TEXT,
    last_seen_at  TEXT,
    last_verified_at TEXT,
    seen_count    INTEGER DEFAULT 1,
    query_text    TEXT,
    raw           TEXT,
    is_duplicate  INTEGER DEFAULT 0,
    duplicate_of  TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_portal   ON jobs(portal);
CREATE INDEX IF NOT EXISTS idx_jobs_country  ON jobs(country);
CREATE INDEX IF NOT EXISTS idx_jobs_lastseen ON jobs(last_seen_at);

CREATE TABLE IF NOT EXISTS job_requirements (
    job_id TEXT NOT NULL,
    kind   TEXT NOT NULL,      -- skill | certificate | degree | experience | language
    value  TEXT NOT NULL,
    PRIMARY KEY (job_id, kind, value)
);
CREATE INDEX IF NOT EXISTS idx_req_kind ON job_requirements(kind, value);
"""

# ── الشهادات المهنية الشائعة (تُستخرج من الوصف للتحليل) ──────────────────
CERTIFICATES = [
    (r"\bPMP\b", "PMP"), (r"\bPMI\b", "PMI"), (r"\bCAPM\b", "CAPM"),
    (r"\bCPA\b", "CPA"), (r"\bACCA\b", "ACCA"), (r"\bCMA\b", "CMA"),
    (r"\bCIMA\b", "CIMA"), (r"\bCFA\b", "CFA"), (r"\bCIA\b", "CIA"),
    (r"\bSOCPA\b", "SOCPA"), (r"\bCISA\b", "CISA"), (r"\bCISSP\b", "CISSP"),
    (r"\bCEH\b", "CEH"), (r"\bCCNA\b", "CCNA"), (r"\bCCNP\b", "CCNP"),
    (r"\bSHRM\b", "SHRM"), (r"\bCIPD\b", "CIPD"), (r"\bPHR\b", "PHR"),
    (r"\bITIL\b", "ITIL"), (r"\bSix\s+Sigma\b", "Six Sigma"),
    (r"\bScrum\s+Master\b", "Scrum Master"), (r"\bCSM\b", "CSM"),
    (r"\bNEBOSH\b", "NEBOSH"), (r"\bOSHA\b", "OSHA"),
    (r"\bAWS\s+Certified\b", "AWS Certified"),
    (r"\bAzure\s+(?:Certified|Administrator|Solutions)\b", "Azure Certified"),
    (r"\bGoogle\s+Cloud\s+(?:Certified|Professional)\b", "Google Cloud Certified"),
    (r"\bCKA\b", "CKA"), (r"\bCKS\b", "CKS"), (r"\bTerraform\s+Associate\b", "Terraform Associate"),
    (r"\bIELTS\b", "IELTS"), (r"\bTOEFL\b", "TOEFL"), (r"\bSTEP\b", "STEP"),
    (r"\bMicrosoft\s+Certified\b", "Microsoft Certified"), (r"\bMCSA\b", "MCSA"), (r"\bMCSE\b", "MCSE"),
    (r"\bAdobe\s+Certified\b", "Adobe Certified"),
    (r"\bCFPS\b", "CFPS"), (r"\bLEED\b", "LEED"), (r"\bPMP\b", "PMP"),
]

DEGREES = [
    (r"\bph\.?\s?d\b|\bdoctorate\b|دكتوراه", "PhD"),
    (r"\bmaster'?s?\b|\bmba\b|\bm\.?sc\b|\bmsc\b|ماجستير", "Master"),
    (r"\bbachelor'?s?\b|\bb\.?sc\b|\bbsc\b|\bb\.?a\b|بكالوريوس", "Bachelor"),
    (r"\bdiploma\b|\bassociate\s+degree\b|دبلوم", "Diploma"),
]

_EXPERIENCE_RE = re.compile(
    r"(?<![\w.])(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*(?:\+)?\s*(?:years?|yrs?|سنوات|سنة)",
    re.IGNORECASE,
)
_LANGUAGE_WORDS = {
    "Arabic": r"\barabic\b|العربية|عربي",
    "English": r"\benglish\b|الإنجليزية|انجليزي|إنجليزي",
    "French": r"\bfrench\b|الفرنسية",
    "German": r"\bgerman\b|الألمانية",
}


def _norm_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(str(item) for item in value)
    return str(value)


def extract_requirements(title: str, description: str, skills=None) -> dict[str, list[str]]:
    """يستخرج متطلبات الوظيفة للتحليل: مهارات، شهادات، درجات، خبرة، لغات."""
    text = f"{_norm_text(title)}\n{_norm_text(description)}"
    out: dict[str, list[str]] = {"skill": [], "certificate": [], "degree": [], "experience": [], "language": []}

    # المهارات: من الحقول المنظمة إن وُجدت، ومن الوصف بالمصنّف المعياري (233 مهارة)
    found = {str(s).strip().lower() for s in (skills or []) if str(s).strip()}
    found |= set(extract_skills(text))
    out["skill"] = sorted(found)

    upper = text
    for pattern, name in CERTIFICATES:
        if re.search(pattern, upper, re.IGNORECASE):
            if name not in out["certificate"]:
                out["certificate"].append(name)

    for pattern, name in DEGREES:
        if re.search(pattern, text, re.IGNORECASE) and name not in out["degree"]:
            out["degree"].append(name)

    years = set()
    for match in _EXPERIENCE_RE.finditer(text):
        for group in match.groups():
            if group and group.isdigit() and 0 < int(group) <= 40:
                years.add(int(group))
    out["experience"] = [str(y) for y in sorted(years)][:4]

    for name, pattern in _LANGUAGE_WORDS.items():
        if re.search(pattern, text, re.IGNORECASE):
            out["language"].append(name)

    return out


def required_years(text: str) -> int:
    """أقل عدد سنوات خبرة مطلوب صراحةً في نص الإعلان (0 إن لم يُذكر)."""
    years = []
    for match in _EXPERIENCE_RE.finditer(text or ""):
        for group in match.groups():
            if group and group.isdigit() and 0 < int(group) <= 40:
                years.append(int(group))
    return min(years) if years else 0


class JobArchive:
    """أرشيف SQLite دائم لكل وظيفة عُرضت. الكتابة idempotent بالتحديد على job_id."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(SCHEMA)
            columns = {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
            for name, declaration in (("is_duplicate", "INTEGER DEFAULT 0"), ("duplicate_of", "TEXT"), ("last_verified_at", "TEXT")):
                if name not in columns:
                    con.execute(f"ALTER TABLE jobs ADD COLUMN {name} {declaration}")
            con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_duplicate ON jobs(is_duplicate)")

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        return con

    def record(self, jobs, query_text: str = "") -> int:
        """يحفظ/يحدّث الوظائف المعروضة. يرجّع عدد الوظائف المكتوبة."""
        if not jobs:
            return 0
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        written = 0
        with self._connect() as con:
            for job in jobs:
                if not isinstance(job, dict):
                    continue
                job_id = str(job.get("id") or job.get("jobAdId") or job.get("slug") or job.get("job_id") or job.get("bookmark_id") or "").strip()
                if not job_id:
                    continue
                description = _norm_text(job.get("description") or job.get("desc") or "")
                title = _norm_text(job.get("title"))
                skills = job.get("skills") if isinstance(job.get("skills"), list) else []
                location = _norm_text(job.get("location"))
                country, _ = _split_location(location)
                city = extract_city(location, title, description)

                con.execute(
                    """INSERT INTO jobs (job_id, portal, title, company, location, country, city,
                           description, url, posted_date, deadline, work_mode, salary, skills,
                           fit_score, ai_score, first_seen_at, last_seen_at, last_verified_at, seen_count, query_text, raw)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)
                       ON CONFLICT(job_id) DO UPDATE SET
                           last_seen_at = excluded.last_seen_at,
                           last_verified_at = excluded.last_verified_at,
                           seen_count   = jobs.seen_count + 1,
                           ai_score     = COALESCE(excluded.ai_score, jobs.ai_score),
                           fit_score    = COALESCE(excluded.fit_score, jobs.fit_score),
                           -- لا نُفقد وصفاً غنياً بوصف أقصر وصل لاحقاً
                           description  = CASE WHEN LENGTH(COALESCE(excluded.description,''))
                                                > LENGTH(COALESCE(jobs.description,''))
                                          THEN excluded.description ELSE jobs.description END,
                           city = CASE WHEN TRIM(COALESCE(jobs.city,'')) = '' THEN excluded.city ELSE jobs.city END,
                           company = CASE WHEN TRIM(COALESCE(jobs.company,'')) = '' THEN excluded.company ELSE jobs.company END,
                           skills       = CASE WHEN LENGTH(COALESCE(excluded.skills,'')) > LENGTH(COALESCE(jobs.skills,''))
                                          THEN excluded.skills ELSE jobs.skills END""",
                    (
                        job_id, _norm_text(job.get("portal"))[:40], title[:400],
                        (_norm_text(job.get("company")).strip() or extract_company(title))[:300], location[:300], country, city,
                        description[:20000], _norm_text(job.get("url"))[:1000],
                        _norm_text(job.get("date") or job.get("posted_date"))[:40],
                        _norm_text(job.get("deadline"))[:40], _norm_text(job.get("work_mode"))[:40],
                        _norm_text(job.get("salary"))[:200], json.dumps(skills[:80], ensure_ascii=False),
                        job.get("fit_score") if isinstance(job.get("fit_score"), int) else None,
                        job.get("ai_score") if isinstance(job.get("ai_score"), int) else None,
                        now, now, now, query_text[:300],
                        json.dumps(_raw_subset(job), ensure_ascii=False)[:8000],
                    ),
                )
                reqs = extract_requirements(title, description, skills)
                for kind, values in reqs.items():
                    for value in values:
                        con.execute(
                            "INSERT OR IGNORE INTO job_requirements (job_id, kind, value) VALUES (?,?,?)",
                            (job_id, kind, str(value)[:120]),
                        )
                written += 1
        return written

    def mark_verified(self, job_id):
        """Record a successful source visit without changing observation history."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as con:
            con.execute("UPDATE jobs SET last_verified_at=? WHERE job_id=?", (now, str(job_id)))
        return now

    def search_flags(self):
        with self._connect() as con:
            return {row["job_id"]: dict(row) for row in con.execute(
                "SELECT job_id,is_duplicate,last_seen_at,last_verified_at,deadline FROM jobs")}

    def dedupe_mark(self) -> dict:
        """Mark repeated title/company/place records without removing any history.

        Prefer original portals, then description length, then the older record.
        Blank employers/titles never constitute a duplicate identity.
        """
        groups = {}
        with self._connect() as con:
            for row in con.execute("SELECT * FROM jobs"):
                title = _identity(row["title"])
                company = _identity(row["company"])
                place_text = row["city"] or row["location"]
                place = _identity(extract_city(place_text) or place_text)
                if title and company and company not in _GENERIC_COMPANIES:
                    groups.setdefault((title, company, place), []).append(row)
            con.execute("UPDATE jobs SET is_duplicate=0, duplicate_of=NULL WHERE is_duplicate=1 OR duplicate_of IS NOT NULL")
            marked = grouped = 0
            for rows in groups.values():
                if len(rows) < 2:
                    continue
                grouped += 1
                winner = min(rows, key=lambda r: (
                    -PORTAL_AUTHORITY.get((r["portal"] or "").lower(), 0),
                    -len(r["description"] or ""), r["first_seen_at"] or "", r["job_id"]))
                for row in rows:
                    if row["job_id"] != winner["job_id"]:
                        con.execute("UPDATE jobs SET is_duplicate=1, duplicate_of=? WHERE job_id=?",
                                    (winner["job_id"], row["job_id"]))
                        marked += 1
        return {"groups": grouped, "marked": marked}

    def stats(self, include_duplicates: bool = False) -> dict:
        where = "" if include_duplicates else " WHERE COALESCE(is_duplicate,0)=0"
        with self._connect() as con:
            total = con.execute("SELECT COUNT(*) FROM jobs" + where).fetchone()[0]
            portals = con.execute(
                "SELECT portal, COUNT(*) n FROM jobs" + where + " GROUP BY portal ORDER BY n DESC").fetchall()
            countries = con.execute(
                "SELECT country, COUNT(*) n FROM jobs WHERE country <> '' AND (? OR COALESCE(is_duplicate,0)=0) GROUP BY country ORDER BY n DESC LIMIT 10", (include_duplicates,)).fetchall()
            return {
                "total_jobs": total,
                "requirements": con.execute("SELECT COUNT(*) FROM job_requirements WHERE job_id IN (SELECT job_id FROM jobs" + where + ")").fetchone()[0],
                "by_portal": [dict(r) for r in portals],
                "top_countries": [dict(r) for r in countries],
                "first_seen": (con.execute("SELECT MIN(first_seen_at) FROM jobs" + where).fetchone()[0] or ""),
                "last_seen": (con.execute("SELECT MAX(last_seen_at) FROM jobs" + where).fetchone()[0] or ""),
            }

    def top(self, kind: str, limit: int = 25, include_duplicates: bool = False) -> list[dict]:
        """أكثر المتطلبات تكراراً (kind: skill | certificate | degree | experience | language)."""
        with self._connect() as con:
            rows = con.execute(
                """SELECT value, COUNT(*) n FROM job_requirements
                   WHERE kind = ? AND (? OR job_id IN (SELECT job_id FROM jobs WHERE COALESCE(is_duplicate,0)=0))
                   GROUP BY value ORDER BY n DESC, value LIMIT ?""",
                (kind, include_duplicates, limit),
            ).fetchall()
            return [dict(r) for r in rows]


def _raw_subset(job: dict) -> dict:
    """يحفظ الحقول المفيدة فقط (لا وصف ضخم مكرر)."""
    keys = ("id", "portal", "title", "company", "location", "url", "date", "deadline",
            "work_mode", "salary", "fit_score", "ai_score", "ai_band", "seniority", "matched_skills")
    return {key: job.get(key) for key in keys if key in job}


_SA_CITIES = ("riyadh", "jeddah", "makkah", "mecca", "madinah", "medina", "dammam",
              "khobar", "dhahran", "abha", "tabuk", "buraydah", "taif", "jubail")


def _split_location(location: str) -> tuple[str, str]:
    """يحوّل 'Riyadh, Riyadh, Saudi Arabia' إلى ('sa', 'Riyadh')."""
    text = (location or "").lower()
    country = "sa" if ("saudi" in text or "السعودية" in text or "k.s.a" in text) else ""
    city = ""
    if country:
        for name in _SA_CITIES:
            if name in text:
                city = name.capitalize()
                break
    return country, city


# Stable English city names; Arabic and transliteration variants share one identity.
_CITY_ALIASES = {
    "Riyadh": ("riyadh", "الرياض"), "Jeddah": ("jeddah", "jiddah", "جدة", "جده"),
    "Makkah": ("makkah", "mecca", "مكة", "مكة المكرمة"),
    "Madinah": ("madinah", "medina", "المدينة المنورة", "المدينة"),
    "Dammam": ("dammam", "damam", "الدمام"), "Khobar": ("khobar", "الخبر"),
    "Dhahran": ("dhahran", "الظهران"), "Abha": ("abha", "أبها", "ابها"),
    "Tabuk": ("tabuk", "تبوك"), "Buraydah": ("buraydah", "buraidah", "بريدة"),
    "Taif": ("taif", "الطائف"), "Jubail": ("jubail", "الجبيل"),
    "Qatif": ("qatif", "القطيف"), "Yanbu": ("yanbu", "ينبع"),
    "Hail": ("hail", "ha'il", "حائل"), "Jazan": ("jazan", "jizan", "جازان", "جيزان"),
    "Najran": ("najran", "نجران"), "Al Ahsa": ("al ahsa", "al-ahsa", "الأحساء", "الاحساء", "hofuf", "الهفوف"),
    "Khamis Mushait": ("khamis mushait", "خميس مشيط"), "Baha": ("baha", "الباحة"),
    "Hafar Al Batin": ("hafar al batin", "حفر الباطن"), "Al Kharj": ("al kharj", "الخرج"),
    "Dubai": ("dubai", "دبي"), "Abu Dhabi": ("abu dhabi", "أبوظبي", "أبو ظبي", "ابوظبي"),
    "Sharjah": ("sharjah", "الشارقة"), "Ajman": ("ajman", "عجمان"),
    "Al Ain": ("al ain", "العين"), "Fujairah": ("fujairah", "الفجيرة"),
    "Ras Al Khaimah": ("ras al khaimah", "رأس الخيمة"),
    "Doha": ("doha", "الدوحة"), "Manama": ("manama", "المنامة"),
    "Kuwait City": ("kuwait city", "مدينة الكويت"), "Muscat": ("muscat", "مسقط"),
    "Salalah": ("salalah", "صلالة"), "Sohar": ("sohar", "صحار"),
}
_CITY_PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(
    re.escape(alias) for alias in sorted(
        (a for aliases in _CITY_ALIASES.values() for a in aliases), key=len, reverse=True)) + r")(?!\w)", re.I)
_CITY_CANONICAL = {a.casefold(): city for city, aliases in _CITY_ALIASES.items() for a in aliases}
_GENERIC_COMPANIES = {"jobs", "careers", "company", "وظائف", "job", "career"}
PORTAL_AUTHORITY = {"jadarat": 4, "linkedin": 3, "bayt": 2, "freehire": 1, "tanqeeb": 0}


def extract_city(location: str = "", title: str = "", description: str = "") -> str:
    for text in (location, title, description):
        match = _CITY_PATTERN.search(_norm_text(text))
        if match:
            return _CITY_CANONICAL[match.group().casefold()]
    return ""


def extract_company(title: str) -> str:
    parts = re.split(r"\s+at\s+|\s*\|\s*|\s+[-–—]\s+", _norm_text(title), flags=re.I)
    for candidate in reversed(parts[1:]):
        candidate = candidate.strip(" .,:;–—-")
        words = set(re.findall(r"\w+", re.sub(r"[\u064b-\u065f]", "", candidate.casefold())))
        if (candidate and words and not words <= _GENERIC_COMPANIES
                and not words & {"jobs", "job", "career", "careers", "وظائف", "وظيفة",
                                     "tanqeeb", "تنقيب", "bayt", "linkedin",
                                     "remote", "required", "emea", "vp", "make", "منسق", "national", "nationals",
                                     "engineer", "engineering", "designer", "specialist", "manager",
                                     "officer", "coordinator", "assistant", "clerk", "representative",
                                     "training", "internship", "tamheer", "track", "program",
                                     "مهندس", "مهندسة", "مندوب", "موظف", "مبيعات", "تدريب", "مصفف"}
                and not re.search(r"(?i)\b(?:job details|co.op|saudi nationals|compliance|collections|mechanical|financial and administrative|dental and esthetic|bot detection)\b", candidate)
                and not extract_city(candidate) and len(candidate) <= 300):
            return candidate
    return ""


def _identity(value) -> str:
    return " ".join(re.findall(r"\w+", _norm_text(value).casefold()))
