"""Atomic, cooperating-writer-safe access to the existing application CSV.

The CSV format remains compatible with the workspace commands. Web workers use
one separate lock file because replacing the CSV would invalidate an inode lock.
Command-line writers must use this store (or the same lock) to share this safety.
"""

import csv
import fcntl
import hashlib
import io
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


class TrackerError(ValueError):
    def __init__(self, message, status=400, code="INVALID_TRACKER"):
        super().__init__(message)
        self.status = status
        self.code = code


class TrackerStore:
    def __init__(self, path, columns):
        self.path = Path(path)
        self.columns = list(columns)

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
        return changes

    @staticmethod
    def _check_revision(expected, current):
        if expected is not None and expected.strip('"') != current:
            raise TrackerError("The tracker changed. Reload it before editing this application.", 409,
                               "TRACKER_CHANGED")

    def initialize(self):
        with self._locked():
            if not self.path.exists():
                self._write(self.columns, [])

    def snapshot(self):
        with self._locked():
            _, rows, revision = self._read()
            return [{**row, "_id": index} for index, row in enumerate(rows)], revision

    def add(self, data):
        changes = self._changes(data)
        if not changes.get("company") or not changes.get("role"):
            raise TrackerError("Company and role are required.")
        with self._locked():
            fields, rows, _ = self._read()
            row = {field: changes.get(field, "") for field in fields}
            rows.append(row)
            self._write(fields, rows)
            return row

    def update(self, index, changes, expected=None):
        changes = self._changes(changes)
        with self._locked():
            fields, rows, revision = self._read()
            self._check_revision(expected, revision)
            if index < 0 or index >= len(rows):
                raise TrackerError("Application not found.", 404, "TRACKER_NOT_FOUND")
            rows[index].update(changes)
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
