"""Isolated, zero-cost benchmark: FTS5 vs naive substring matching on the
public job corpus (8,169 postings already on disk). No network, no model calls.

Writes JSON to /tmp/fts_bench.json and prints a summary.
"""
import json
import re
import sqlite3
import statistics
import time

CORPUS = "/home/ubuntu/ai-job-search/.runtime/market_corpus.sqlite3"
OUT = "/tmp/fts_bench.json"

QUERIES = [
    ("مهندس بيانات", "ar"), ("محلل أعمال", "ar"), ("مطور باك اند", "ar"),
    ("أخصائي موارد بشرية", "ar"), ("مدير مشروع", "ar"), ("محاسب", "ar"),
    ("data engineer", "en"), ("backend developer", "en"), ("project manager", "en"),
    ("machine learning", "en"), ("devops", "en"), ("accountant", "en"),
    ("تحليل بيانات python", "mix"), ("kubernetes سحابة", "mix"),
    ("تصميم جرافيك", "ar"), ("customer support", "en"),
    ("أمن سيبراني", "ar"), ("react frontend", "en"),
    ("تسويق رقمي", "ar"), ("quality assurance", "en"),
]

AR_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")
ALEF = re.compile("[إأآا]")
YA = re.compile("[ىي]")


def norm(text):
    text = AR_DIACRITICS.sub("", text or "")
    text = ALEF.sub("ا", text)
    text = YA.sub("ي", text)
    return text.lower()


def main():
    src = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    rows = src.execute(
        "SELECT id, title, company, location, description, skills FROM public_jobs"
    ).fetchall()
    src.close()

    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE jobs USING fts5(title, company, location, description, skills, tokenize='unicode61 remove_diacritics 2')")
    t0 = time.perf_counter()
    db.executemany(
        "INSERT INTO jobs(rowid, title, company, location, description, skills) VALUES (?,?,?,?,?,?)",
        [(i + 1, norm(r[1]), norm(r[2]), norm(r[3]), norm((r[4] or "")[:4000]), norm(r[5] or ""))
         for i, r in enumerate(rows)],
    )
    db.commit()
    build_s = time.perf_counter() - t0
    db.execute("INSERT INTO jobs(jobs) VALUES('optimize')")
    db.commit()

    naive = [(r[0], norm(" ".join(str(x or '') for x in r[1:6]))) for r in rows]

    def fts_lat(q):
        toks = [t for t in norm(q).split() if t]
        expr = " OR ".join(f'"{t}"*' for t in toks)
        t = time.perf_counter()
        hits = db.execute("SELECT rowid FROM jobs WHERE jobs MATCH ? ORDER BY bm25(jobs) LIMIT 10", (expr,)).fetchall()
        return (time.perf_counter() - t) * 1000, len(hits)

    def naive_lat(q):
        toks = [t for t in norm(q).split() if t]
        t = time.perf_counter()
        n = 0
        for _, blob in naive:
            if all(tok in blob for tok in toks):
                n += 1
                if n >= 10:
                    break
        return (time.perf_counter() - t) * 1000, n

    results = []
    for q, lang in QUERIES:
        tf, hf = fts_lat(q)
        tn, hn = naive_lat(q)
        results.append({"query": q, "lang": lang, "fts_ms": round(tf, 3), "fts_hits": hf,
                        "naive_ms": round(tn, 3), "naive_hits": hn})

    fts = [r["fts_ms"] for r in results]
    nv = [r["naive_ms"] for r in results]
    page_count = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    summary = {
        "corpus_rows": len(rows),
        "build_seconds": round(build_s, 3),
        "index_pages": page_count,
        "fts_p50_ms": round(statistics.median(fts), 3),
        "fts_p95_ms": round(sorted(fts)[int(len(fts) * 0.95) - 1], 3),
        "naive_p50_ms": round(statistics.median(nv), 3),
        "naive_p95_ms": round(sorted(nv)[int(len(nv) * 0.95) - 1], 3),
        "queries": results,
        "notes": "Naive = substring scan over normalized concatenation, early-exit at 10 hits; FTS5 with diacritic folding + alef/ya normalization.",
    }
    with open(OUT, "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "queries"}, ensure_ascii=False, indent=1))
    print("\nempty-result queries:", [r["query"] for r in results if r["fts_hits"] == 0])


if __name__ == "__main__":
    main()
