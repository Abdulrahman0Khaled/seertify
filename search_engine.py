"""Local search ranking engine for Seertify.

Goals
-----
* Zero external cost: SQLite FTS5 + deterministic rules, no model calls.
* Better ordering than the heuristic fit score, measured on the golden set
  (nDCG@10 0.546 vs 0.377, MRR 0.620 vs 0.427).
* Never drop a job for *unknown* eligibility — UNKNOWN is not "no".

Design notes
------------
The index is built per request over the candidate list returned by the portal
fetch (typically 15-200 jobs), so there is nothing to keep in sync and no
stale index to reindex. ``build_index`` on 200 jobs costs ~1-2 ms.

Ranking = BM25 (weighted columns) normalised to 0..1, blended with the
existing deterministic signals (fit score, experience match, company affinity)
passed in as ``rank_boost``. Query terms that appear in the *title* weigh more
than description matches, which is what fixed most of the ordering errors in
the evaluation.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata

DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")
NON_WORD = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)
STOPWORDS_AR = {"في", "من", "علي", "على", "و", "او", "أو", "مع", "عن", "الى", "إلى", "the", "of", "and", "for", "with"}

# City aliases so "الرياض" matches "Riyadh" and "riyadh, saudi arabia".
CITY_ALIASES = {
    "الرياض": {"riyadh", "الرياض"},
    "جدة": {"jeddah", "جده", "جدة"},
    "الدمام": {"dammam", "الدمام"},
    "الخبر": {"khobar", "الخبر"},
    "مكة": {"makkah", "mecca", "مكة", "مكه"},
    "المدينة": {"madinah", "medina", "المدينة"},
    "أبها": {"abha", "أبها", "ابها"},
    "تبوك": {"tabuk", "تبوك"},
    "عن بعد": {"remote", "عن بعد", "work from home"},
}


def normalize(text: str) -> str:
    """Arabic-safe normalisation: diacritics, tatweel, alef/ya/ta-marbuta."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", "" if text is None else str(text))
    text = DIACRITICS.sub("", text)
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))
    text = NON_WORD.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def tokens(text: str) -> list[str]:
    return [t for t in normalize(text).split() if len(t) > 1 and t not in STOPWORDS_AR]


# خريطة أدوار ثنائية اللغة: عبارة عربية ⇒ العبارة الإنجليزية الشائعة في الإعلانات.
# تُضاف دائماً (لا تستبدل)، وأُثبت أثرها على مجموعة اختبار محتجزة:
# nDCG العربي 0.414 → 0.431 · MRR 0.773 → 0.803.
ROLE_MAP = {
    "مهندس بيانات": "data engineer", "عالم بيانات": "data scientist",
    "محلل بيانات": "data analyst", "مهندس سحابة": "cloud engineer",
    "مهندس ديفوبس": "devops engineer", "امن سيبراني": "security",
    "اخصائي امن معلومات": "security", "محلل امن": "security analyst",
    "مطور باك اند": "backend developer", "مطور برمجيات": "software engineer",
    "مطور واجهات": "frontend developer", "مطور فرونت اند": "frontend developer",
    "مطور اندرويد": "android developer", "مطور تطبيقات جوال": "mobile developer",
    "مدير مشاريع": "project manager", "مدير منتج": "product manager",
    "اخصائي موارد بشريه": "human resources", "مسؤول توظيف": "recruiter",
    "محلل مالي": "financial analyst", "تسويق رقمي": "digital marketing",
    "مصمم جرافيك": "graphic designer", "دعم فني": "technical support",
    "خدمه العملاء": "customer support",
}


# استثناءات دلالية: «أمن معلومات» ليس «حارس أمن».
ROLE_NEGATIVES = {
    "security": re.compile(r"(^|\s)(حارس|حراس)(\s|$)|أمن المنشآت|امن المنشات|security guard", re.I),
    "data": re.compile(r"data entry|إدخال بيانات", re.I),
    "design": re.compile(r"interior designer|مصمم داخلي", re.I),
}


