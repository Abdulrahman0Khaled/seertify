"""Atomic, cooperating-writer-safe access to the existing application CSV.

The CSV format remains compatible with the workspace commands. Web workers use
one separate lock file because replacing the CSV would invalidate an inode lock.
Command-line writers must use this store (or the same lock) to share this safety.
"""

import csv
import fcntl
import hashlib
import io
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


class TrackerError(ValueError):
    def __init__(self, message, status=400, code="INVALID_TRACKER"):
        super().__init__(message)
        self.status = status
        self.code = code


class TrackerStore:
    def __init__(self, path, columns):
        self.path = Path(path)
        self.columns = list(dict.fromkeys([*columns, "job_id", "drafted_at", "submitted_at", "follow_up_at"]))

    @contextmanager
    def _locked(self):
        descriptor = os.open(self.path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(descriptor, "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self):
        raw = self.path.read_bytes() if self.path.exists() else b""
        revision = hashlib.sha256(raw).hexdigest()
        if not raw:
            return self.columns[:], [], revision
        try:
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
            fields = reader.fieldnames or []
            if not {"company", "role"}.issubset(fields) or len(fields) != len(set(fields)):
                raise ValueError("Invalid header")
            rows = list(reader)
            if any(None in row or any(value is None for value in row.values()) for row in rows):
                raise ValueError("Incomplete row")
        except (UnicodeError, csv.Error, ValueError) as exc:
            raise TrackerError("The tracker could not be read. Your file has not been changed.", 500,
                               "TRACKER_UNAVAILABLE") from exc
        # Keep columns added by workspace commands; do not silently discard them.
        return fields + [field for field in self.columns if field not in fields], rows, revision

    def _write(self, fields, rows):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", dir=self.path.parent,
                                             prefix=".tracker-", suffix=".tmp", delete=False) as output:
                temporary = Path(output.name)
                writer = csv.DictWriter(output, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def _changes(self, data):
        if not isinstance(data, dict):
            raise TrackerError("Application fields must be an object.")
        changes = {key: value for key, value in data.items() if key in self.columns}
        if any(not isinstance(value, str) for value in changes.values()):
            raise TrackerError("Application fields must be text.")
        if any(len(value) > 20_000 or "\x00" in value for value in changes.values()):
            raise TrackerError("Application text is too long or contains invalid characters.")
        for key in ("company", "role"):
            if key in changes:
                changes[key] = changes[key].strip()
                if not changes[key]:
                    raise TrackerError("Company and role are required.")
        if "status" in changes and changes["status"].strip().lower() not in {
                "drafted", "submitted", "applied", "active", "interview", "offer", "hired",
                "rejected", "no_response", "no response", "withdrawn",
                "offer_declined", "offer declined"}:
            raise TrackerError("Choose a supported application status.", 400, "INVALID_TRACKER_STATUS")
        return changes

    @staticmethod
    def _check_revision(expected, current):
        if expected is not None and expected.strip('"') != current:
            raise TrackerError("The tracker changed. Reload it before editing this application.", 409,
                               "TRACKER_CHANGED")

    @staticmethod
    def _same_posting(left, right):
        """تكرار التقديم يُمنع فقط عند تطابق معرّف الإعلان أو رابطه — لا بالشركة والمسمّى."""
        if left.get("job_id") and left.get("job_id") == right.get("job_id"):
            return True
        if left.get("source") and right.get("source"):
            return left["source"].rstrip("/") == right["source"].rstrip("/")
        return False

    @staticmethod
    def _same_job(left, right):
        if left.get("job_id") and left.get("job_id") == right.get("job_id"):
            return True
        if left.get("source") and right.get("source"):
            return left["source"].rstrip("/") == right["source"].rstrip("/")
        return all(left.get(k, "").strip().casefold() == right.get(k, "").strip().casefold()
                   for k in ("company", "role"))

    def _transition(self, row, changes, others):
        target = {**row, **changes}
        status = target.get("status", "drafted").strip().lower()
        target["status"] = status
        if row.get("submitted_at"):
            if any(k in changes and changes[k] != row.get(k) for k in
                   ("submitted_at", "date", "follow_up_at", "job_id", "company", "role", "source")):
                raise TrackerError("Submission details are already recorded.", 409, "ALREADY_SUBMITTED")
            if status == "drafted":
                raise TrackerError("A submitted application cannot become a draft.", 409, "ALREADY_SUBMITTED")
        elif status in {"submitted", "applied", "active"}:
            if any(other.get("submitted_at") or other.get("status", "").lower() in
                   {"submitted", "applied", "active", "interview", "offer", "hired"}
                   for other in others if self._same_posting(target, other)):
                raise TrackerError("This job has already been submitted.", 409, "ALREADY_SUBMITTED")
            try:
                legacy_sent = row.get("date") if row.get("status", "").lower() in {"submitted", "applied", "active"} else ""
                sent = date.fromisoformat(changes.get("submitted_at") or legacy_sent or datetime.now(timezone.utc).date().isoformat())
                if sent > datetime.now(timezone.utc).date():
                    raise ValueError()
            except ValueError:
                raise TrackerError("Choose the actual submission date, no later than today.") from None
            target["drafted_at"] = row.get("drafted_at") or (row.get("date", "") if row.get("status") == "drafted" else "")
            target["submitted_at"] = target["date"] = sent.isoformat()
            target["follow_up_at"] = (sent + timedelta(days=7)).isoformat()
        else:
            if any(changes.get(k) for k in ("submitted_at", "follow_up_at")):
                raise TrackerError("Submission dates require a submitted status.")
            target.setdefault("drafted_at", target.get("date", ""))
        return target

    def initialize(self):
        with self._locked():
            if not self.path.exists():
                self._write(self.columns, [])

    def snapshot(self):
        with self._locked():
            _, rows, revision = self._read()
            return [{key: value for key, value in row.items() if key not in {"_request_id", "_request_hash"}} | {"_id": index}
                    for index, row in enumerate(rows)], revision

    def add(self, data, idempotency_key="", idempotency_payload=None):
        changes = self._changes(data)
        if not changes.get("company") or not changes.get("role"):
            raise TrackerError("Company and role are required.")
        if idempotency_key and (not isinstance(idempotency_key, str) or len(idempotency_key) > 200 or
                                not all(c.isalnum() or c in "._:-" for c in idempotency_key)):
            raise TrackerError("Invalid request identifier.", 400, "INVALID_IDEMPOTENCY_KEY")
        fingerprint = hashlib.sha256(json.dumps(idempotency_payload if idempotency_payload is not None else changes,
                                                sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        with self._locked():
            fields, rows, _ = self._read()
            if idempotency_key:
                for existing in rows:
                    if existing.get("_request_id") == idempotency_key:
                        clean = {key: value for key, value in existing.items() if key not in {"_request_id", "_request_hash"}}
                        if existing.get("_request_hash") != fingerprint:
                            raise TrackerError("This request identifier was already used for different application data.",
                                               409, "IDEMPOTENCY_KEY_REUSED")
                        return clean
                for reserved in ("_request_id", "_request_hash"):
                    if reserved not in fields:
                        fields.append(reserved)
            changes = self._transition({}, changes, rows)
            row = {field: changes.get(field, "") for field in fields}
            if idempotency_key:
                row["_request_id"] = idempotency_key
                row["_request_hash"] = fingerprint
            rows.append(row)
            self._write(fields, rows)
            return {key: value for key, value in row.items() if key not in {"_request_id", "_request_hash"}}

    def update(self, index, changes, expected=None):
        changes = self._changes(changes)
        with self._locked():
            fields, rows, revision = self._read()
            self._check_revision(expected, revision)
            if index < 0 or index >= len(rows):
                raise TrackerError("Application not found.", 404, "TRACKER_NOT_FOUND")
            rows[index] = self._transition(rows[index], changes, rows[:index] + rows[index + 1:])
            self._write(fields, rows)
            return rows[index]

    def delete(self, index, expected=None):
        with self._locked():
            fields, rows, revision = self._read()
            self._check_revision(expected, revision)
            if index < 0 or index >= len(rows):
                raise TrackerError("Application not found.", 404, "TRACKER_NOT_FOUND")
            removed = rows.pop(index)
            self._write(fields, rows)
            return removed
