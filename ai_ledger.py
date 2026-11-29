"""Per-task AI cost ledger.

Additive table inside the existing AI SQLite database — no migration of any
existing table, no personal data. One row per (task, user, day, model) with
token and nanodollar totals plus cache/failure counters.

Privacy: user ids are the app's opaque ids; no prompt text, no CV content,
no email, no API keys. Purposes: cost per feature, cache-hit ratio, refusals.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_task_usage (
    day TEXT NOT NULL,
    task TEXT NOT NULL,
    model TEXT NOT NULL,
    user_id TEXT NOT NULL,
    owner TEXT NOT NULL DEFAULT '', 
    calls INTEGER NOT NULL DEFAULT 0,
    cached INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    refused INTEGER NOT NULL DEFAULT 0,
    in_tokens INTEGER NOT NULL DEFAULT 0,
    out_tokens INTEGER NOT NULL DEFAULT 0,
    usd_nano INTEGER NOT NULL DEFAULT 0,
    updated REAL NOT NULL,
    PRIMARY KEY (day, task, model, user_id, owner)
);
CREATE INDEX IF NOT EXISTS ai_task_usage_day ON ai_task_usage(day);
CREATE INDEX IF NOT EXISTS ai_task_usage_task ON ai_task_usage(task);
"""


def _connect(db_path) -> sqlite3.Connection:
    # مهلة قصيرة: السجل لا يجوز أن يحجز قفل قاعدة المستخدم أو يُبطئ طلباً ناجحاً.
    con = sqlite3.connect(str(db_path), timeout=0.2)
    try:
        os.chmod(str(db_path), 0o600)
    except OSError:
        pass
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    con.executescript(SCHEMA)
    return con


def record(db_path, *, day: str, task: str, model: str, user_id: str, owner: str = "",
           calls: int = 0, cached: int = 0, failed: int = 0, refused: int = 0,
           in_tokens: int = 0, out_tokens: int = 0, usd_nano: int = 0) -> None:
    """Best-effort write: ledger problems must never break a user request."""
    try:
        with closing(_connect(db_path)) as con, con:
            con.execute("""
                INSERT INTO ai_task_usage (day, task, model, user_id, owner, calls, cached, failed, refused,
                                           in_tokens, out_tokens, usd_nano, updated)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(day, task, model, user_id, owner) DO UPDATE SET
                    calls=excluded.calls, cached=excluded.cached,
                    failed=excluded.failed, refused=excluded.refused,
                    in_tokens=excluded.in_tokens, out_tokens=excluded.out_tokens,
                    usd_nano=excluded.usd_nano, updated=excluded.updated
            """, (day, task, model, user_id, owner, calls, cached, failed, refused,
                  in_tokens, out_tokens, usd_nano, time.time()))
    except (sqlite3.Error, OSError):
        pass


def summary(db_path, *, month: str, day: str, limit_usd: float,
            month_limit_usd: float, top: int = 8) -> dict:
    """Aggregates for the admin dashboard. No personal content, only counts."""
    try:
        with closing(_connect(db_path)) as con:
            def q(sql, args=()):
                return [dict(r) for r in con.execute(sql, args).fetchall()]

            by_task = q("""
                SELECT task,
                       SUM(calls) AS calls, SUM(cached) AS cached, SUM(failed) AS failed,
                       SUM(refused) AS refused, SUM(in_tokens) AS in_tokens,
                       SUM(out_tokens) AS out_tokens, SUM(usd_nano) AS usd_nano
                FROM ai_task_usage WHERE day >= ? GROUP BY task ORDER BY usd_nano DESC
            """, (month + "-01",))
            today = q("""
                SELECT task, SUM(usd_nano) AS usd_nano, SUM(calls) AS calls
                FROM ai_task_usage WHERE day = ? GROUP BY task ORDER BY usd_nano DESC
            """, (day,))
            totals = q("""
                SELECT SUM(usd_nano) AS usd_nano, SUM(calls) AS calls, SUM(cached) AS cached,
                       SUM(failed) AS failed, SUM(refused) AS refused,
                       SUM(in_tokens) AS in_tokens, SUM(out_tokens) AS out_tokens
                FROM ai_task_usage WHERE day >= ?
            """, (month + "-01",))[0]
            heavy = q("""
                SELECT user_id, SUM(usd_nano) AS usd_nano, SUM(calls) AS calls
                FROM ai_task_usage WHERE day >= ? GROUP BY user_id
                ORDER BY usd_nano DESC LIMIT ?
            """, (month + "-01", top))
            active = q("SELECT COUNT(DISTINCT user_id) AS users FROM ai_task_usage WHERE day >= ?",
                       (month + "-01",))[0]["users"]
    except (sqlite3.Error, OSError):
        return {"available": False}

    spent = (totals["usd_nano"] or 0) / 1e9
    calls = totals["calls"] or 0
    cached = totals["cached"] or 0
    return {
        "available": True,
        "month": month,
        "spent_month_usd": round(spent, 4),
        "month_limit_usd": month_limit_usd,
        "remaining_month_usd": round(max(0.0, month_limit_usd - spent), 4),
        "spent_today_usd": round(sum((r["usd_nano"] or 0) for r in today) / 1e9, 4),
        "day_limit_usd": limit_usd,
        "calls_month": calls,
        "cache_hits": cached,
        "cache_hit_ratio": round(cached / calls, 3) if calls else 0.0,
        "failed": totals["failed"] or 0,
        "refused_budget": totals["refused"] or 0,
        "tokens_month": {"in": totals["in_tokens"] or 0, "out": totals["out_tokens"] or 0},
        "active_users_month": active,
        "cost_per_active_user_usd": round(spent / active, 4) if active else 0.0,
        "by_task": [
            {"task": r["task"], "usd": round((r["usd_nano"] or 0) / 1e9, 4),
             "calls": r["calls"], "cached": r["cached"], "failed": r["failed"],
             "refused": r["refused"]}
            for r in by_task
        ],
        "top_users": [
            {"user": r["user_id"], "usd": round((r["usd_nano"] or 0) / 1e9, 4), "calls": r["calls"]}
            for r in heavy
        ],
        "today_by_task": [
            {"task": r["task"], "usd": round((r["usd_nano"] or 0) / 1e9, 4), "calls": r["calls"]}
            for r in today
        ],
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
