"""Semantic search evaluation on the golden set (local embeddings, no API).

Arms: FTS5 (BM25) · Embeddings (cosine) · Hybrid (alpha blend).
Metrics: Recall@10, Precision@10, nDCG@10, MRR@10 — plus per-language split.

Run with the bench venv:
    ~/seertify-bench-venv/bin/python bench/semantic_eval.py
"""
import json
import math
import re
import sqlite3
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path("/home/ubuntu/ai-job-search")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))

from search_eval import FAMILIES, QUERIES, dcg, label, norm  # noqa: E402

CORPUS = ROOT / ".runtime" / "market_corpus.sqlite3"
OUT = Path("/tmp/semantic_eval.json")
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

ALPHAS = [0.0, 0.3, 0.5, 0.7, 1.0]  # hybrid weight on BM25


def load_jobs():
    con = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT id,title,company,location,description,skills,work_mode FROM public_jobs").fetchall()
    con.close()
    return [{"id": str(r[0]), "title": r[1] or "", "company": r[2] or "", "location": r[3] or "",
             "description": r[4] or "", "skills": r[5] or "", "mode": r[6] or ""} for r in rows]


def bm25_scores(jobs, query):
    """BM25 from an in-memory FTS5 index over the same corpus (shared by all arms)."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE jobs USING fts5(title, skills, description,"
               " tokenize='unicode61 remove_diacritics 2')")
    db.executemany("INSERT INTO jobs(rowid,title,skills,description) VALUES (?,?,?,?)",
                   [(i, norm(j["title"]), norm(j["skills"]), norm(j["description"][:3000]))
                    for i, j in enumerate(jobs, 1)])
    terms = [t for t in norm(query).split() if len(t) > 1]
    if not terms:
        db.close()
        return np.zeros(len(jobs))
    expr = " OR ".join(f'"{t}"*' for t in terms)
    rows = db.execute("SELECT rowid, bm25(jobs, 8.0, 4.0, 1.0) FROM jobs WHERE jobs MATCH ? LIMIT 2000",
                      (expr,)).fetchall()
    db.close()
    scores = np.zeros(len(jobs))
    if rows:
        vals = np.array([r[1] for r in rows], dtype=np.float32)
        lo, hi = vals.min(), vals.max()
        span = (hi - lo) or 1.0
        for rid, s in rows:
            scores[rid - 1] = (hi - s) / span
    return scores


def metrics(ranked_idx, jobs, family, query, k=10):
    grades = [label(family, jobs[i]["title"], jobs[i]["skills"], query) for i in ranked_idx[:k]]
    total_rel = sum(1 for j in jobs if label(family, j["title"], j["skills"], query) > 0) or 1
    ideal = sorted((label(family, j["title"], j["skills"], query) for j in jobs), reverse=True)[:k]
    rel = sum(1 for g in grades if g > 0)
    return {
        "recall10": rel / total_rel,
        "precision10": rel / max(1, len(grades)),
        "ndcg10": dcg(grades) / max(1e-9, dcg(ideal)),
        "mrr": next((1 / (i + 1) for i, g in enumerate(grades) if g == 2), 0.0),
    }


def main():
    from fastembed import TextEmbedding

    jobs = load_jobs()
    print(f"jobs={len(jobs)}", flush=True)
    t0 = time.time()
    model = TextEmbedding(model_name=MODEL)
    docs = [f"passage: {j['title']} {j['skills']} {j['description'][:400]}" for j in jobs]
    doc_vecs = np.vstack([v for v in model.embed(docs, batch_size=64)])
    doc_vecs = doc_vecs / np.linalg.norm(doc_vecs, axis=1, keepdims=True)
    embed_seconds = time.time() - t0
    print(f"embedded in {embed_seconds:.1f}s shape={doc_vecs.shape}", flush=True)

    q_vecs = np.vstack([v for v in model.embed([f"query: {q[2]}" for q in QUERIES], batch_size=8)])
    q_vecs = q_vecs / np.linalg.norm(q_vecs, axis=1, keepdims=True)

    records = []
    t_query = []
    for qi, (family, lang, text, extra) in enumerate(QUERIES):
        t1 = time.perf_counter()
        bm = bm25_scores(jobs, text)
        cos = doc_vecs @ q_vecs[qi]
        t_query.append((time.perf_counter() - t1) * 1000)

        arms = {"fts": bm, "embed": cos}
        for alpha in ALPHAS[1:-1]:
            arms[f"hybrid_{alpha}"] = alpha * bm + (1 - alpha) * cos
        row = {"query": text, "family": family, "lang": lang}
        for name, scores in arms.items():
            top = np.argsort(-scores)[:10]
            row[name] = metrics(list(top), jobs, family, text)
        records.append(row)

    def agg(arm, key):
        return round(sum(r[arm][key] for r in records) / len(records), 4)

    arms = sorted({k for r in records for k in r if k not in ("query", "family", "lang")})
    summary = {"model": MODEL, "jobs": len(jobs), "embed_seconds": round(embed_seconds, 1),
               "query_ms_p50": round(statistics.median(t_query), 1),
               "arms": {a: {k: agg(a, k) for k in ("recall10", "precision10", "ndcg10", "mrr")}
                        for a in arms},
               "by_lang": {a: {lang: {k: round(sum(r[a][k] for r in records if r["lang"] == lang)
                                           / max(1, sum(1 for r in records if r["lang"] == lang)), 4)
                                  for k in ("ndcg10", "recall10")}
                               for lang in ("ar", "en", "mix")} for a in arms},
               "records": records}
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "records"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
