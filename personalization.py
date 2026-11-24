"""Private, bounded preference memory and bookmarks, independent of the LLM.

Behavior indicates interests only. It never becomes evidence of qualifications.
Every instance lives inside one authenticated user's workspace.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_POSITIONS = 4
MAX_BOOKMARKS = 500
HISTORY_DAYS = 90
MAX_EVENTS = 300


def normalize_queries(value, max_count=MAX_POSITIONS):
    if isinstance(value, str):
        value = re.split(r"[,،;؛\n|]+", value)
    if not isinstance(value, list):
        raise ValueError("Positions must be a list or comma-separated text")
    output = []
    for query in value:
        if not isinstance(query, str):
            raise ValueError("Each position must be text")
        query = re.sub(r"\s+", " ", query).strip()
        if len(query) > 120:
            raise ValueError("Each position must be at most 120 characters")
        if query.startswith("-"):
            raise ValueError("A position cannot begin with a CLI option prefix")
        if query and query.casefold() not in {q.casefold() for q in output}:
            output.append(query)
    if len(output) > max_count:
        raise ValueError(f"Search for up to {max_count} positions at a time")
    return output


def safe_url(value):
    if not isinstance(value, str) or len(value) > 3000 or re.search(r"[\x00-\x20\x7f]", value):
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
            return ""
        _ = parsed.port
        return value
    except ValueError:
        return ""


def job_identity(job):
    if re.fullmatch(r"[a-f0-9]{32}", str(job.get("bookmark_id") or "")):
        return job["bookmark_id"]
    url = safe_url(job.get("url") or job.get("link"))
    if url:
        p = urlsplit(url)
        query = sorted((k, v) for k, v in parse_qsl(p.query)
                       if not k.lower().startswith("utm_") and k.lower() not in ("ref", "trk", "trackingid"))
        basis = urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), urlencode(query), ""))
    elif job.get("job_id") or job.get("id") or job.get("slug"):
        basis = f"{job.get('portal', '')}:{job.get('job_id') or job.get('id') or job.get('slug')}"
    else:
        basis = json.dumps([job.get(k, "") for k in ("company", "title", "location")], ensure_ascii=False).casefold()
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


def compact_job(job):
    if not isinstance(job, dict):
        raise ValueError("Job must be an object")
    result = {}
    for key in ("title", "company", "location", "portal", "work_mode", "date", "deadline", "description", "fit_band", "fit_band_ar", "badge_color"):
        if job.get(key) is not None:
            result[key] = str(job[key])[:30000 if key == "description" else 240]
    result["url"] = safe_url(job.get("url") or job.get("link"))
    result["company_logo"] = safe_url(job.get("company_logo") or job.get("logo_url"))
    result["job_id"] = str(job.get("job_id") or job.get("id") or job.get("slug") or "")[:180]
    if re.fullmatch(r"[a-f0-9]{32}", str(job.get("bookmark_id") or "")):
        result["bookmark_id"] = job["bookmark_id"]
    for key in ("skills", "matched_skills"):
        if isinstance(job.get(key), list):
            result[key] = [str(x)[:80] for x in job[key][:40]]
    if isinstance(job.get("fit_score"), (int, float)):
        result["fit_score"] = max(0, min(100, job["fit_score"]))
    return result


class PreferenceStore:
    def __init__(self, workspace):
        self.path = Path(workspace) / "preferences.sqlite3"
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS bookmarks (id TEXT PRIMARY KEY, job TEXT NOT NULL, saved_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, type TEXT NOT NULL,
                    identity TEXT, payload TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS events_date ON events(created_at);
            """)
            self._prune(db)
        os.chmod(self.path, 0o600)

    @contextmanager
    def _db(self):
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _prune(db):
        db.execute("DELETE FROM events WHERE created_at < ?", (time.time() - HISTORY_DAYS * 86400,))
        db.execute("DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT ?)", (MAX_EVENTS,))

    def enabled(self):
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key='personalization_enabled'").fetchone()
        return row is None or json.loads(row[0]) is True

    # مراحل المستخدم: طالب/متدرّب، خريج جديد، ذو خبرة.
    STAGES = {"student", "graduate", "experienced"}
    GOALS = {"training", "tamheer", "first_job", "better_job", "growth"}
    NEXT_STEPS = ("cv", "profile", "target")

    def setting(self, key, default=None):
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row[0])
        except (ValueError, TypeError):
            return default

    def set_setting(self, key, value):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))

    def career(self):
        """مرحلة المستخدم وهدفه — تُستخدم في الترشيح والصياغة."""
        saved = {}
        with self._db() as db:
            for key, value in db.execute(
                """SELECT key, value FROM settings WHERE key IN (
                    'career_stage', 'goal_type', 'goal_types', 'other_goal', 'onboarding_done',
                    'target_titles', 'target_location', 'target_locations', 'work_mode', 'work_modes'
                ) OR key GLOB 'next-step-ignored:*'"""
            ):
                try:
                    saved[key] = json.loads(value)
                except ValueError:
                    continue
        stage = saved.get("career_stage")
        goal = saved.get("goal_type")
        location = saved.get("target_location", "")
        mode = saved.get("work_mode")
        return {
            "stage": stage if stage in self.STAGES else None,
            "goal": goal if goal in self.GOALS else None,
            "goals": saved.get("goal_types", [goal] if goal in self.GOALS else []),
            "other_goal": saved.get("other_goal", ""),
            "target_titles": saved.get("target_titles", []),
            "target_locations": saved.get("target_locations", [location] if location else []),
            "target_location": location,
            "work_modes": saved.get("work_modes", [mode] if mode in self.WORK_MODES else sorted(self.WORK_MODES)),
            "work_mode": mode if mode in self.WORK_MODES else None,
            "done": bool(saved.get("onboarding_done", False)),
            "ignored_next_steps": [step for step in self.NEXT_STEPS if saved.get(f"next-step-ignored:{step}") is True],
        }

    def set_next_step_ignored(self, step, ignored):
        if step not in self.NEXT_STEPS or not isinstance(ignored, bool):
            raise ValueError("Invalid next-step preference")
        self.set_setting(f"next-step-ignored:{step}", ignored)

    WORK_MODES = {"full_time", "part_time", "remote", "hybrid"}

    def set_career(self, stage, goal=None, target_titles=None, target_location=None, work_mode=None,
                   *, goals=None, other_goal="", target_locations=None, work_modes=None):
        if stage not in self.STAGES:
            raise ValueError("مرحلة غير معروفة")
        if goals is None:
            goals = [goal] if goal else []
        if not isinstance(goals, list) or any(not isinstance(item, str) or item not in self.GOALS for item in goals):
            raise ValueError("هدف غير معروف")
        if not isinstance(other_goal, str) or len(other_goal.strip()) > 240:
            raise ValueError("اكتب هدفاً آخر لا يتجاوز ٢٤٠ حرفاً")
        other_goal = other_goal.strip()
        if not goals and not other_goal:
            raise ValueError("اختر هدفاً أو اكتب هدفك")
        goals = list(dict.fromkeys(goals))
        updates = {"career_stage": stage, "goal_types": goals, "other_goal": other_goal,
                   "goal_type": goals[0] if goals else None, "onboarding_done": True}
        if target_titles is not None:
            updates["target_titles"] = normalize_queries(target_titles)
        if target_locations is None and isinstance(target_location, str):
            target_locations = [target_location]
        if target_locations is not None:
            if (not isinstance(target_locations, list) or len(target_locations) > 20 or
                    any(not isinstance(item, str) or len(item.strip()) > 120 for item in target_locations)):
                raise ValueError("اختر حتى ٢٠ موقعاً، بحد أقصى ١٢٠ حرفاً لكل موقع")
            locations = {}
            for item in target_locations:
                item = item.strip()
                if item:
                    locations.setdefault(item.casefold(), item)
            locations = list(locations.values())
            updates.update(target_locations=locations, target_location=locations[0] if locations else "")
        if work_modes is None and work_mode in self.WORK_MODES:
            work_modes = [work_mode]
        if work_modes is not None:
            if (not isinstance(work_modes, list) or
                    any(not isinstance(item, str) or item not in self.WORK_MODES for item in work_modes)):
                raise ValueError("نمط عمل غير معروف")
            modes = list(dict.fromkeys(work_modes))
            updates.update(work_modes=modes, work_mode=modes[0] if modes else None)
        with self._db() as db:
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                           [(key, json.dumps(value, ensure_ascii=False)) for key, value in updates.items()])

    def update(self, data):
        if "personalization_enabled" in data and not isinstance(data["personalization_enabled"], bool):
            raise ValueError("personalization_enabled must be true or false")
        with self._db() as db:
            if "personalization_enabled" in data:
                db.execute("INSERT OR REPLACE INTO settings VALUES ('personalization_enabled', ?)",
                           (json.dumps(data["personalization_enabled"]),))
            if data.get("reset_history") is True:
                db.execute("DELETE FROM events")
                db.execute("DELETE FROM settings WHERE key='last_search'")

    def record(self, kind, job=None, queries=None, filters=None):
        if kind not in ("view", "apply", "save", "dismiss", "search"):
            raise ValueError("Unknown activity type")
        if not self.enabled():
            return
        now = time.time()
        payload, identity = {}, ""
        if job is not None:
            clean = compact_job(job)
            identity = job_identity(clean)
            # Descriptions/contact data are unnecessary for learning interests.
            payload = {k: clean[k] for k in ("title", "company", "location", "skills", "work_mode") if k in clean}
        if kind == "search":
            payload = {"queries": normalize_queries(queries or []), "filters": filters or {}}
        with self._db() as db:
            # Repeated clicks on one job cannot overwhelm explicit preferences.
            row = db.execute("SELECT id FROM events WHERE type=? AND identity=? AND created_at>?",
                             (kind, identity, now - 3600)).fetchone()
            if row and kind != "search":
                db.execute("UPDATE events SET created_at=?,payload=? WHERE id=?", (now, json.dumps(payload, ensure_ascii=False), row[0]))
            else:
                db.execute("INSERT INTO events(type,identity,payload,created_at) VALUES(?,?,?,?)",
                           (kind, identity, json.dumps(payload, ensure_ascii=False), now))
            if kind == "search":
                db.execute("INSERT OR REPLACE INTO settings VALUES('last_search', ?)", (json.dumps(payload, ensure_ascii=False),))
            self._prune(db)

    def bookmark(self, job):
        clean = compact_job(job)
        if not clean.get("title") or not clean.get("company"):
            raise ValueError("Job title and company are required")
        identity = job_identity(clean)
        with self._db() as db:
            exists = db.execute("SELECT 1 FROM bookmarks WHERE id=?", (identity,)).fetchone()
            count = db.execute("SELECT COUNT(*) FROM bookmarks").fetchone()[0]
            if not exists and count >= MAX_BOOKMARKS:
                raise ValueError(f"You can save up to {MAX_BOOKMARKS} jobs")
            db.execute("INSERT INTO bookmarks VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET job=excluded.job",
                       (identity, json.dumps(clean, ensure_ascii=False), time.time()))
        self.record("save", job=clean)
        return next(j for j in self.bookmarks() if j["id"] == identity)

    def bookmarks(self):
        with self._db() as db:
            rows = db.execute("SELECT id,job,saved_at FROM bookmarks ORDER BY saved_at DESC").fetchall()
        return [{**json.loads(job), "id": identity, "bookmark_id": identity, "saved_at": saved} for identity, job, saved in rows]

    def remove_bookmark(self, identity):
        with self._db() as db:
            return db.execute("DELETE FROM bookmarks WHERE id=?", (identity,)).rowcount > 0

    def memory(self):
        if not self.enabled():
            return {"roles": [], "skills": [], "locations": [], "dismissed": [], "history_count": 0}
        with self._db() as db:
            rows = db.execute("SELECT type,identity,payload,created_at FROM events ORDER BY created_at DESC LIMIT ?", (MAX_EVENTS,)).fetchall()
        roles, skills, locations, dismissed = Counter(), Counter(), Counter(), set()
        weights = {"search": 4, "apply": 5, "save": 3, "view": 0.5, "dismiss": -3}
        for kind, identity, raw, created in rows:
            data = json.loads(raw)
            decay = 0.5 ** ((time.time() - created) / (30 * 86400))
            weight = weights[kind] * decay
            titles = data.get("queries", []) if kind == "search" else [data.get("title", "")]
            for title in titles:
                if title:
                    roles[title] += weight
            for skill in data.get("skills", []):
                skills[skill] += weight
            if kind == "search":
                for loc in data.get("filters", {}).get("locations", []):
                    locations[loc] += weight
            if kind == "dismiss":
                dismissed.add(identity)
        positive = lambda counts, n: [k for k, value in counts.most_common(n) if value > 0]
        return {"roles": positive(roles, 5), "skills": positive(skills, 8),
                "locations": positive(locations, 4), "dismissed": sorted(dismissed), "history_count": len(rows)}

    def preferences(self):
        memory = self.memory()
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key='last_search'").fetchone()
        return {"personalization_enabled": self.enabled(), "history_count": memory["history_count"],
                "remembered_locations": memory["locations"], "last_search": json.loads(row[0]) if row and self.enabled() else {},
                "suggested_queries": memory["roles"][:MAX_POSITIONS]}


def suggested_positions(profile, cv=None, memory=None):
    """Explicit targets, recent strong intent, then factual CV/profile context."""
    positions = []
    def add(values):
        for value in values:
            if isinstance(value, str) and value.strip() and value.casefold() not in {p.casefold() for p in positions}:
                positions.append(value.strip()[:120])
    targets = profile.get("target_roles") or []
    add(targets if isinstance(targets, list) else normalize_queries(targets))
    add((memory or {}).get("roles", [])[:2])
    parsed = (cv or {}).get("parsed", {})
    add(parsed.get("suggested_queries", [])[:2])
    add([profile.get("title", "")])
    # Skills broaden an empty or incomplete profile, without inventing a role.
    if len(positions) < 2:
        add((profile.get("skills") or [])[:2])
    return positions[:MAX_POSITIONS]
