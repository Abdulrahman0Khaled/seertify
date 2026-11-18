"""Golden-set evaluation: current local ranking vs FTS5.

* 60 queries (Arabic, English, mixed) across 12 occupational families.
* Relevance labels come from an explicit per-family intent spec (title/skill
  patterns), NOT from either system's output — so neither engine defines truth.
* No network, no LLM, no user data.

Writes /tmp/search_eval.json
"""
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import time
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
CORPUS = ROOT / ".runtime" / "market_corpus.sqlite3"
OUT = Path("/tmp/search_eval.json")

# ---------- intent specs (relevance ground truth) ----------
FAMILIES = {
    "data": ["data engineer", "data scientist", "analytics engineer", "مهندس بيانات", "عالم بيانات", "محلل بيانات", "تحليل بيانات", "analyst"],
    "backend": ["backend developer", "back end", "software engineer", "مطور باك اند", "مطور خلفي", "مهندس برمجيات", "مطور برمجيات", "java", "node"],
    "frontend": ["frontend", "front end", "react", "ui developer", "مطور واجهات", "مطور واجهة", "مطور ويب", "web developer"],
    "mobile": ["mobile developer", "android", "ios", "flutter", "مطور تطبيقات", "مطور موبايل", "مطور اندرويد", "مطور ايفون", "مطور جوال", "آندرويد"],
    "devops": ["devops", "sre", "platform engineer", "cloud engineer", "مهندس سحابة", "مهندس ديفوبس", "مهندس عمليات", "kubernetes"],
    "security": ["security", "cybersecurity", "soc", "penetration", "أمن معلومات", "أمن سيبراني", "محلل أمن", "أمن الشبكات"],
    "hr": ["human resources", "hr ", "recruiter", "talent", "موارد بشرية", "توظيف", "مسؤول توظيف"],
    "finance": ["accountant", "financial analyst", "auditor", "محاسب", "محاسبة", "محلل مالي", "مراجع"],
    "marketing": ["marketing", "digital marketing", "seo", "growth", "تسويق", "تسويق رقمي"],
    "design": ["designer", "ux", "ui/ux", "graphic", "مصمم", "تصميم", "مصمم جرافيك", "مصمم واجهات"],
    "pm": ["project manager", "product manager", "program manager", "مدير مشاريع", "مدير منتج", "إدارة المشاريع"],
    "support": ["customer support", "technical support", "call center", "دعم فني", "دعم العملاء", "خدمة العملاء"],
}

QUERIES = [
    # (family, lang, text, extra filters)
    ("data", "ar", "مهندس بيانات", {}),
    ("data", "ar", "مهندس بيانات اول خبرة", {"years": 5}),
    ("data", "ar", "مهندس بانات", {}),                      # typo
    ("data", "en", "data engineer", {}),
    ("data", "mix", "data engineer python sql", {}),
    ("backend", "ar", "مطور باك اند", {}),
    ("backend", "ar", "مطور برمجيات جافا", {}),
    ("backend", "en", "backend developer", {}),
    ("backend", "mix", "backend node.js api", {}),
    ("backend", "en", "software engineer", {}),
    ("frontend", "ar", "مطور واجهات", {}),
    ("frontend", "en", "react developer", {}),
    ("frontend", "mix", "frontend react typescript", {}),
    ("frontend", "ar", "مطور فرونت اند", {}),
    ("frontend", "en", "ui developer", {}),
    ("mobile", "ar", "مطور تطبيقات جوال", {}),
    ("mobile", "en", "android developer", {}),
    ("mobile", "mix", "flutter dart mobile", {}),
    ("mobile", "en", "ios engineer", {}),
    ("mobile", "ar", "مطور اندرويد", {}),
    ("devops", "ar", "مهندس سحابة", {}),
    ("devops", "en", "devops engineer", {}),
    ("devops", "mix", "kubernetes docker aws", {}),
    ("devops", "en", "site reliability engineer", {}),
    ("devops", "ar", "مهندس ديفوبس", {}),
    ("security", "ar", "أمن سيبراني", {}),
    ("security", "en", "security analyst", {}),
    ("security", "mix", "soc siem incident response", {}),
    ("security", "en", "penetration tester", {}),
    ("security", "ar", "أخصائي أمن معلومات", {}),
    ("hr", "ar", "أخصائي موارد بشرية", {}),
    ("hr", "en", "recruiter", {}),
    ("hr", "mix", "talent acquisition hr", {}),
    ("hr", "ar", "مسؤول توظيف", {}),
    ("hr", "en", "human resources specialist", {}),
    ("finance", "ar", "محاسب", {}),
    ("finance", "en", "accountant", {}),
    ("finance", "mix", "financial analyst ifrs", {}),
    ("finance", "ar", "محلل مالي", {}),
    ("finance", "en", "internal auditor", {}),
    ("marketing", "ar", "تسويق رقمي", {}),
    ("marketing", "en", "digital marketing specialist", {}),
    ("marketing", "mix", "seo sem performance marketing", {}),
    ("marketing", "ar", "أخصائي تسويق", {}),
    ("marketing", "en", "growth manager", {}),
    ("design", "ar", "مصمم جرافيك", {}),
    ("design", "en", "ux designer", {}),
    ("design", "mix", "ui ux figma", {}),
    ("design", "ar", "مصمم واجهات", {}),
    ("design", "en", "graphic designer", {}),
    ("pm", "ar", "مدير مشاريع", {}),
    ("pm", "en", "project manager", {}),
    ("pm", "mix", "scrum agile pmp", {}),
    ("pm", "ar", "مدير منتج", {}),
    ("pm", "en", "program manager", {}),
    ("support", "ar", "دعم فني", {}),
    ("support", "en", "customer support", {}),
    ("support", "mix", "technical support sla", {}),
    ("support", "ar", "خدمة العملاء", {}),
    ("support", "en", "call center agent", {}),
    # eligibility-flavoured cases (location / experience)
    ("data", "ar", "مهندس بيانات الرياض", {"location": "الرياض"}),
    ("devops", "ar", "مهندس سحابة جدة", {"location": "جدة"}),
    ("backend", "en", "backend developer riyadh", {"location": "riyadh"}),
    ("pm", "ar", "مدير مشاريع عن بعد", {"remote": True}),
    ("design", "en", "ux designer remote", {"remote": True}),
]

