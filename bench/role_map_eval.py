"""Arabic role-name mapping — evaluated on a dev/test split.

Idea: Arabic queries fail not because the token is unknown, but because the
matching postings are titled in English ("Data Engineer") while the query is
"مهندس بيانات". Token-level synonym expansion was rejected earlier (it hurt
nDCG); a curated *role phrase* map is narrower and testable.

Split: odd queries = dev (tuning), even queries = test (reporting).
Nothing is tuned on the test split.
"""
import json
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))

from search_eval import QUERIES, dcg, label  # noqa: E402
from semantic_eval import load_jobs  # noqa: E402

import search_engine  # noqa: E402

OUT = Path("/tmp/role_map_eval.json")

# خريطة الأدوار: عبارة عربية → العبارة الإنجليزية المستخدمة فعلاً في الإعلانات.
ROLE_MAP = {
    "مهندس بيانات": "data engineer",
    "عالم بيانات": "data scientist",
    "محلل بيانات": "data analyst",
    "مهندس سحابة": "cloud engineer",
    "مهندس ديفوبس": "devops engineer",
    "امن سيبراني": "security",
    "اخصائي امن معلومات": "security",
    "محلل امن": "security analyst",
    "مطور باك اند": "backend developer",
    "مطور برمجيات": "software engineer",
    "مطور واجهات": "frontend developer",
    "مطور فرونت اند": "frontend developer",
    "مطور اندرويد": "android developer",
    "مطور تطبيقات جوال": "mobile developer",
    "مدير مشاريع": "project manager",
    "مدير منتج": "product manager",
    "اخصائي موارد بشريه": "human resources",
    "مسؤول توظيف": "recruiter",
    "محلل مالي": "financial analyst",
    "تسويق رقمي": "digital marketing",
    "مصمم جرافيك": "graphic designer",
    "دعم فني": "technical support",
    "خدمه العملاء": "customer support",
}


def mapped_query(text):
    norm = search_engine.normalize(text)
    for ar, en in ROLE_MAP.items():
        if ar in norm:
            return en
    return None


def metrics(top, jobs, family, query):
    grades = [label(family, jobs[i]["title"], jobs[i]["skills"], query) for i in top[:10]]
    total_rel = sum(1 for j in jobs if label(family, j["title"], j["skills"], query) > 0) or 1
    ideal = sorted((label(family, j["title"], j["skills"], query) for j in jobs), reverse=True)[:10]
    rel = sum(1 for g in grades if g > 0)
    return {"recall10": rel / total_rel, "precision10": rel / max(1, len(grades)),
            "ndcg10": dcg(grades) / max(1e-9, dcg(ideal)),
            "mrr": next((1 / (i + 1) for i, g in enumerate(grades) if g == 2), 0.0)}


def run(arm):
    jobs = load_jobs()
    index = {j["id"]: i for i, j in enumerate(jobs)}
    rows = []
    for i, (family, lang, text, extra) in enumerate(QUERIES):
        queries = [text]
        if arm == "mapped":
            en = mapped_query(text)
            if en:
                queries.append(en)
        ranked = search_engine.rank(jobs, queries, locations=[], max_results=10, expand=(arm == "mapped"))
        top = [index[j["id"]] for j in ranked]
        row = metrics(top, jobs, family, text)
        row.update({"query": text, "lang": lang, "split": "dev" if i % 2 else "test"})
        rows.append(row)
    return rows


def main():
    base, mapped = run("base"), run("mapped")
    out = {}
    for split in ("dev", "test", "all"):
        def agg(rows, key):
            sel = rows if split == "all" else [r for r in rows if r["split"] == split]
            return round(sum(r[key] for r in sel) / max(1, len(sel)), 4)

        def agg_ar(rows, key):
            sel = [r for r in rows if r["lang"] == "ar" and (split == "all" or r["split"] == split)]
            return round(sum(r[key] for r in sel) / max(1, len(sel)), 4)

        out[split] = {
            "n": len(base) if split == "all" else sum(1 for r in base if r["split"] == split),
            "base": {k: agg(base, k) for k in ("ndcg10", "recall10", "mrr")},
            "mapped": {k: agg(mapped, k) for k in ("ndcg10", "recall10", "mrr")},
            "base_ar": {"ndcg10": agg_ar(base, "ndcg10"), "recall10": agg_ar(base, "recall10")},
            "mapped_ar": {"ndcg10": agg_ar(mapped, "ndcg10"), "recall10": agg_ar(mapped, "recall10")},
        }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
