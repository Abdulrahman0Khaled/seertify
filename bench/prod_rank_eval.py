"""Evaluate the SHIPPED ranking implementation (search_engine.rank) on the
golden set — not a separate prototype.

This closes the gap Codex flagged: benchmark numbers must describe the code
that is actually deployed.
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

OUT = Path("/tmp/prod_rank_eval.json")


def metrics(top, jobs, family, query, k=10):
    grades = [label(family, jobs[i]["title"], jobs[i]["skills"], query) for i in top[:k]]
    total_rel = sum(1 for j in jobs if label(family, j["title"], j["skills"], query) > 0) or 1
    ideal = sorted((label(family, j["title"], j["skills"], query) for j in jobs), reverse=True)[:k]
    rel = sum(1 for g in grades if g > 0)
    return {"recall10": rel / total_rel, "precision10": rel / max(1, len(grades)),
            "ndcg10": dcg(grades) / max(1e-9, dcg(ideal)),
            "mrr": next((1 / (i + 1) for i, g in enumerate(grades) if g == 2), 0.0)}


def main():
    jobs = load_jobs()
    index = {j["id"]: i for i, j in enumerate(jobs)}
    rows = []
    for family, lang, text, extra in QUERIES:
        ranked = search_engine.rank(jobs, [text], locations=[], max_results=10)
        top = [index[j["id"]] for j in ranked]
        row = metrics(top, jobs, family, text)
        row.update({"query": text, "family": family, "lang": lang})
        rows.append(row)

    def agg(key, subset=None):
        vals = [r[key] for r in rows if subset is None or r["lang"] == subset]
        return round(sum(vals) / len(vals), 4)

    summary = {
        "implementation": "search_engine.rank (deployed)",
        "queries": len(rows),
        "overall": {k: agg(k) for k in ("recall10", "precision10", "ndcg10", "mrr")},
        "by_lang": {lang: {k: agg(k, lang) for k in ("recall10", "ndcg10")}
                    for lang in ("ar", "en", "mix")},
        "records": rows,
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "records"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