# طبقة المرادفات/النقل الصوتي — بديل Hybrid بلا نماذج ولا تكلفة
ALIASES = {
    "ديفوبس": ["devops"], "باك": ["backend"], "اند": ["end"], "فرونت": ["frontend"],
    "اندرويد": ["android"], "جافاسكربت": ["javascript"], "سحابة": ["cloud", "aws", "kubernetes"],
    "سيبراني": ["cyber", "security"], "امن": ["security"], "تسويق": ["marketing"],
    "رقمي": ["digital"], "محاسب": ["accountant"], "مراجع": ["auditor"],
    "موارد": ["resources"], "بشرية": ["human"], "مشاريع": ["projects"],
    "منتجات": ["product"], "منتج": ["product"], "تصميم": ["design"],
    "واجهات": ["frontend", "ui"], "بيانات": ["data"], "دعم": ["support"], "فني": ["technical"],
}

AR_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")
ALEF = re.compile("[إأآا]")
YA = re.compile("[ىي]")


def norm(text):
    text = AR_DIACRITICS.sub("", text or "")
    text = ALEF.sub("ا", text)
    text = YA.sub("ي", text)
    return text.lower()


def _tokens(text):
    """كلمات مع إزالة «ال» التعريف حتى لا تختلف «خدمة العملاء» عن «خدمة عملاء»."""
    out = set()
    for w in norm(text).split():
        w = re.sub(r"^ال", "", w)
        w = re.sub(r"[^\w\u0600-\u06FF]", "", w)
        if len(w) > 1:
            out.add(w)
    return out