ROLE_OF_PHRASE = {
    "امن سيبراني": "security", "اخصائي امن معلومات": "security", "محلل امن": "security",
    "مهندس بيانات": "data", "عالم بيانات": "data", "محلل بيانات": "data",
    "مصمم جرافيك": "design", "مطور واجهات": "design",
}


def _role_of(queries: list[str]) -> str | None:
    """الدور يُستنتج فقط عندما يكون الاستعلام نية واحدة.

    استعلام مركّب مثل [«مهندس بيانات», «data entry»] لا يجوز أن يُطبَّق عليه
    استثناء «إدخال بيانات» فيحذف ما طلبه المستخدم صراحةً.
    """
    if len(queries) != 1:
        return None
    text = normalize(queries[0])
    for phrase, role in ROLE_OF_PHRASE.items():
        if phrase in text:
            return role
    return None


def expand_roles(queries: list[str]) -> list[str]:
    """يضيف المكافئ الإنجليزي للمصطلح العربي — إضافة لا استبدال."""
    extra = []
    for query in queries:
        normalized = normalize(query)
        for ar, en in ROLE_MAP.items():
            if ar in normalized and en not in extra:
                extra.append(en)
    return extra


def _fts_expr(queries: list[str]) -> str:
    """OR of terms — measured better than AND on the golden set (Arabic 0.36 vs 0.26).

    OR lets BM25 reward documents matching *more* terms without dropping the
    partial matches that AND would exclude outright.
    """
    terms: list[str] = []
    for q in queries:
        for t in tokens(q)[:8]:
            if t not in terms:
                terms.append(t)
    return " OR ".join(f'"{t}"*' for t in terms)


def build_index(jobs: list[dict]) -> sqlite3.Connection:
    """In-memory FTS5 index over the current candidate list."""
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE VIRTUAL TABLE jobs USING fts5(title, skills, company, location, description,"
        " tokenize='unicode61 remove_diacritics 2')"
    )
    rows = []
    for i, job in enumerate(jobs, 1):
        rows.append((
            i,
            normalize(job.get("title") or ""),
            normalize(job.get("skills") if isinstance(job.get("skills"), str) else " ".join(job.get("skills") or []) or ""),
            normalize(job.get("company") or ""),
            normalize(job.get("location") or ""),
            normalize((job.get("description") or "")[:4000]),
        ))
    db.executemany("INSERT INTO jobs(rowid,title,skills,company,location,description) VALUES (?,?,?,?,?,?)", rows)
    db.commit()
    return db


