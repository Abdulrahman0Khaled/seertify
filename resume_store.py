"""Private, revisioned resume metadata and source storage for one workspace."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from resume_model import validate_resume

_SAFE_USER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_ID = re.compile(r"^[a-f0-9]{32}$")
_FORMATS = {"pdf", "docx", "txt", "json", "md", "html"}
_SOURCE_FORMATS = _FORMATS | {"png", "jpg", "jpeg", "webp"}
_MAX_BLOB = 5 * 1024 * 1024
_MAX_USER_SOURCE_BYTES = 50 * 1024 * 1024
_MAX_USER_EXPORT_BYTES = 50 * 1024 * 1024
_MAX_USER_EXPORTS = 100
_MAX_USER_SOURCES = 200
SCHEMA_VERSION = 2
_MAX_USER_VERSIONS = 2000


class ResumeError(Exception):
    def __init__(self, message, status=400, code="RESUME_ERROR"):
        super().__init__(message)
        self.status, self.code = status, code


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json(value):
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ResumeError("Invalid resume data") from exc
    if len(text.encode("utf-8")) > 2_000_000:
        raise ResumeError("Resume data is too large")
    return text


class ResumeStore:
    """All rows carry user_id; caller must supply its server-authenticated id."""
    def __init__(self, workspace, user_id):
        if not isinstance(user_id, str) or not _SAFE_USER.fullmatch(user_id):
            raise ResumeError("Invalid user scope", 400, "INVALID_USER")
        self.user_id = user_id
        self.workspace = Path(workspace)
        self.workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.workspace.chmod(0o700)
        self.database = self.workspace / "resume_studio.sqlite3"
        fd = os.open(self.database, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        with self._connect() as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ResumeError("Resume database schema is newer than this application", 500, "SCHEMA_VERSION")
            con.execute("BEGIN IMMEDIATE")
            con.execute("""CREATE TABLE IF NOT EXISTS resumes(
                user_id TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL,
                revision INTEGER NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, parent_id TEXT NOT NULL, job_target TEXT NOT NULL,
                PRIMARY KEY(user_id,id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS resume_versions(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, revision INTEGER NOT NULL,
                created_at TEXT NOT NULL, document TEXT NOT NULL, title TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id,revision))""")
            con.execute("""CREATE TABLE IF NOT EXISTS resume_sources(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, source_id TEXT NOT NULL,
                name TEXT NOT NULL, format TEXT NOT NULL, sha256 TEXT NOT NULL,
                extraction TEXT NOT NULL, blob BLOB NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id,source_id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS resume_exports(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, export_id TEXT NOT NULL,
                revision INTEGER NOT NULL, format TEXT NOT NULL, sha256 TEXT NOT NULL,
                validation TEXT NOT NULL, blob BLOB NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id,export_id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS resume_suggestions(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, suggestion_id TEXT NOT NULL,
                base_revision INTEGER NOT NULL, data TEXT NOT NULL, decision TEXT NOT NULL,
                decision_text TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id,suggestion_id))""")
            source_columns = {row["name"] for row in con.execute("PRAGMA table_info(resume_sources)")}
            if "extraction" not in source_columns:
                con.execute("ALTER TABLE resume_sources ADD COLUMN extraction TEXT NOT NULL DEFAULT '{}'")
            con.execute("CREATE INDEX IF NOT EXISTS idx_resume_user_updated ON resumes(user_id,updated_at)")
            if version < SCHEMA_VERSION:
                con.execute("""CREATE TABLE IF NOT EXISTS resume_idempotency(
                    user_id TEXT NOT NULL, idempotency_key TEXT NOT NULL, request_hash TEXT NOT NULL,
                    resume_id TEXT NOT NULL, PRIMARY KEY(user_id,idempotency_key),
                    FOREIGN KEY(user_id,resume_id) REFERENCES resumes(user_id,id) ON DELETE CASCADE)""")
                con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.database, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=10000")
        try:
            with con:
                yield con
        finally:
            con.close()

    def _check_id(self, value):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ResumeError("Invalid resume identifier", 400, "INVALID_ID")
        return value

    @staticmethod
    def _title(value):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 200:
            raise ResumeError("Title must contain 1 to 200 characters")
        return value.strip()

    def _row(self, con, resume_id):
        row = con.execute("SELECT * FROM resumes WHERE user_id=? AND id=?", (self.user_id, resume_id)).fetchone()
        if row is None:
            raise ResumeError("Resume not found", 404, "RESUME_NOT_FOUND")
        return row

    @staticmethod
    def _aggregate(row):
        evidence = json.loads(row["document"]).get("evidence", [])
        pending = any(e.get("status") not in {"verified", "user_supplied"} for e in evidence)
        return {"confirmation_status": "pending_confirmation" if pending else "confirmed",
                "needs_reconfirmation": pending and row["revision"] > 1,
                "id": row["id"], "title": row["title"], "revision": row["revision"],
                "document": json.loads(row["document"]), "created_at": row["created_at"],
                "updated_at": row["updated_at"], "parent_id": row["parent_id"],
                "job_target": json.loads(row["job_target"]), "sources": []}

    def create(self, document, title="Untitled resume", source=None, parent_id="", job_target=None, idempotency_key=""):
        doc = validate_resume(document)
        title = self._title(title)
        prepared_source = self._prepare_source(source) if source is not None else None
        if idempotency_key and (not isinstance(idempotency_key, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,200}", idempotency_key)):
            raise ResumeError("Invalid idempotency key", 400, "INVALID_IDEMPOTENCY_KEY")
        if parent_id:
            parent_id = self._check_id(parent_id)
            with self._connect() as con:
                self._row(con, parent_id)
        if job_target is not None and not isinstance(job_target, dict):
            raise ResumeError("Job target must be an object")
        now = _now()
        encoded = _json(doc)
        request_data = {"document": doc, "title": title, "parent_id": parent_id,
                        "job_target": job_target or {},
                        "source": ({"filename": prepared_source["filename"], "format": prepared_source["format"],
                                    "sha256": prepared_source["sha256"], "extraction": prepared_source["extraction"]}
                                   if prepared_source else None)}
        # These timestamps are generated while building the same logical request;
        # normalize them for safe retries while retaining all factual inputs.
        request_data["document"] = copy.deepcopy(request_data["document"])
        for entry in request_data["document"].get("evidence", []):
            if isinstance(entry, dict):
                entry.pop("updated_at", None)
        request_data["job_target"] = copy.deepcopy(request_data["job_target"])
        request_data["job_target"].pop("snapshot_at", None)
        request_hash = hashlib.sha256(_json(request_data).encode("utf-8")).hexdigest()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if idempotency_key:
                previous = con.execute("SELECT request_hash,resume_id FROM resume_idempotency WHERE user_id=? AND idempotency_key=?",
                                       (self.user_id, idempotency_key)).fetchone()
                if previous:
                    if previous["request_hash"] != request_hash:
                        raise ResumeError("Idempotency key was already used for a different request", 409, "IDEMPOTENCY_CONFLICT")
                    existing = previous["resume_id"]
                    row = con.execute("SELECT * FROM resumes WHERE user_id=? AND id=?", (self.user_id, existing)).fetchone()
                    result = self._aggregate(row)
                    result["sources"] = [self._source_descriptor(s)
                                         for s in con.execute("SELECT source_id,name,format,sha256,extraction,created_at FROM resume_sources WHERE user_id=? AND resume_id=?",
                                                               (self.user_id, existing))]
                    return self._with_fact_review(result)
            if con.execute("SELECT COUNT(*) FROM resumes WHERE user_id=?", (self.user_id,)).fetchone()[0] >= 100:
                raise ResumeError("Resume limit reached", 400, "RESUME_LIMIT")
            if con.execute("SELECT COUNT(*) FROM resume_versions WHERE user_id=?", (self.user_id,)).fetchone()[0] >= _MAX_USER_VERSIONS:
                raise ResumeError("User version count quota reached", 400, "VERSION_LIMIT")
            rid = uuid.uuid4().hex
            con.execute("INSERT INTO resumes VALUES(?,?,?,?,?,?,?,?,?)",
                        (self.user_id, rid, title, 1, encoded, now, now, parent_id, _json(job_target or {})))
            con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)",
                        (self.user_id, rid, 1, now, encoded, title))
            if prepared_source is not None:
                self._insert_source(con, rid, prepared_source)
            if idempotency_key:
                con.execute("INSERT INTO resume_idempotency VALUES(?,?,?,?)",
                            (self.user_id, idempotency_key, request_hash, rid))
        return self.get(rid)

    def get(self, resume_id):
        resume_id = self._check_id(resume_id)
        with self._connect() as con:
            row = self._row(con, resume_id)
            result = self._aggregate(row)
            result["sources"] = [self._source_descriptor(r) for r in con.execute(
                "SELECT source_id,name,format,sha256,extraction,created_at FROM resume_sources WHERE user_id=? AND resume_id=? ORDER BY created_at",
                (self.user_id, resume_id))]
            return self._with_fact_review(result)

    @staticmethod
    def _with_fact_review(result):
        from resume_fact_guard import review_professional_facts
        result["fact_review"] = review_professional_facts(result["document"],
            [source.get("extraction", {}).get("text", "") for source in result.get("sources", [])])
        return result

    @staticmethod
    def _source_descriptor(row):
        result = dict(row)
        result["filename"] = result["name"]
        extraction = json.loads(result["extraction"])
        if "text" in extraction:
            text = extraction["text"]
            if (not isinstance(text, str) or
                    hashlib.sha256(text.encode("utf-8")).hexdigest() != extraction.get("text_sha256")):
                raise ResumeError("Stored source text failed checksum validation", 500, "SOURCE_TEXT_CORRUPT")
        result["extraction"] = extraction
        return result

    def list(self):
        with self._connect() as con:
            rows = con.execute("SELECT * FROM resumes WHERE user_id=? ORDER BY updated_at DESC,id", (self.user_id,)).fetchall()
            out = []
            for row in rows:
                item = self._aggregate(row)
                item["document"] = None
                out.append(item)
            return out

    def update(self, resume_id, document, expected_revision, title=None):
        resume_id = self._check_id(resume_id)
        if type(expected_revision) is not int or expected_revision < 1:
            raise ResumeError("A valid expected revision is required", 400, "INVALID_REVISION")
        new_doc = validate_resume(document)
        now = _now()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, resume_id)
            if row["revision"] != expected_revision:
                raise ResumeError("Resume changed; reload before saving", 409, "REVISION_CONFLICT")
            old_doc = json.loads(row["document"])
            self._refresh_provenance(old_doc, new_doc, source_id="user-edit")
            doc = _json(new_doc)
            next_revision = expected_revision + 1
            new_title = self._title(title) if title is not None else row["title"]
            con.execute("UPDATE resumes SET title=?,revision=?,document=?,updated_at=? WHERE user_id=? AND id=? AND revision=?",
                        (new_title, next_revision, doc, now, self.user_id, resume_id, expected_revision))
            con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)",
                        (self.user_id, resume_id, next_revision, now, doc, new_title))
        return self.get(resume_id)

    @staticmethod
    def _leaf_values(document):
        leaves = {}
        def walk(value, path=""):
            if isinstance(value, dict):
                for key, item in value.items():
                    if not path and key in {"evidence", "schema_version", "language", "section_order"}:
                        continue
                    walk(item, f"{path}.{key}" if path else key)
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    walk(item, f"{path}.{index}")
            elif isinstance(value, (str, int, float, bool)) or value is None:
                leaves[path] = value
        walk(document)
        return leaves

    @classmethod
    def _refresh_provenance(cls, old_doc, new_doc, source_id):
        """Changed fields become user supplied; prior verification is invalidated."""
        old, new = cls._leaf_values(old_doc), cls._leaf_values(new_doc)
        changed = {path for path in old.keys() | new.keys() if old.get(path) != new.get(path)}
        evidence = [item for item in new_doc.get("evidence", [])
                    if item.get("field_path") not in changed]
        now = _now()
        for path in sorted(changed):
            value = new.get(path)
            if isinstance(value, str) and value:
                evidence.append({"id": "ev-edit-" + uuid.uuid4().hex[:16], "field_path": path,
                                 "source_type": "user", "source_id": source_id,
                                 "original_text": value, "status": "extracted_unconfirmed", "confidence": 0.5,
                                 "location": "", "updated_at": now})
        if changed:
            # A removed fact has no new leaf to attach evidence to. Keep a review
            # marker so deleting facts also invalidates the revision confirmation.
            evidence = [item for item in evidence if item.get("field_path") != "confirmation_revision"]
            evidence.insert(0, {"id": "ev-review-" + uuid.uuid4().hex[:16],
                "field_path": "confirmation_revision", "source_type": "user", "source_id": source_id,
                "original_text": "Facts changed; review this revision.", "status": "extracted_unconfirmed",
                "confidence": 0.0, "location": "", "updated_at": now})
        new_doc["evidence"] = evidence[:1500]

    @staticmethod
    def _at_path(document, path):
        parts = path.split(".") if isinstance(path, str) else []
        if not parts or len(parts) > 12 or any(not p for p in parts):
            raise ResumeError("Invalid suggestion field path")
        current = document
        for part in parts[:-1]:
            key = int(part) if part.isdigit() else part
            if isinstance(current, list) and isinstance(key, int) and 0 <= key < len(current):
                current = current[key]
            elif isinstance(current, dict) and key in current:
                current = current[key]
            else:
                raise ResumeError("Suggestion field no longer exists", 409, "SUGGESTION_FIELD_CHANGED")
        leaf = int(parts[-1]) if parts[-1].isdigit() else parts[-1]
        if isinstance(current, list) and isinstance(leaf, int) and 0 <= leaf < len(current):
            value = current[leaf]
            setter = lambda new: current.__setitem__(leaf, new)
        elif isinstance(current, dict) and isinstance(leaf, str) and leaf in current:
            value = current[leaf]
            setter = lambda new: current.__setitem__(leaf, new)
        else:
            raise ResumeError("Suggestion field no longer exists", 409, "SUGGESTION_FIELD_CHANGED")
        if not isinstance(value, str):
            raise ResumeError("Only text fields can be changed by suggestions")
        return value, setter

    def delete(self, resume_id):
        resume_id = self._check_id(resume_id)
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._row(con, resume_id)
            for table in ("resume_versions", "resume_sources", "resume_exports", "resume_suggestions"):
                con.execute(f"DELETE FROM {table} WHERE user_id=? AND resume_id=?", (self.user_id, resume_id))
            # Optional visual-studio tables share the same private database.
            # Delete history and proposals with the owning resume, including
            # when deletion originated in the original structured editor.
            for table in ("visual_documents", "visual_versions", "visual_proposals"):
                if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                    con.execute(f"DELETE FROM {table} WHERE user_id=? AND resume_id=?",(self.user_id,resume_id))
            con.execute("DELETE FROM resumes WHERE user_id=? AND id=?", (self.user_id, resume_id))
        return True

    def versions(self, resume_id):
        resume_id = self._check_id(resume_id)
        with self._connect() as con:
            self._row(con, resume_id)
            return [dict(r) for r in con.execute("SELECT revision,created_at,title FROM resume_versions WHERE user_id=? AND resume_id=? ORDER BY revision DESC",
                                                (self.user_id, resume_id))]

    def restore(self, resume_id, revision, expected_revision):
        resume_id = self._check_id(resume_id)
        if type(revision) is not int or revision < 1:
            raise ResumeError("Invalid version", 400, "INVALID_REVISION")
        with self._connect() as con:
            row = self._row(con, resume_id)
            snapshot = con.execute("SELECT document,title FROM resume_versions WHERE user_id=? AND resume_id=? AND revision=?",
                                   (self.user_id, resume_id, revision)).fetchone()
            if snapshot is None:
                raise ResumeError("Resume version not found", 404, "VERSION_NOT_FOUND")
        return self.update(resume_id, json.loads(snapshot["document"]), expected_revision, snapshot["title"])

    def _prepare_source(self, source=None, *, blob=None, format=None, name=None, filename=None, id=None,
                        source_id=None, sha256=None, extraction=None):
        if source is not None:
            if not isinstance(source, dict):
                raise ResumeError("Source descriptor must be an object")
            blob, format, name, filename = source.get("blob"), source.get("format"), source.get("name"), source.get("filename", source.get("name"))
            id, source_id, sha256, extraction = source.get("id"), source.get("source_id"), source.get("sha256"), source.get("extraction")
        if not isinstance(blob, bytes) or not blob or len(blob) > _MAX_BLOB:
            raise ResumeError("Source must be nonempty and at most 5 MB")
        name = filename if filename is not None else name
        if not isinstance(name, str) or not name.strip() or len(name) > 240 or "/" in name or "\\" in name:
            raise ResumeError("Invalid source name")
        format = str(format or "").lower().lstrip(".")
        if format not in _SOURCE_FORMATS:
            raise ResumeError("Unsupported source format")
        sid, now = (source_id or id or sha256 or uuid.uuid4().hex), _now()
        if not isinstance(sid, str) or not re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{64})", sid):
            raise ResumeError("Invalid source identifier")
        digest = hashlib.sha256(blob).hexdigest()
        if sha256 is not None and sha256 != digest:
            raise ResumeError("Source checksum does not match content", 400, "SOURCE_HASH_MISMATCH")
        if extraction is not None and not isinstance(extraction, dict):
            raise ResumeError("Source extraction metadata must be an object")
        extraction = copy.deepcopy(extraction or {})
        if "text" in extraction:
            text = extraction["text"]
            if not isinstance(text, str) or len(text) > 200_000:
                raise ResumeError("Invalid extracted source text", 400, "INVALID_SOURCE_TEXT")
            text_digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if extraction.get("text_sha256", text_digest) != text_digest:
                raise ResumeError("Source text checksum mismatch", 400, "SOURCE_TEXT_HASH_MISMATCH")
            extraction["text_sha256"] = text_digest
        return {"id": sid, "filename": name.strip(), "format": format, "sha256": digest,
                "extraction": extraction, "blob": blob, "created_at": _now()}

    def _insert_source(self, con, resume_id, source):
        if con.execute("SELECT COUNT(*) FROM resume_sources WHERE user_id=? AND resume_id=?", (self.user_id, resume_id)).fetchone()[0] >= 20:
            raise ResumeError("Source limit reached", 400, "SOURCE_LIMIT")
        used = con.execute("SELECT COALESCE(SUM(length(blob)),0) FROM resume_sources WHERE user_id=?", (self.user_id,)).fetchone()[0]
        count = con.execute("SELECT COUNT(*) FROM resume_sources WHERE user_id=?", (self.user_id,)).fetchone()[0]
        if count >= _MAX_USER_SOURCES:
            raise ResumeError("User source count quota reached", 400, "SOURCE_LIMIT")
        if used + len(source["blob"]) > _MAX_USER_SOURCE_BYTES:
            raise ResumeError("User source storage quota reached", 400, "SOURCE_STORAGE_LIMIT")
        con.execute("INSERT INTO resume_sources(user_id,resume_id,source_id,name,format,sha256,extraction,blob,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (self.user_id, resume_id, source["id"], source["filename"], source["format"], source["sha256"],
                     _json(source["extraction"]), source["blob"], source["created_at"]))

    def add_source(self, resume_id, *, blob, format, name=None, filename=None, id=None, source_id=None, sha256=None, extraction=None):
        resume_id = self._check_id(resume_id)
        source = self._prepare_source(blob=blob, format=format, name=name, filename=filename, id=id,
                                      source_id=source_id, sha256=sha256, extraction=extraction)
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._row(con, resume_id)
            self._insert_source(con, resume_id, source)
        return {key: value for key, value in source.items() if key != "blob"} | {"source_id": source["id"]}

    def source(self, resume_id, source_id):
        resume_id = self._check_id(resume_id)
        if not isinstance(source_id, str) or not re.fullmatch(r"(?:[a-f0-9]{32}|[a-f0-9]{64})", source_id):
            raise ResumeError("Invalid source identifier", 400, "INVALID_ID")
        with self._connect() as con:
            self._row(con, resume_id)
            row = con.execute("SELECT * FROM resume_sources WHERE user_id=? AND resume_id=? AND source_id=?",
                              (self.user_id, resume_id, source_id)).fetchone()
        if row is None:
            raise ResumeError("Source not found", 404, "SOURCE_NOT_FOUND")
        result = dict(row)
        result["filename"] = result["name"]
        result["extraction"] = json.loads(result["extraction"])
        if hashlib.sha256(result["blob"]).hexdigest() != result["sha256"]:
            raise ResumeError("Stored source failed checksum validation", 500, "SOURCE_CORRUPT")
        extraction = result["extraction"]
        if "text" in extraction and hashlib.sha256(extraction["text"].encode("utf-8")).hexdigest() != extraction.get("text_sha256"):
            raise ResumeError("Stored source text failed checksum validation", 500, "SOURCE_TEXT_CORRUPT")
        return result

    def add_export(self, resume_id, revision, format, blob, validation):
        resume_id = self._check_id(resume_id)
        if type(revision) is not int or revision < 1 or format not in _FORMATS:
            raise ResumeError("Invalid export revision or format")
        if not isinstance(blob, bytes) or len(blob) > _MAX_BLOB or not isinstance(validation, dict):
            raise ResumeError("Invalid export payload")
        if self._validation_failed(validation):
            raise ResumeError("Export failed artifact validation", 422, "EXPORT_VALIDATION_FAILED")
        eid, now, digest = uuid.uuid4().hex, _now(), hashlib.sha256(blob).hexdigest()
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._row(con, resume_id)
            if con.execute("SELECT 1 FROM resume_versions WHERE user_id=? AND resume_id=? AND revision=?",
                           (self.user_id, resume_id, revision)).fetchone() is None:
                raise ResumeError("Export revision does not exist", 404, "VERSION_NOT_FOUND")
            if con.execute("SELECT COUNT(*) FROM resume_exports WHERE user_id=? AND resume_id=?", (self.user_id, resume_id)).fetchone()[0] >= 20:
                raise ResumeError("Export limit reached", 400, "EXPORT_LIMIT")
            if con.execute("SELECT COUNT(*) FROM resume_exports WHERE user_id=?", (self.user_id,)).fetchone()[0] >= _MAX_USER_EXPORTS:
                raise ResumeError("User export count quota reached", 400, "EXPORT_LIMIT")
            used = con.execute("SELECT COALESCE((SELECT SUM(length(blob)) FROM resume_sources WHERE user_id=?),0)+COALESCE((SELECT SUM(length(blob)) FROM resume_exports WHERE user_id=?),0)",
                               (self.user_id, self.user_id)).fetchone()[0]
            export_bytes = con.execute("SELECT COALESCE(SUM(length(blob)),0) FROM resume_exports WHERE user_id=?", (self.user_id,)).fetchone()[0]
            if export_bytes + len(blob) > _MAX_USER_EXPORT_BYTES:
                raise ResumeError("User export storage quota reached", 400, "EXPORT_STORAGE_LIMIT")
            if used + len(blob) > _MAX_USER_EXPORT_BYTES + _MAX_USER_SOURCE_BYTES:
                raise ResumeError("User artifact storage quota reached", 400, "ARTIFACT_STORAGE_LIMIT")
            con.execute("INSERT INTO resume_exports VALUES(?,?,?,?,?,?,?,?,?)",
                        (self.user_id, resume_id, eid, revision, format, digest, _json(validation), blob, now))
        return {"id": eid, "revision": revision, "format": format, "sha256": digest,
                "validation": validation, "created_at": now}

    @staticmethod
    def _validation_failed(value):
        if isinstance(value, dict):
            if value.get("ok") is False or value.get("passed") is False or value.get("qa_passed") is False:
                return True
            if str(value.get("status", "")).casefold() in {"fail", "failed", "error", "invalid", "blocked"}:
                return True
            return any(ResumeStore._validation_failed(child) for child in value.values())
        if isinstance(value, list):
            return any(ResumeStore._validation_failed(child) for child in value)
        if isinstance(value, str):
            return value.casefold() in {"fail", "failed", "error", "invalid", "blocked"}
        return False

    def export(self, resume_id, export_id):
        resume_id, export_id = self._check_id(resume_id), self._check_id(export_id)
        with self._connect() as con:
            current = self._row(con, resume_id)
            row = con.execute("SELECT * FROM resume_exports WHERE user_id=? AND resume_id=? AND export_id=?",
                              (self.user_id, resume_id, export_id)).fetchone()
        if row is None:
            raise ResumeError("Export not found", 404, "EXPORT_NOT_FOUND")
        result = dict(row)
        result["is_current_revision"] = row["revision"] == current["revision"]
        result["validation"] = json.loads(row["validation"])
        return result

    def add_suggestion(self, resume_id, suggestion):
        resume_id = self._check_id(resume_id)
        if not isinstance(suggestion, dict):
            raise ResumeError("Invalid suggestion")
        required = {"field_path", "original_text", "proposed_text", "reason"}
        allowed = required | {"evidence_ids", "question", "base_revision", "validation"}
        if not required <= set(suggestion) or set(suggestion) - allowed:
            raise ResumeError("Suggestion must include its field, original, proposal and reason")
        if any(not isinstance(suggestion[k], str) or len(suggestion[k]) > 3000 for k in required):
            raise ResumeError("Invalid suggestion text")
        if not self._suggestion_field_allowed(suggestion["field_path"]):
            raise ResumeError("Suggestions may edit summary or experience/project narrative text only", 400, "INVALID_SUGGESTION_FIELD")
        evidence_ids = suggestion.get("evidence_ids", [])
        if not isinstance(evidence_ids, list) or len(evidence_ids) > 64 or any(not isinstance(x, str) or len(x) > 120 for x in evidence_ids):
            raise ResumeError("Invalid suggestion evidence references")
        if "validation" in suggestion and not isinstance(suggestion["validation"], dict):
            raise ResumeError("Suggestion validation must be an object")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, resume_id)
            base_revision = suggestion.get("base_revision", row["revision"])
            if type(base_revision) is not int or base_revision != row["revision"]:
                raise ResumeError("Suggestion must target the current revision", 409, "STALE_SUGGESTION")
            current_text, _ = self._at_path(json.loads(row["document"]), suggestion["field_path"])
            if current_text != suggestion["original_text"]:
                raise ResumeError("Suggestion original does not match current field", 409, "SUGGESTION_FIELD_CHANGED")
            sid, now = uuid.uuid4().hex, _now()
            record = {**suggestion, "status": "pending"}
            con.execute("INSERT INTO resume_suggestions VALUES(?,?,?,?,?,?,?,?)",
                        (self.user_id, resume_id, sid, base_revision, _json(record), "pending", "", now))
        return {"id": sid, "base_revision": base_revision, **record, "created_at": now}

    @staticmethod
    def _suggestion_field_allowed(path):
        return isinstance(path, str) and re.fullmatch(
            r"(?:basics\.summary|work\.\d+\.(?:summary|highlights\.\d+|results\.\d+)|projects\.\d+\.(?:description|highlights\.\d+))",
            path) is not None

    def get_suggestions(self, resume_id):
        resume_id = self._check_id(resume_id)
        with self._connect() as con:
            self._row(con, resume_id)
            rows = con.execute("SELECT * FROM resume_suggestions WHERE user_id=? AND resume_id=? ORDER BY created_at",
                               (self.user_id, resume_id)).fetchall()
            return [{"id": r["suggestion_id"], "base_revision": r["base_revision"],
                     **json.loads(r["data"]), "status": r["decision"], "decision_text": r["decision_text"],
                     "created_at": r["created_at"]} for r in rows]

    def decide_suggestion(self, resume_id, suggestion_id, decision, expected_revision, proposed_text=None):
        resume_id, suggestion_id = self._check_id(resume_id), self._check_id(suggestion_id)
        decision = {"accepted": "accept", "rejected": "reject"}.get(decision, decision)
        if decision not in {"accept", "reject", "edited"} or type(expected_revision) is not int:
            raise ResumeError("Invalid suggestion decision")
        if decision == "edited" and (not isinstance(proposed_text, str) or len(proposed_text) > 3000):
            raise ResumeError("Edited text is required")
        if decision != "edited" and proposed_text is not None:
            raise ResumeError("Edited text is only allowed for an edited decision")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, resume_id)
            if row["revision"] != expected_revision:
                raise ResumeError("Resume changed; reload before deciding", 409, "REVISION_CONFLICT")
            item = con.execute("SELECT * FROM resume_suggestions WHERE user_id=? AND resume_id=? AND suggestion_id=?",
                               (self.user_id, resume_id, suggestion_id)).fetchone()
            if item is None:
                raise ResumeError("Suggestion not found", 404, "SUGGESTION_NOT_FOUND")
            if item["base_revision"] != expected_revision:
                raise ResumeError("Suggestion is based on a stale revision", 409, "STALE_SUGGESTION")
            if item["decision"] != "pending":
                raise ResumeError("Suggestion has already been decided", 409, "SUGGESTION_ALREADY_DECIDED")
            suggestion = json.loads(item["data"])
            decision_text = proposed_text if decision == "edited" else ""
            if decision in {"accept", "edited"}:
                if not self._suggestion_field_allowed(suggestion.get("field_path")):
                    raise ResumeError("Suggestion field is not editable", 400, "INVALID_SUGGESTION_FIELD")
                document = json.loads(row["document"])
                field_path = suggestion["field_path"]
                current_text, setter = self._at_path(document, field_path)
                if current_text != suggestion["original_text"]:
                    raise ResumeError("Suggested field changed since proposal", 409, "SUGGESTION_FIELD_CHANGED")
                new_text = proposed_text if decision == "edited" else suggestion["proposed_text"]
                evidence_ids = suggestion.get("evidence_ids", [])
                if not isinstance(evidence_ids, list) or any(not isinstance(eid, str) for eid in evidence_ids):
                    raise ResumeError("Invalid suggestion evidence references")
                evidence_by_id = {ev["id"]: ev for ev in document.get("evidence", [])}
                if any(eid not in evidence_by_id for eid in evidence_ids):
                    raise ResumeError("Suggestion references unknown evidence", 422, "INVALID_EVIDENCE")
                evidence = [{"text": evidence_by_id[eid].get("original_text", "")} for eid in evidence_ids]
                from resume_intelligence import validate_rewrite, protected_resume_facts
                validation = validate_rewrite(current_text, new_text, evidence, protected_resume_facts(document))
                if not validation.get("accepted"):
                    raise ResumeError("Suggested text did not pass conservative claim checks", 422, "UNSUPPORTED_REWRITE")
                setter(new_text)
                self._refresh_provenance(json.loads(row["document"]), document,
                                         source_id="user-suggestion" if decision == "accept" else "user-edited-suggestion")
                # Refresh provenance may add evidence; validate before committing.
                document = validate_resume(document)
                next_revision, now = expected_revision + 1, _now()
                if con.execute("SELECT COUNT(*) FROM resume_versions WHERE user_id=?", (self.user_id,)).fetchone()[0] >= _MAX_USER_VERSIONS:
                    raise ResumeError("User version count quota reached", 400, "VERSION_LIMIT")
                encoded = _json(document)
                con.execute("UPDATE resumes SET revision=?,document=?,updated_at=? WHERE user_id=? AND id=? AND revision=?",
                            (next_revision, encoded, now, self.user_id, resume_id, expected_revision))
                con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)",
                            (self.user_id, resume_id, next_revision, now, encoded, row["title"]))
            con.execute("UPDATE resume_suggestions SET decision=?,decision_text=? WHERE user_id=? AND resume_id=? AND suggestion_id=?",
                        (decision, decision_text, self.user_id, resume_id, suggestion_id))
            updated_row = self._row(con, resume_id)
            aggregate = self._aggregate(updated_row)
            aggregate["sources"] = [self._source_descriptor(source)
                                    for source in con.execute("SELECT source_id,name,format,sha256,extraction,created_at FROM resume_sources WHERE user_id=? AND resume_id=?",
                                                              (self.user_id, resume_id))]
            aggregate["decision"] = {"suggestion_id": suggestion_id, "status": decision,
                                      "revision": updated_row["revision"], "validation": validation if decision in {"accept", "edited"} else None}
            return self._with_fact_review(aggregate)