# مجموعات أدوار ثنائية اللغة: كل مجموعة = وظيفة واحدة بمسمّياتها العربية والإنجليزية.
# الحكم يُبنى على المجموعة المطابقة للاستعلام، فيُعدّ «Data Engineer» مرتبطاً
# باستعلام «مهندس بيانات» — وهو الصحيح في سوق ثنائي اللغة.
ROLE_GROUPS = {
    "data": [["data engineer", "مهندس بيانات"], ["data scientist", "عالم بيانات"],
             ["data analyst", "محلل بيانات", "تحليل بيانات", "analyst"]],
    "backend": [["backend developer", "back end", "مطور باك اند", "مطور خلفي"],
                ["software engineer", "مهندس برمجيات", "مطور برمجيات"], ["java"], ["node"]],
    "frontend": [["frontend", "front end", "مطور واجهات", "مطور واجهة"],
                 ["react"], ["ui developer", "مطور ويب", "web developer"]],
    "mobile": [["android", "مطور اندرويد", "آندرويد"], ["ios", "مطور ايفون"],
               ["flutter"], ["mobile developer", "مطور تطبيقات", "مطور موبايل", "مطور جوال"]],
    "devops": [["devops", "مهندس ديفوبس"], ["cloud engineer", "مهندس سحابة"],
               ["sre", "site reliability"], ["platform engineer"], ["kubernetes"]],
    "security": [["security", "أمن معلومات", "أمن سيبراني", "سيبراني"],
                 ["soc"], ["penetration", "اختبار اختراق"], ["محلل أمن", "security analyst"]],
    "hr": [["human resources", "موارد بشرية"], ["recruiter", "توظيف", "مسؤول توظيف"], ["talent"]],
    "finance": [["accountant", "محاسب", "محاسبة"], ["financial analyst", "محلل مالي"],
                ["auditor", "مراجع", "تدقيق"]],
    "marketing": [["marketing", "تسويق"], ["digital marketing", "تسويق رقمي"],
                  ["seo"], ["growth"]],
    "design": [["designer", "مصمم"], ["ux"], ["ui/ux", "مصمم واجهات"], ["graphic", "جرافيك"]],
    "pm": [["project manager", "مدير مشاريع", "إدارة المشاريع"], ["product manager", "مدير منتج"],
           ["program manager"]],
    "support": [["customer support", "خدمة العملاء", "دعم العملاء"],
                ["technical support", "دعم فني"], ["call center"]],
}


def must_specs(family, query):
    """مجموعة الدور المطابقة للاستعلام — تشمل مسمّياتها العربية والإنجليزية."""
    q = _tokens(query)
    groups = ROLE_GROUPS.get(family)
    if groups:
        best, best_score = None, 0
        for group in groups:
            for spec in group:
                st = _tokens(spec)
                overlap = len(st & q)
                # يكفي تطابق كامل للعبارة، أو كلمتين مشتركتين على الأقل.
                if (st <= q and st) or overlap >= 2:
                    if overlap > best_score:
                        best, best_score = group, overlap
        if best:
            return best
        return [spec for group in groups for spec in group]
    hits = [s for s in FAMILIES[family] if _tokens(s) & q]
    return hits or FAMILIES[family]


def label(family, title, skills, query=""):
    """2 = title clearly in the role family, 1 = skills-adjacent, 0 = unrelated.

    المطابقة على مستوى الكلمات بعد التطبيع (لا substring حرفي) لتفادي أخطاء
    «ال» التعريف واللواحق.
    """
    tt = _tokens(title)
    ss = _tokens(skills or "")
    for spec in must_specs(family, query):
        st = _tokens(spec)
        if st and st <= tt:
            return 2
    for spec in must_specs(family, query):
        st = _tokens(spec)
        if st and st <= ss:
            return 1
    return 0


def dcg(grades):
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(grades))


