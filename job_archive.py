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
    seen_count    INTEGER DEFAULT 1,
    query_text    TEXT,
    raw           TEXT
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
                job_id = str(job.get("id") or job.get("job_id") or job.get("bookmark_id") or "").strip()
                if not job_id:
                    continue
                description = _norm_text(job.get("description") or job.get("desc") or "")
                title = _norm_text(job.get("title"))
                skills = job.get("skills") if isinstance(job.get("skills"), list) else []
                location = _norm_text(job.get("location"))
                country, city = _split_location(location)

                con.execute(
                    """INSERT INTO jobs (job_id, portal, title, company, location, country, city,
                           description, url, posted_date, deadline, work_mode, salary, skills,
                           fit_score, ai_score, first_seen_at, last_seen_at, seen_count, query_text, raw)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)
                       ON CONFLICT(job_id) DO UPDATE SET
                           last_seen_at = excluded.last_seen_at,
                           seen_count   = jobs.seen_count + 1,
                           ai_score     = COALESCE(excluded.ai_score, jobs.ai_score),
                           fit_score    = COALESCE(excluded.fit_score, jobs.fit_score),
                           -- لا نُفقد وصفاً غنياً بوصف أقصر وصل لاحقاً
                           description  = CASE WHEN LENGTH(COALESCE(excluded.description,''))
                                                > LENGTH(COALESCE(jobs.description,''))
                                          THEN excluded.description ELSE jobs.description END,
                           skills       = CASE WHEN LENGTH(COALESCE(excluded.skills,'')) > LENGTH(COALESCE(jobs.skills,''))
                                          THEN excluded.skills ELSE jobs.skills END""",
                    (
                        job_id, _norm_text(job.get("portal"))[:40], title[:400],
                        _norm_text(job.get("company"))[:300], location[:300], country, city,
                        description[:20000], _norm_text(job.get("url"))[:1000],
                        _norm_text(job.get("date") or job.get("posted_date"))[:40],
                        _norm_text(job.get("deadline"))[:40], _norm_text(job.get("work_mode"))[:40],
                        _norm_text(job.get("salary"))[:200], json.dumps(skills[:80], ensure_ascii=False),
                        job.get("fit_score") if isinstance(job.get("fit_score"), int) else None,
                        job.get("ai_score") if isinstance(job.get("ai_score"), int) else None,
                        now, now, query_text[:300],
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

    def stats(self) -> dict:
        with self._connect() as con:
            total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            portals = con.execute(
                "SELECT portal, COUNT(*) n FROM jobs GROUP BY portal ORDER BY n DESC").fetchall()
            countries = con.execute(
                "SELECT country, COUNT(*) n FROM jobs WHERE country <> '' GROUP BY country ORDER BY n DESC LIMIT 10").fetchall()
            return {
                "total_jobs": total,
                "requirements": con.execute("SELECT COUNT(*) FROM job_requirements").fetchone()[0],
                "by_portal": [dict(r) for r in portals],
                "top_countries": [dict(r) for r in countries],
                "first_seen": (con.execute("SELECT MIN(first_seen_at) FROM jobs").fetchone()[0] or ""),
                "last_seen": (con.execute("SELECT MAX(last_seen_at) FROM jobs").fetchone()[0] or ""),
            }

    def top(self, kind: str, limit: int = 25) -> list[dict]:
        """أكثر المتطلبات تكراراً (kind: skill | certificate | degree | experience | language)."""
        with self._connect() as con:
            rows = con.execute(
                """SELECT value, COUNT(*) n FROM job_requirements
                   WHERE kind = ? GROUP BY value ORDER BY n DESC, value LIMIT ?""",
                (kind, limit),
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
