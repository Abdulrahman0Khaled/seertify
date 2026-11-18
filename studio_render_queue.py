"""Durable, owner-isolated render jobs with globally bounded local workers.

Web processes may share one root on a local filesystem. SQLite leases bound the
total number of expensive subprocesses, rather than bounding each web process.
An injected renderer is intended for deterministic queue tests only.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

from resume_store import ResumeError

_TRANSIENT = {"DOCUMENT_BUSY", "RENDERER_CRASH", "WORKER_INTERRUPTED"}
_FINAL = {"ready", "failed", "cancelled"}


class RenderQueue:
    def __init__(self, root, workers=2, capacity=32, per_user_capacity=2,
                 timeout=90, renderer=None, autostart=True, lease_seconds=None,
                 retention_seconds=86400, retained_per_owner=24,
                 max_cache_bytes=512*1024*1024):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        self.database = self.root / "queue.sqlite3"
        self.workers = max(1, min(8, int(workers)))
        self.capacity = max(1, int(capacity))
        self.per_user_capacity = max(1, int(per_user_capacity))
        self.timeout = max(.1, float(timeout))
        self.lease_seconds = float(lease_seconds or self.timeout + 30)
        self.retention_seconds = max(1, int(retention_seconds))
        self.retained_per_owner = max(1, int(retained_per_owner))
        self.max_cache_bytes = max(1, int(max_cache_bytes))
        self.renderer = renderer
        self.autostart = autostart
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._threads = []
        self._start_lock = threading.Lock()
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("""CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value INTEGER NOT NULL)""")
            con.execute("INSERT OR IGNORE INTO settings VALUES('slots',?)", (self.workers,))
            con.execute("INSERT OR IGNORE INTO settings VALUES('explicit_worker_limit',0)")
            con.execute("UPDATE settings SET value=min(value,?) WHERE key='slots' AND (SELECT value FROM settings WHERE key='explicit_worker_limit')=0", (self.workers,))
            con.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, identity TEXT NOT NULL,
                document_id TEXT NOT NULL, version INTEGER NOT NULL, snapshot TEXT NOT NULL,
                state TEXT NOT NULL, created REAL NOT NULL, started REAL, finished REAL,
                attempts INTEGER NOT NULL DEFAULT 0, lease TEXT, lease_until REAL,
                error TEXT, manifest TEXT, UNIQUE(owner,identity))""")
            con.execute("CREATE INDEX IF NOT EXISTS jobs_claim ON jobs(state,created)")
        self.database.chmod(0o600)
        self.cleanup()
        if self.autostart:
            self.start()

    def _connect(self):
        con = sqlite3.connect(self.database, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=10000")
        return con

    @staticmethod
    def _owner(owner):
        if not isinstance(owner, str) or not owner:
            raise ResumeError("Invalid render owner", 400, "INVALID_OWNER")
        return hashlib.sha256(owner.encode()).hexdigest()

    def _identity(self, document):
        # Production identity also fingerprints the renderer, fonts and resources.
        if self.renderer is None:
            from studio_canonical import artifact_identity
            return artifact_identity(document)
        return hashlib.sha256(json.dumps(document, sort_keys=True, ensure_ascii=False,
                                          allow_nan=False).encode()).hexdigest()

    def _public(self, row):
        if row is None:
            raise ResumeError("Render job not found", 404, "RENDER_NOT_FOUND")
        public_state = "cancelled" if row["state"] == "cancelling" else row["state"]
        result = {"id": row["id"], "job_id": row["id"], "state": public_state,
                  "status": public_state, "document_id": row["document_id"],
                  "version_id": row["version"], "artifact_id": row["identity"],
                  "attempts": row["attempts"], "created_at": row["created"],
                  "started_at": row["started"], "finished_at": row["finished"],
                  "error_code": row["error"]}
        if row["state"] == "ready":
            result["manifest"] = json.loads(row["manifest"])
        return result

    def submit(self, owner_key, document):
        owner = self._owner(owner_key)
        snapshot = json.dumps(document, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if len(snapshot.encode()) > 12_000_000:
            raise ResumeError("Render document is too large", 413, "RENDER_TOO_LARGE")
        identity = self._identity(document)
        now = time.time()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._recover(con, now)
            row = con.execute("SELECT * FROM jobs WHERE owner=? AND identity=?", (owner, identity)).fetchone()
            # Automatic retries are bounded. A later explicit request may retry
            # an exhausted transient failure after a cooldown, without editing
            # the resume merely to escape a cached failed job. Permanent layout
            # errors and engine mismatches remain pinned until their cause changes.
            retry_transient = row is not None and row["state"] == "failed" and row["error"] in _TRANSIENT and (row["finished"] or now) <= now-5
            if row is not None and (row["state"] == "cancelled" or row["error"] == "ARTIFACT_INTEGRITY_FAILED" or retry_transient):
                shutil.rmtree(self.root / "artifacts" / row["id"], ignore_errors=True)
                con.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
                row = None
            if row is not None:
                result = self._public(row)
            else:
                total = con.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running','cancelling')").fetchone()[0]
                own = con.execute("SELECT count(*) FROM jobs WHERE owner=? AND state IN ('queued','running','cancelling')", (owner,)).fetchone()[0]
                if total >= self.capacity or own >= self.per_user_capacity:
                    raise ResumeError("Render queue is full; retry shortly", 429, "RENDER_QUEUE_FULL")
                job_id = uuid.uuid4().hex
                con.execute("""INSERT INTO jobs(id,owner,identity,document_id,version,snapshot,state,created)
                    VALUES(?,?,?,?,?,?,'queued',?)""", (job_id, owner, identity,
                    str(document["document_id"]), int(document["version_id"]), snapshot, now))
                result = self._public(con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        if self.autostart:
            self.start()
        self._wake.set()
        return result

    def start(self):
        with self._start_lock:
            if self._threads or self._stop.is_set():
                return
            for index in range(self.workers):
                thread = threading.Thread(target=self._loop, name=f"studio-render-{index}", daemon=True)
                self._threads.append(thread)
                thread.start()

    def configure_workers(self, limit):
        """Administrative local-host ceiling, safe to change while jobs run.

        Lowering drains existing jobs: no running child is killed and no new job
        is claimed until the running count is below the new ceiling. Raising is
        explicit and persistent; later web-process defaults cannot overwrite it.
        This method is deliberately not exposed to ordinary user routes.
        """
        if type(limit) is not int or not 1 <= limit <= 8:
            raise ResumeError("Worker limit must be an integer from 1 to 8", 400, "INVALID_WORKER_LIMIT")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            previous = con.execute("SELECT value FROM settings WHERE key='slots'").fetchone()[0]
            con.execute("UPDATE settings SET value=? WHERE key='slots'", (limit,))
            con.execute("UPDATE settings SET value=1 WHERE key='explicit_worker_limit'")
        self.workers = limit
        if self.autostart and not self._stop.is_set():
            with self._start_lock:
                for index in range(len(self._threads), limit):
                    thread = threading.Thread(target=self._loop, name=f"studio-render-{index}", daemon=True)
                    self._threads.append(thread)
                    thread.start()
        self._wake.set()
        return {"previous_worker_limit": previous, "worker_limit": limit,
                "draining": limit < previous}

    def get(self, owner_key, job_id):
        with self._connect() as con:
            row = con.execute("SELECT * FROM jobs WHERE owner=? AND id=?", (self._owner(owner_key), job_id)).fetchone()
            return self._public(row)

    def cancel(self, owner_key, job_id):
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM jobs WHERE owner=? AND id=?", (self._owner(owner_key), job_id)).fetchone()
            self._public(row)
            if row["state"] in {"queued", "running"}:
                if row["state"] == "running":
                    # Keep consuming the global slot until the child is dead.
                    con.execute("UPDATE jobs SET state='cancelling',finished=?,snapshot='{}' WHERE id=?", (time.time(), job_id))
                else:
                    con.execute("UPDATE jobs SET state='cancelled',finished=?,lease_until=NULL,snapshot='{}' WHERE id=?", (time.time(), job_id))
            result = self._public(con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        self._wake.set()
        return result

    def artifact_path(self, owner_key, job_id, kind, page=None):
        job = self.get(owner_key, job_id)
        if job["state"] != "ready":
            raise ResumeError("Render is not ready", 409, "RENDER_NOT_READY")
        if kind == "png" and page is not None and type(page) is int and 1 <= page <= len(job["manifest"]["pages"]):
            name = f"page-{page}.png"
            expected = job["manifest"]["pages"][page-1]
        elif kind in {"pdf", "png"} and page is None:
            name = "document." + kind
            expected = job["manifest"].get(kind, {})
        elif kind == "page" and type(page) is int and 1 <= page <= len(job["manifest"]["pages"]):
            name = f"page-{page}.png"
            expected = job["manifest"]["pages"][page-1]
        elif kind == "manifest":
            name = "manifest.json"
            expected = None
        else:
            raise ResumeError("Invalid render artifact", 404, "RENDER_NOT_FOUND")
        path = self.root / "artifacts" / job["id"] / name
        valid = False
        if path.is_file() and not path.is_symlink():
            if expected is None:
                try:
                    valid = json.loads(path.read_text()) == job["manifest"]
                except (ValueError, OSError):
                    pass
            elif (path.stat().st_size <= 10_000_000 and
                  expected.get("bytes") == path.stat().st_size and
                  isinstance(expected.get("sha256"), str)):
                digest = hashlib.sha256()
                with path.open("rb") as source:
                    for chunk in iter(lambda: source.read(1024*1024), b""):
                        digest.update(chunk)
                valid = hmac.compare_digest(digest.hexdigest(), expected["sha256"])
        if not valid:
            with self._connect() as con:
                con.execute("UPDATE jobs SET state='failed',error='ARTIFACT_INTEGRITY_FAILED',finished=? WHERE id=? AND state='ready'",
                            (time.time(), job_id))
            raise ResumeError("Render artifact failed integrity verification", 422, "ARTIFACT_INTEGRITY_FAILED")
        return path

    def _recover(self, con, now):
        # The old worker cannot publish after its lease is replaced.
        con.execute("UPDATE jobs SET state='cancelled',lease=NULL,lease_until=NULL,snapshot='{}' WHERE state='cancelling' AND lease_until<?", (now,))
        con.execute("""UPDATE jobs SET state=CASE WHEN attempts<2 THEN 'queued' ELSE 'failed' END,
            error='WORKER_INTERRUPTED',lease=NULL,lease_until=NULL,
            finished=CASE WHEN attempts<2 THEN NULL ELSE ? END,
            snapshot=CASE WHEN attempts<2 THEN snapshot ELSE '{}' END
            WHERE state='running' AND lease_until<?""", (now, now))

    def _claim(self):
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            now = time.time()
            self._recover(con, now)
            slots = con.execute("SELECT value FROM settings WHERE key='slots'").fetchone()[0]
            if con.execute("SELECT count(*) FROM jobs WHERE state IN ('running','cancelling')").fetchone()[0] >= slots:
                return None
            row = con.execute("""SELECT j.* FROM jobs j WHERE j.state='queued'
                AND NOT EXISTS(SELECT 1 FROM jobs r WHERE r.owner=j.owner AND r.state IN ('running','cancelling'))
                ORDER BY coalesce((SELECT max(p.started) FROM jobs p WHERE p.owner=j.owner),0),j.created,j.id LIMIT 1""").fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            con.execute("UPDATE jobs SET state='running',attempts=attempts+1,started=?,lease=?,lease_until=?,error=NULL WHERE id=?",
                        (now, token, now+self.lease_seconds, row["id"]))
            return dict(con.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())

    def _alive(self, job):
        with self._connect() as con:
            return con.execute("SELECT 1 FROM jobs WHERE id=? AND state='running' AND lease=? AND lease_until>=?",
                               (job["id"], job["lease"], time.time())).fetchone() is not None

    def _subprocess(self, job, stage):
        payload = {"document": json.loads(job["snapshot"]), "output_dir": str(stage),
                   "parent_pid": os.getpid(), "timeout": self.timeout}
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True, cwd=str(Path(__file__).resolve().parent),
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8",
                 "LC_ALL": "C.UTF-8", "OMP_THREAD_LIMIT": "1", "STUDIO_RENDER_CHILD": "1"})
        encoded = json.dumps(payload).encode()
        # communicate in short slices permits cancellation and shutdown to kill
        # the process group, including any renderer grandchildren.
        deadline = time.monotonic() + self.timeout
        first = True
        try:
            while True:
                if self._stop.is_set():
                    raise ResumeError("Worker stopping", 503, "WORKER_INTERRUPTED")
                if not self._alive(job):
                    raise ResumeError("Render cancelled", 409, "RENDER_CANCELLED")
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise ResumeError("Render exceeded time limit", 422, "RENDER_TIMEOUT")
                try:
                    output, _ = proc.communicate(input=encoded if first else None, timeout=min(.25, remaining))
                    break
                except subprocess.TimeoutExpired:
                    first = False
            if proc.returncode:
                raise ResumeError("Render worker interrupted", 503, "RENDERER_CRASH")
            result = json.loads(output)
            if "error" in result:
                raise ResumeError("Render failed", 422, result["error"])
            return result["manifest"]
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.communicate()

    def _run(self, job):
        stage = self.root / "staging" / (job["id"] + "-" + job["lease"])
        stage.mkdir(parents=True, mode=0o700)
        try:
            if self.renderer:
                manifest = self.renderer(json.loads(job["snapshot"]), stage)
            else:
                manifest = self._subprocess(job, stage)
                if (manifest.get("artifact_id") != job["identity"] or
                    manifest.get("document_id") != job["document_id"] or
                    manifest.get("version_id") != job["version"]):
                    raise ResumeError("The renderer changed during this job; restart workers", 503, "ENGINE_VERSION_CHANGED")
            # Never let manifest-provided paths select filesystem locations.
            (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))
            target = self.root / "artifacts" / job["id"]
            target.parent.mkdir(exist_ok=True, mode=0o700)
            with self._connect() as con:
                con.execute("BEGIN IMMEDIATE")
                valid = con.execute("SELECT 1 FROM jobs WHERE id=? AND state='running' AND lease=? AND lease_until>=?",
                                    (job["id"], job["lease"], time.time())).fetchone()
                if valid:
                    # One current lease, one target. Directory rename is atomic.
                    if target.exists():
                        shutil.rmtree(target)
                    stage.rename(target)
                    con.execute("UPDATE jobs SET state='ready',finished=?,manifest=?,snapshot='{}',lease_until=NULL WHERE id=? AND lease=?",
                                (time.time(), json.dumps(manifest), job["id"], job["lease"]))
        except Exception as exc:
            code = getattr(exc, "code", "RENDER_FAILED")
            retry = code in _TRANSIENT and job["attempts"] < 2
            with self._connect() as con:
                con.execute("UPDATE jobs SET state=?,error=?,finished=?,lease=NULL,lease_until=NULL,snapshot=CASE WHEN ? THEN snapshot ELSE '{}' END WHERE id=? AND state='running' AND lease=?",
                            ("queued" if retry else "failed", code, None if retry else time.time(), retry, job["id"], job["lease"]))
        finally:
            shutil.rmtree(stage, ignore_errors=True)
            with self._connect() as con:
                con.execute("UPDATE jobs SET state='cancelled',lease=NULL,lease_until=NULL,snapshot='{}' WHERE id=? AND state='cancelling' AND lease=?",
                            (job["id"], job["lease"]))
            self._wake.set()
            self.cleanup()

    def _loop(self):
        while not self._stop.is_set():
            try:
                job = self._claim()
                if job:
                    self._run(job)
                    continue
            except (OSError, sqlite3.Error):
                pass  # A transient storage outage does not terminate a scheduler.
            self._wake.wait(.15)
            self._wake.clear()

    def cleanup(self):
        removed = []
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            rows = con.execute("SELECT id,owner,finished FROM jobs WHERE state IN ('ready','failed','cancelled') ORDER BY finished DESC").fetchall()
            counts = {}
            cache_bytes = 0
            for row in rows:
                counts[row["owner"]] = counts.get(row["owner"], 0) + 1
                directory = self.root / "artifacts" / row["id"]
                size = sum(path.stat().st_size for path in directory.iterdir() if path.is_file()) if directory.exists() else 0
                expired = ((row["finished"] or 0) < time.time()-self.retention_seconds or
                           counts[row["owner"]] > self.retained_per_owner or
                           cache_bytes+size > self.max_cache_bytes)
                if expired:
                    con.execute("DELETE FROM jobs WHERE id=?", (row["id"],))
                    # Keep eviction observable as one operation: once another
                    # scheduler can see the deleted row, its private files are
                    # already gone. Concurrent cleanup must not report completion
                    # while a prior cleanup still owns pending filesystem work.
                    shutil.rmtree(directory, ignore_errors=True)
                    removed.append(row["id"])
                else:
                    cache_bytes += size
        for job_id in removed:
            shutil.rmtree(self.root / "artifacts" / job_id, ignore_errors=True)
        # Remove orphan staging only after its lease could no longer be live.
        staging = self.root / "staging"
        if staging.exists():
            for path in staging.iterdir():
                if path.is_dir() and path.stat().st_mtime < time.time()-max(self.lease_seconds*2, 300):
                    shutil.rmtree(path, ignore_errors=True)
        return len(removed)

    def metrics(self, owner_key=None):
        where, args = (" WHERE owner=?", (self._owner(owner_key),)) if owner_key is not None else ("", ())
        with self._connect() as con:
            counts = {r["state"]: r["n"] for r in con.execute("SELECT state,count(*) n FROM jobs"+where+" GROUP BY state", args)}
            timings = con.execute("SELECT avg(started-created),avg(finished-started) FROM jobs"+where+
                                  (" AND" if where else " WHERE")+" state='ready'", args).fetchone()
            slots = con.execute("SELECT value FROM settings WHERE key='slots'").fetchone()[0]
        return {"counts": counts, "worker_limit": slots, "capacity": self.capacity,
                "mean_queue_seconds": timings[0], "mean_render_seconds": timings[1]}

    def close(self):
        self._stop.set()
        self._wake.set()
        for thread in self._threads:
            thread.join(timeout=self.timeout + 2)
        self._threads = []


if __name__ == "__main__" and "--worker" in sys.argv:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2_147_483_648, 2_147_483_648))
    resource.setrlimit(resource.RLIMIT_CPU, (80, 80))
    try:
        from studio_canonical import build_artifact
        data = json.loads(sys.stdin.buffer.read(12_500_000))
        # A web-process crash must not leave its renderer grandchildren consuming
        # resources until lease recovery. Watch the original parent and kill our
        # dedicated process group if it disappears or the hard wall deadline ends.
        parent_pid, deadline = data["parent_pid"], time.monotonic()+float(data["timeout"])+2
        def watchdog():
            while True:
                if os.getppid() != parent_pid or time.monotonic() > deadline:
                    os.killpg(os.getpgrp(), signal.SIGKILL)
                time.sleep(.25)
        threading.Thread(target=watchdog, daemon=True).start()
        manifest = build_artifact(data["document"], Path(data["output_dir"]))
        print(json.dumps({"manifest": manifest}))
    except Exception as exc:
        print(json.dumps({"error": getattr(exc, "code", "RENDER_FAILED")}))