def run():
    con = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT id, title, company, location, description, skills, work_mode FROM public_jobs"
    ).fetchall()
    con.close()

    # FTS index (isolated, in-memory)
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE VIRTUAL TABLE jobs USING fts5(title, company, location, description, skills, "
        "tokenize='unicode61 remove_diacritics 2')")
    meta = []
    for i, r in enumerate(rows, 1):
        db.execute("INSERT INTO jobs(rowid,title,company,location,description,skills) VALUES (?,?,?,?,?,?)",
                   (i, norm(r[1]), norm(r[2]), norm(r[3]),
                    norm((r[4] or "")[:4000]), norm(r[5] or "")))
        meta.append({"i": i, "id": str(r[0]), "title": r[1], "company": r[2],
                     "location": r[3] or "", "skills": r[5] or "", "mode": r[6] or ""})
    db.commit()

    # current scoring function from the app
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("PLATFORM_BOT_TOKEN", "")
    import web_app  # noqa: E402

    profile_base = {"skills": [], "years_experience": 3, "positions": [], "locations": []}

    results = []
    for qid, (family, lang, text, extra) in enumerate(QUERIES):
        toks = [t for t in norm(text).split() if len(t) > 1]
        expr = " OR ".join(f'"{t}"*' for t in toks)
        expanded = list(toks)
        for t in toks:
            expanded.extend(ALIASES.get(t, []))
        expr_alias = " OR ".join(f'"{t}"*' for t in dict.fromkeys(expanded))

        t0 = time.perf_counter()
        fts_hits = [r[0] for r in db.execute(
            "SELECT rowid FROM jobs WHERE jobs MATCH ? ORDER BY bm25(jobs) LIMIT 200", (expr,))]
        fts_ms = (time.perf_counter() - t0) * 1000

        candidates = [meta[i - 1] for i in fts_hits] or meta[:200]
        profile = dict(profile_base)
        profile["skills"] = toks
        profile["positions"] = [text]

        t0 = time.perf_counter()
        scored = []
        for c in candidates[:200]:
            try:
                fit = web_app.evaluate_job_match(c["title"], c["company"], "", c["skills"],
                                                 profile, c["location"])
                score = fit["score"]
            except Exception:
                score = 0
            scored.append((score, c))
        cur_ms = (time.perf_counter() - t0) * 1000
        cur_top = [c for _, c in sorted(scored, key=lambda x: -x[0])[:10]]
        fts_top = [meta[i - 1] for i in fts_hits[:10]]

        alias_hits = [r[0] for r in db.execute(
            "SELECT rowid FROM jobs WHERE jobs MATCH ? ORDER BY bm25(jobs) LIMIT 200", (expr_alias,))]
        alias_top = [meta[i - 1] for i in alias_hits[:10]]

        # الذراع الثالث: FTS + بوابة أهلية (الموقع/عن بُعد) — كما في التصميم
        gated = []
        for i in fts_hits:
            m = meta[i - 1]
            if extra.get("location") and extra["location"].lower() not in (m["location"] or "").lower():
                continue
            if extra.get("remote") and "remote" not in (m["mode"] or "").lower() and "عن بعد" not in (m["location"] or ""):
                continue
            gated.append(m)
            if len(gated) >= 10:
                break
        fts_gate_top = gated[:10]

        # أحكام الصلة تُحسب لكل الاستعلام مرة واحدة
        corpus_grades = [label(family, m["title"], m["skills"], text) for m in meta]
        total_relevant = sum(1 for g in corpus_grades if g > 0)
        ideal = sorted(corpus_grades, reverse=True)[:10]

        def metrics(top):
            grades = [label(family, c["title"], c["skills"], text) for c in top]
            rel = sum(1 for g in grades if g > 0)
            return {
                # Recall@10: الكل المرتبط في المجموعة هو المقام (تعريف قياسي)
                "recall10": round(rel / max(1, total_relevant), 4),
                "precision10": round(rel / max(1, len(grades)), 4),
                "ndcg10": round(dcg(grades) / max(1e-9, dcg(ideal)), 4),
                # MRR@10 بصلة صارمة: أول نتيجة بدرجة 2
                "mrr": round(next((1 / (i + 1) for i, g in enumerate(grades) if g == 2), 0.0), 4),
                "eligibility_errors": sum(
                    1 for c in top
                    if extra.get("location") and extra["location"].lower() not in (c["location"] or "").lower()
                ),
            }

        results.append({
            "id": qid, "family": family, "lang": lang, "query": text, "filters": extra,
            "current": metrics(cur_top), "fts": metrics(fts_top), "fts_gate": metrics(fts_gate_top),
            "fts_alias": metrics(alias_top),
            "latency": {"fts_ms": round(fts_ms, 2), "current_rank_ms": round(cur_ms, 1),
                        "candidates": len(candidates)},
        })

    def agg(engine, key):
        vals = [r[engine][key] for r in results]
        return round(sum(vals) / len(vals), 4)

    summary = {
        "queries": len(results),
        "current": {k: agg("current", k) for k in ("recall10", "precision10", "ndcg10", "mrr", "eligibility_errors")},
        "fts": {k: agg("fts", k) for k in ("recall10", "precision10", "ndcg10", "mrr", "eligibility_errors")},
        "fts_gate": {k: agg("fts_gate", k) for k in ("recall10", "precision10", "ndcg10", "mrr", "eligibility_errors")},
        "fts_alias": {k: agg("fts_alias", k) for k in ("recall10", "precision10", "ndcg10", "mrr", "eligibility_errors")},
        "latency": {
            "fts_p50": round(statistics.median([r["latency"]["fts_ms"] for r in results]), 2),
            "fts_p95": round(sorted(r["latency"]["fts_ms"] for r in results)[-4], 2),
            "current_rank_p50": round(statistics.median([r["latency"]["current_rank_ms"] for r in results]), 1),
            "current_rank_p95": round(sorted(r["latency"]["current_rank_ms"] for r in results)[-4], 1),
        },
        "by_family": {
            f: {
                "n": sum(1 for r in results if r["family"] == f),
                "current_ndcg": round(sum(r["current"]["ndcg10"] for r in results if r["family"] == f)
                                      / max(1, sum(1 for r in results if r["family"] == f)), 4),
                "fts_ndcg": round(sum(r["fts"]["ndcg10"] for r in results if r["family"] == f)
                                  / max(1, sum(1 for r in results if r["family"] == f)), 4),
            } for f in FAMILIES
        },
        "results": results,
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    run()