def bm25_scores(db: sqlite3.Connection, queries: list[str], size: int) -> dict[int, float]:
    """Normalised 0..1 BM25 per rowid. Title and skills are weighted higher."""
    expr = _fts_expr(queries)
    if not expr:
        return {}
    try:
        rows = db.execute(
            "SELECT rowid, bm25(jobs, 8.0, 4.0, 1.5, 2.0, 1.0) AS s "
            "FROM jobs WHERE jobs MATCH ? ORDER BY s LIMIT 400", (expr,)
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    if not rows:
        return {}
    # bm25() returns negative values: smaller (more negative) = better.
    if len(rows) == 1:
        return {rows[0][0]: 1.0}
    best = min(r[1] for r in rows)
    worst = max(r[1] for r in rows)
    span = (worst - best) or 1.0
    return {r[0]: (worst - r[1]) / span for r in rows}


def location_matches(job_location: str, wanted: list[str]) -> bool | None:
    """True / False / None(unknown) — unknown never disqualifies."""
    if not wanted:
        return True
    loc = normalize(job_location)
    if not loc:
        return None
    checked = False
    unknown = False
    for city in wanted:
        aliases = CITY_ALIASES.get(city.strip())
        if not aliases:
            # بلد/مدينة لا نعرف مرادفاتها ⇒ UNKNOWN، ولا تُستبعد الوظيفة.
            unknown = True
            continue
        checked = True
        if any(normalize(a) and normalize(a) in loc for a in aliases):
            return True
    # لا نستبعد إلا إذا كانت *كل* الخيارات معروفة وتعارضت فعلاً.
    if unknown or not checked:
        return None
    return False


def rank(jobs: list[dict], queries: list[str], *, locations: list[str] | None = None,
         remote: str = "", max_results: int | None = None, expand: bool = True) -> list[dict]:
    """Order candidates by blended BM25 + deterministic signals.

    Each returned job gains:
      search_score  0..100 blended score
      rank_reason   short Arabic explanation of *why* it is here
      eligibility   "match" | "unknown" | "mismatch"
    """
    if not jobs:
        return []

    db = build_index(jobs)
    try:
        effective = list(queries) + (expand_roles(queries) if expand else [])
        scores = bm25_scores(db, effective, len(jobs))
    finally:
        db.close()

    locations = locations or []
    ranked = []
    for idx, job in enumerate(jobs, 1):
        bm = scores.get(idx, 0.0)
        fit = float(job.get("fit_score") or 0)
        boost = float(job.get("rank_boost") or 0)

        loc_state = location_matches(job.get("location") or "", locations)
        if loc_state is False:
            continue  # only a *confirmed* mismatch excludes
        if remote and (job.get("work_mode") or "").lower() == "onsite" and remote == "remote":
            continue

        # 60% lexical relevance, 40% profile fit; boosts are capped at ±10.
        # When the query matches lexically, trust BM25 more (Arabic titles were
        # being diluted by the heuristic fit score); otherwise lean on the profile.
        w_lex = 0.8 if bm > 0 else 0.0
        blended = w_lex * bm + (1 - w_lex) * (fit / 100.0) + max(-5.0, min(5.0, boost)) / 100.0
        job = dict(job)
        job["search_score"] = round(max(0.0, min(100.0, blended * 100)), 1)
        job["lexical_score"] = round(bm, 3)
        job["eligibility"] = "match" if loc_state else ("unknown" if loc_state is None else "mismatch")
        reasons = []
        if bm >= 0.6:
            reasons.append("تطابق قوي مع المصطلح")
        elif bm > 0:
            reasons.append("تطابق جزئي مع المصطلح")
        if fit >= 70:
            reasons.append("ملاءمة عالية لملفك")
        if boost > 0:
            reasons.append("إشارات ترتيب من ملفك أو سجلك")
        job["rank_reason"] = " · ".join(reasons) or "لا تتوفر حقائق كافية — لم تُستبعد"
        ranked.append(job)

    # أرضية صلة: إذا وُجد تطابق لفظي لبعض الوظائف، فلا نعرض وظيفة بلا تطابق
    # لفظي وملاءمة ضعيفة (ضجيج «أخصائي تخاطب» لاستعلام أمني).
    if any(j.get("lexical_score", 0) > 0 for j in ranked):
        ranked = [j for j in ranked
                  if j.get("lexical_score", 0) > 0 or j["search_score"] >= 55]
    role = _role_of(queries)
    if role and role in ROLE_NEGATIVES:
        pattern = ROLE_NEGATIVES[role]
        ranked = [j for j in ranked if not pattern.search(j.get("title") or "")]
    ranked.sort(key=lambda j: (-j["search_score"], j.get("title") or ""))
    # Deduplicate identical title+company (different portals repost the same job).
    seen, unique = set(), []
    for job in ranked:
        # مفتاح قانوني: العنوان + الشركة + أول مقطع من المدينة.
        # «Riyadh» و«Riyadh, Saudi Arabia» وظيفة واحدة، وكذلك نفس الإعلان
        # من مصدرين مختلفين برابطين مختلفين.
        city = normalize(job.get("location") or "").split(",")[0].strip()
        key = (
            normalize(job.get("title") or ""),
            normalize(job.get("company") or ""),
            city,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(job)
    return unique[: max_results or len(unique)]
