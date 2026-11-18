"""Concurrency probe: FTS5 vs the current local ranker, equal task
(query -> top 10 job ids), per-thread SQLite connections.

Measurement limits (stated, not hidden):
  * RSS is the process peak (ru_maxrss) — it bounds both engines, it is not
    per-engine attribution.
  * CPU is reported as wall time and throughput; no per-thread CPU clock.
"""
import json
import os
import re
import resource
import sqlite3
import sys
import threading
import time
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
CORPUS = ROOT / ".runtime" / "market_corpus.sqlite3"
OUT = Path("/tmp/concurrency.json")
WORKERS = 8
PER_WORKER = 20

AR = re.compile(r"[\u0617-\u061A\u064B-\u0652]")
QS = ["مهندس بيانات", "مطور باك اند", "محاسب", "أمن سيبراني", "مدير مشاريع",
      "data engineer", "backend developer", "ux designer", "devops", "تسويق رقمي"]


def norm(t):
    t = AR.sub("", t or "")
    return t.translate(str.maketrans("إأآ", "ااا")).replace("ى", "ي").lower()


def load_rows():
    con = sqlite3.connect(f"file:{CORPUS}?mode=ro", uri=True)
    rows = con.execute("SELECT id,title,company,location,description,skills FROM public_jobs").fetchall()
    con.close()
    return rows


ROWS = load_rows()


FTS_PATH = Path("/tmp/fts_bench_concurrency.sqlite3")


def build_fts():
    if FTS_PATH.exists():
        FTS_PATH.unlink()
    con = sqlite3.connect(str(FTS_PATH))
    con.execute("CREATE VIRTUAL TABLE jobs USING fts5(title,company,description,skills,"
                "tokenize='unicode61 remove_diacritics 2')")
    con.executemany("INSERT INTO jobs(rowid,title,company,description,skills) VALUES (?,?,?,?,?)",
                    [(i, norm(r[1]), norm(r[2]), norm((r[4] or "")[:3000]), norm(r[5] or ""))
                     for i, r in enumerate(ROWS, 1)])
    con.commit()
    con.close()


def fts_query(q):
    """اتصال خاص بكل خيط (ملف واحد للقراءة) — الاتصالات لا تُشارك بين الخيوط."""
    con = sqlite3.connect(f"file:{FTS_PATH}?mode=ro", uri=True)
    expr = " OR ".join(f'"{t}"*' for t in norm(q).split() if t)
    ids = [r[0] for r in con.execute(
        "SELECT rowid FROM jobs WHERE jobs MATCH ? ORDER BY bm25(jobs) LIMIT 10", (expr,))]
    con.close()
    return ids


def current_query(q, web_app, profile):
    """نفس المهمة: مرشحون ثم ترتيب ثم أفضل 10 معرّفات."""
    toks = [t for t in norm(q).split() if len(t) > 1]
    cands = [r for r in ROWS if any(t in norm(r[1]) or t in norm(r[5] or "") for t in toks)][:60]
    scored = []
    for r in cands:
        try:
            fit = web_app.evaluate_job_match(r[1], r[2], "", r[5], profile, r[3])
            scored.append((fit["score"], r[0]))
        except Exception:
            scored.append((0, r[0]))
    scored.sort(reverse=True)
    return [i for _, i in scored[:10]]


def main():
    sys.path.insert(0, str(ROOT))
    build_fts()
    import web_app
    profile = {"skills": ["python", "sql"], "years_experience": 3, "positions": ["data engineer"]}

    def run(kind):
        errors = []
        lock = threading.Lock()

        def worker(n):
            for i in range(n):
                q = QS[i % len(QS)]
                try:
                    if kind == "fts":
                        fts_query(q)
                    else:
                        current_query(q, web_app, profile)
                except Exception as e:  # noqa: BLE001
                    with lock:
                        errors.append(type(e).__name__)

        rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        t0 = time.perf_counter()
        ts = [threading.Thread(target=worker, args=(PER_WORKER,)) for _ in range(WORKERS)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        wall = time.perf_counter() - t0
        rss1 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        ok = WORKERS * PER_WORKER - len(errors)
        return {"engine": kind, "workers": WORKERS, "queries": WORKERS * PER_WORKER,
                "ok": ok, "errors": len(errors), "error_kinds": sorted(set(errors))[:3],
                "wall_s": round(wall, 2), "queries_per_s": round(ok / wall, 2) if wall else 0,
                "ms_per_query": round(wall * 1000 / max(1, ok), 2),
                "peak_rss_mb": round(max(rss0, rss1), 0)}

    out = {"fts": run("fts"), "current": run("current")}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
