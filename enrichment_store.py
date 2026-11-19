"""Enrichment queue and storage: provenance per field, bounded and cached.

Storage is additive (a new table); existing rows and API contracts are untouched.
`public_jobs.description` / `.skills` are only filled when empty — never overwritten.
"""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/home/ubuntu/ai-job-search")
DB = ROOT / ".runtime" / "market_corpus.sqlite3"
CACHE_DAYS = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS job_enrichment (
    job_id     TEXT NOT NULL,
    field      TEXT NOT NULL,
    value      TEXT,
    source     TEXT NOT NULL,
    confidence REAL NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (job_id, field)
);
CREATE TABLE IF NOT EXISTS enrichment_state (
    job_id     TEXT PRIMARY KEY,
    status     TEXT NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_enrichment_fetched ON job_enrichment(fetched_at);
"""


def connect():
    con = sqlite3.connect(DB, timeout=20)
    con.executescript(SCHEMA)
    con.row_factory = sqlite3.Row
    return con


def completion(con, job_id: str) -> float:
    row = con.execute(
        "SELECT title, company, location, description, skills, work_mode FROM public_jobs WHERE id=?",
        (job_id,)).fetchone()
    if not row:
        return 0.0
    filled = sum(1 for key in ("title", "company", "location", "description", "skills", "work_mode")
                 if (row[key] or "").strip() not in ("", "[]"))
    return round(filled / 6, 3)


def due_jobs(limit: int, prefer: str = "recent", only_portal: str | None = None) -> list[dict]:
    con = connect()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=CACHE_DAYS)).isoformat()
    query = """
        SELECT p.id, p.title, p.company, p.location, p.url, p.posted_at,
               (SELECT MAX(fetched_at) FROM job_enrichment e WHERE e.job_id=p.id) AS enriched_at,
               (SELECT status FROM enrichment_state s WHERE s.job_id=p.id) AS state
        FROM public_jobs p
        WHERE (p.description IS NULL OR LENGTH(p.description) < 200)
        ORDER BY COALESCE(p.posted_at, p.first_seen) DESC
        LIMIT ?
    """
    rows = con.execute(query, (limit * 4,)).fetchall()
    out, seen = [], set()
    for row in rows:
        if row["id"] in seen:
            continue
        if row["state"] == "closed":
            continue
        if row["enriched_at"] and row["enriched_at"] > cutoff:
            continue
        # مصدر الإعلان: LinkedIn يحتاج حلّاً إلى صفحة صاحب العمل
        portal_rows = con.execute(
            "SELECT portal FROM public_job_sources WHERE job_id=? LIMIT 3", (row["id"],)).fetchall()
        portals = {r["portal"] for r in portal_rows}
        if only_portal and only_portal not in portals:
            continue
        seen.add(row["id"])
        out.append({**dict(row), "portals": sorted(portals)})
        if len(out) >= limit:
            break
    con.close()
    return out


def save(con, job_id: str, enriched, before: float) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stored = 0
    for name, field in enriched.fields.items():
        value = field.value if not isinstance(field.value, (dict, list)) else json.dumps(field.value, ensure_ascii=False)
        con.execute(
            "INSERT INTO job_enrichment(job_id, field, value, source, confidence, fetched_at)"
            " VALUES (?,?,?,?,?,?) ON CONFLICT(job_id, field) DO UPDATE SET"
            " value=excluded.value, source=excluded.source, confidence=excluded.confidence,"
            " fetched_at=excluded.fetched_at",
            (job_id, name, str(value)[:20000], field.source, field.confidence, now))
        stored += 1

    # نملأ الحقول الفارغة فقط، ولا نلمس ما هو موجود.
    description = enriched.fields.get("description")
    if description and len(str(description.value)) > 200:
        # لا نكتب فوق وصف موجود، ونمرّر النص على تنقية الـcorpus نفسها.
        from market_insights import _public_text  # noqa: PLC0415
        clean, _flags = _public_text(str(description.value), 30000)
        con.execute(
            "UPDATE public_jobs SET description=? WHERE id=?"
            " AND (description IS NULL OR TRIM(description)='')",
            (clean, job_id))
    skills = enriched.fields.get("skills")
    if skills and isinstance(skills.value, list) and skills.value:
        con.execute("UPDATE public_jobs SET skills=? WHERE id=? AND (skills IS NULL OR skills IN ('','[]'))",
                    (json.dumps(skills.value, ensure_ascii=False), job_id))
    work_mode = enriched.fields.get("work_mode")
    if work_mode and str(work_mode.value) in ("remote", "hybrid", "onsite"):
        con.execute("UPDATE public_jobs SET work_mode=COALESCE(NULLIF(work_mode,''), ?) WHERE id=?",
                    (str(work_mode.value), job_id))

    con.execute(
        "INSERT INTO enrichment_state(job_id, status, attempts, last_error, updated_at) VALUES (?,?,1,?,?)"
        " ON CONFLICT(job_id) DO UPDATE SET status=excluded.status,"
        " attempts=enrichment_state.attempts+1, last_error=excluded.last_error, updated_at=excluded.updated_at",
        (job_id, "ok" if stored else "no_fields", enriched.error, now))
    con.commit()
    return {"stored": stored, "completion_before": before, "completion_after": completion(con, job_id)}


def mark_closed(con, job_id: str, reason: str) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO enrichment_state(job_id, status, attempts, last_error, updated_at) VALUES (?,?,1,?,?)"
        " ON CONFLICT(job_id) DO UPDATE SET status='closed', attempts=enrichment_state.attempts+1,"
        " last_error=excluded.last_error, updated_at=excluded.updated_at", (job_id, "closed", reason, now))
    con.commit()
