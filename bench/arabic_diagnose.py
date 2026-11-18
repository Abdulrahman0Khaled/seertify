"""Diagnose the Arabic search gap: inventory vs ranking.

For every golden query it reports how many relevant documents exist in the
corpus (the ceiling ranking can reach), the ranker's nDCG@10, and whether the
query matched anything at all. If the corpus has almost no relevant Arabic
documents, the gap is a data problem, not a ranking problem.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))

from search_eval import QUERIES, dcg, label  # noqa: E402
from semantic_eval import load_jobs  # noqa: E402

import search_engine  # noqa: E402

OUT = Path("/tmp/arabic_diag.json")


def main():
    jobs = load_jobs()
    index = {j["id"]: i for i, j in enumerate(jobs)}
    rows = []
    for family, lang, text, extra in QUERIES:
        ranked = search_engine.rank(jobs, [text], locations=[], max_results=10)
        top = [index[j["id"]] for j in ranked]
        grades = [label(family, jobs[i]["title"], jobs[i]["skills"], text) for i in top]
        total_rel = sum(1 for j in jobs if label(family, j["title"], j["skills"], text) > 0)
        ideal = sorted((label(family, j["title"], j["skills"], text) for j in jobs), reverse=True)[:10]
        rows.append({
            "query": text, "lang": lang, "family": family,
            "relevant_in_corpus": total_rel,
            "returned": len(top),
            "ndcg10": round(dcg(grades) / max(1e-9, dcg(ideal)), 4),
            "top1": jobs[top[0]]["title"][:40] if top else "",
            "top1_grade": grades[0] if grades else None,
        })

    by_lang = {}
    for lang in ("ar", "en", "mix"):
        sel = [r for r in rows if r["lang"] == lang]
        by_lang[lang] = {
            "queries": len(sel),
            "median_relevant_in_corpus": float(np.median([r["relevant_in_corpus"] for r in sel])),
            "mean_ndcg": round(float(np.mean([r["ndcg10"] for r in sel])), 4),
            "empty_queries": sum(1 for r in sel if r["relevant_in_corpus"] == 0),
        }
    summary = {"by_lang": by_lang,
               "ar_weakest": sorted([r for r in rows if r["lang"] == "ar"], key=lambda r: r["ndcg10"])[:8],
               "rows": rows}
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
