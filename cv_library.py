"""A private library of immutable original CVs for one authenticated workspace.

The active selection and metadata are committed atomically under a process lock.
Uploads use unique staging paths, and legacy originals are copied once, never
removed during migration. Generated drafts remain in their separate library.
"""
from __future__ import annotations

import copy
import fcntl
import json
import os
import re
import secrets
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from cv_parser import ALLOWED_CV_EXTENSIONS, CVExtractionError
from personalization import normalize_queries

MAX_ORIGINAL_CVS = 20
MAX_SOURCE_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
CV_MATCHING_FIELDS = {"title", "summary", "skills", "education", "experience_years", "seniority",
                      "experience", "projects", "achievements", "certifications", "languages", "target_roles",
                      # من الاستخراج الموسّع: تُستخدم في الترتيب المحلي (توافق قطاع/جهة سابقة)
                      "titles", "companies", "industries",
                      # الكيانات المهيكلة لمنظومة الذكاء المهني
                      "experience_entries", "structured_projects", "structured_certifications",
                      "completed_milestone_skills",
                      "skill_counts", "extraction_quality", "career_graph", "ai_enrichment"}

CV_FACT_FIELDS = CV_MATCHING_FIELDS | {"name", "email", "phone", "location"}

# حقول تُخزَّن كقوائم (وليست نصّاً واحداً) عند تطبيق السيرة على الملف
CV_LIST_FIELDS = {"skills", "languages", "certifications", "target_roles", "titles", "companies", "industries",
                  "experience_entries", "structured_projects", "structured_certifications", "completed_milestone_skills"}
_CV_ID = re.compile(r"^[a-f0-9]{32}$")



class CVLibraryError(ValueError):
    def __init__(self, message, status=400, code="INVALID_CV"):
        super().__init__(message)
        self.status = status
        self.code = code


def display_filename(value):
    return re.sub(r"[\x00-\x1f\x7f]", "", Path(str(value).replace("\\", "/")).name)[:120]


def validate_cv_id(value):
    if not isinstance(value, str) or not _CV_ID.fullmatch(value):
        raise CVLibraryError("Invalid CV identifier.")
    return value


def validate_docx_archive(path):
    """Bound decompression before the extraction helper reads document XML."""
    try:
        with zipfile.ZipFile(path) as archive:
            files = archive.infolist()
            if len(files) > 2048 or sum(item.file_size for item in files) > 25 * 1024 * 1024:
                raise CVExtractionError("The DOCX expands beyond the allowed document size.")
            documents = [item for item in files if item.filename == "word/document.xml"]
            if len(documents) != 1:
                raise CVExtractionError("The file is not a valid .docx document.")
            document = documents[0]
            if document.file_size > 8 * 1024 * 1024 or document.flag_bits & 1:
                raise CVExtractionError("The DOCX document is too large or encrypted.")
            if any(item.file_size > max(item.compress_size, 1) * 300 for item in files):
                raise CVExtractionError("The DOCX compression exceeds the allowed limit.")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CVExtractionError("The file is not a valid .docx document.") from exc


class CVLibrary:
    def __init__(self, cv_directory):
        self.directory = Path(cv_directory)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        self.originals = self.directory / "originals"
        self.originals.mkdir(exist_ok=True, mode=0o700)
        self.originals.chmod(0o700)
        self.index = self.directory / "library.json"

    @contextmanager
    def _locked(self):
        descriptor = os.open(self.directory / ".library.lock", os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(descriptor, "a+") as lock:
            os.fchmod(lock.fileno(), 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX)
            if self.index.exists():
                try:
                    state = json.loads(self.index.read_text(encoding="utf-8"))
                    if not isinstance(state, dict) or not isinstance(state.get("cvs"), list):
                        raise ValueError("Invalid CV library")
                except (OSError, ValueError) as exc:
                    raise CVLibraryError("The CV library could not be read.", 500, "CV_LIBRARY_UNAVAILABLE") from exc
            else:
                state = {"version": 1, "active_cv_id": None, "cvs": [], "legacy_migrated": False}
            self._migrate_legacy(state)
            yield state

    def _save(self, state):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", dir=self.directory, prefix=".index-", encoding="utf-8", delete=False) as output:
                temporary = Path(output.name)
                os.fchmod(output.fileno(), 0o600)
                json.dump(state, output, ensure_ascii=False, allow_nan=False)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.index)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def _migrate_legacy(self, state):
        if state.get("legacy_migrated"):
            return
        metadata_path = self.directory / "cv_data.json"
        if not metadata_path.is_file() or metadata_path.is_symlink() or metadata_path.stat().st_size > 1024 * 1024:
            return
        try:
            legacy = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(legacy, dict) or not isinstance(legacy.get("parsed"), dict) or not legacy["parsed"]:
            return
        text_path = self.directory / "cv_text.txt"
        text = text_path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_CHARS] if text_path.is_file() and not text_path.is_symlink() and text_path.stat().st_size <= MAX_SOURCE_BYTES else ""
        sources = [self.directory / ("cv" + extension) for extension in sorted(ALLOWED_CV_EXTENSIONS)]
        stored_as = legacy.get("stored_as")
        if isinstance(stored_as, str) and stored_as in {path.name for path in sources}:
            sources.sort(key=lambda path: path.name != stored_as)
        source = next((path for path in sources if path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_SOURCE_BYTES), None)
        if source:
            blob, extension = source.read_bytes(), source.suffix.lower()
        else:
            blob, extension = text.encode("utf-8"), ".txt"
        # Preserve incomplete legacy metadata too; a missing original is made
        # explicit, and downloading is disabled when neither source nor text exists.
        record = self._store(blob, extension, text, copy.deepcopy(legacy["parsed"]),
                             display_filename(legacy.get("filename") or (source.name if source else "cv.txt")),
                             None, [])
        record["uploaded_at"] = legacy.get("uploaded_at") or record["uploaded_at"]
        record["legacy_metadata"] = legacy
        record["original_available"] = bool(blob)
        record["legacy_original_missing"] = source is None
        state["cvs"].append(record)
        if not state.get("active_cv_id"):
            state["active_cv_id"] = record["id"]
        state["legacy_migrated"] = True
        self._save(state)

    def _store(self, blob, extension, text, parsed, filename, name, target_roles):
        cv_id = secrets.token_hex(16)
        staging = Path(tempfile.mkdtemp(dir=self.originals, prefix=".upload-"))
        final = self.originals / cv_id
        try:
            for path, contents in ((staging / ("source" + extension), blob), (staging / "text.txt", text.encode("utf-8"))):
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(descriptor, "wb") as output:
                    output.write(contents)
                    output.flush()
                    os.fsync(output.fileno())
            os.replace(staging, final)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return {"id": cv_id, "name": name or Path(filename).stem or "CV", "filename": filename,
                "stored_as": "source" + extension, "size": len(blob),
                "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "parsed": parsed, "target_roles": target_roles, "original_available": bool(blob),
                "revision": 1, "confirmation_status": "pending_confirmation",
                "confirmed_revision": None, "needs_reconfirmation": False}

    @staticmethod
    def _name(value):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120 or re.search(r"[\x00-\x1f\x7f]", value):
            raise CVLibraryError("CV name must contain 1 to 120 characters.")
        return value.strip()

    @staticmethod
    def _roles(value):
        try:
            return normalize_queries(value)
        except ValueError as exc:
            raise CVLibraryError(str(exc)) from exc

    @staticmethod
    def _find(state, cv_id):
        validate_cv_id(cv_id)
        record = next((item for item in state["cvs"] if item["id"] == cv_id), None)
        if record is None:
            raise CVLibraryError("CV not found in your library.", 404, "CV_NOT_FOUND")
        return record

    @staticmethod
    def _public(record, state):
        if record is None:
            return None
        value = copy.deepcopy(record)
        value.pop("legacy_metadata", None)
        value.pop("profile", None)
        value.setdefault("revision", 1)
        value.setdefault("confirmation_status", "pending_confirmation")
        value.setdefault("confirmed_revision", None)
        value["is_active"] = value["id"] == state.get("active_cv_id")
        return value

    def listing(self):
        with self._locked() as state:
            return {"cvs": [self._public(record, state) for record in reversed(state["cvs"])],
                    "active_cv_id": state.get("active_cv_id")}

    def get(self, cv_id=None):
        with self._locked() as state:
            selection = state.get("active_cv_id") if cv_id is None else cv_id
            return self._public(self._find(state, selection), state) if selection is not None else None

    def text(self, cv_id=None):
        with self._locked() as state:
            selection = state.get("active_cv_id") if cv_id is None else cv_id
            if selection is None:
                return ""
            self._find(state, selection)
            path = self.originals / selection / "text.txt"
            if path.is_symlink() or not path.is_file():
                raise CVLibraryError("CV text is unavailable.", 404, "CV_SOURCE_UNAVAILABLE")
            return path.read_text(encoding="utf-8")[:MAX_TEXT_CHARS]

    def add(self, *, blob, extension, text, parsed, filename, name=None, target_roles=None, activate=True):
        if extension not in ALLOWED_CV_EXTENSIONS or not blob or len(blob) > MAX_SOURCE_BYTES:
            raise CVLibraryError("Invalid CV file or file size.")
        if not isinstance(text, str) or len(text) > MAX_TEXT_CHARS or not isinstance(parsed, dict):
            raise CVLibraryError("CV text exceeds the allowed document length.", 422)
        name = self._name(name) if name is not None else None
        roles = self._roles(target_roles if target_roles is not None else [])
        with self._locked() as state:
            if len(state["cvs"]) >= MAX_ORIGINAL_CVS:
                raise CVLibraryError(f"Your library can contain up to {MAX_ORIGINAL_CVS} original CVs.", 400, "CV_LIMIT")
            record = self._store(blob, extension, text, copy.deepcopy(parsed), display_filename(filename), name, roles)
            state["cvs"].append(record)
            if activate or not state.get("active_cv_id"):
                state["active_cv_id"] = record["id"]
            try:
                self._save(state)
            except Exception:
                shutil.rmtree(self.originals / record["id"], ignore_errors=True)
                raise
            return self._public(record, state)

    def activate(self, cv_id):
        with self._locked() as state:
            record = self._find(state, cv_id)
            state["active_cv_id"] = record["id"]
            self._save(state)
            return self._public(record, state)

    def update(self, cv_id, changes):
        if not isinstance(changes, dict) or not changes or set(changes) - {"name", "target_roles"}:
            raise CVLibraryError("Update the CV name or target roles.")
        clean = {}
        if "name" in changes:
            clean["name"] = self._name(changes["name"])
        if "target_roles" in changes:
            clean["target_roles"] = self._roles(changes["target_roles"])
        with self._locked() as state:
            record = self._find(state, cv_id)
            record.update(clean)
            self._save(state)
            return self._public(record, state)

    def profile_for(self, cv_id=None):
        with self._locked() as state:
            selection = state.get("active_cv_id") if cv_id is None else cv_id
            if selection is None:
                return {}
            return copy.deepcopy(self._find(state, selection).get("profile", {}))

    def save_profile(self, cv_id, matching_fields):
        """Keep explicitly edited qualifications with their selected original."""
        if not isinstance(matching_fields, dict) or set(matching_fields) - CV_FACT_FIELDS:
            raise CVLibraryError("Only matching fields can be saved for a CV.")
        clean = copy.deepcopy(matching_fields)
        if "target_roles" in clean:
            clean["target_roles"] = self._roles(clean["target_roles"])
        try:
            if len(json.dumps(clean, allow_nan=False)) > 100_000:
                raise ValueError("Profile is too large")
        except (TypeError, ValueError) as exc:
            raise CVLibraryError("Invalid CV profile fields.") from exc
        with self._locked() as state:
            record = self._find(state, cv_id)
            before = record.get("profile", {})
            facts = {k: v for k, v in clean.items() if k != "target_roles"}
            if any(before.get(k, record.get("parsed", {}).get(k)) != v for k, v in facts.items()):
                record["revision"] = record.get("revision", 1) + 1
                record["confirmation_status"] = "pending_confirmation"
                record["needs_reconfirmation"] = True
                record["confirmed_revision"] = None
                record.pop("confirmed_document", None)
            record.setdefault("profile", {}).update(clean)
            if "target_roles" in clean:
                record["target_roles"] = clean["target_roles"]
            self._save(state)
            return self._public(record, state)

    @staticmethod
    def _review_record(record):
        from resume_model import from_profile, make_evidence
        facts = copy.deepcopy(record.get("parsed", {}))
        facts.update(record.get("profile", {}))
        document = from_profile(facts)
        if isinstance(facts.get("achievements"), str) and facts["achievements"].strip():
            text = facts["achievements"]
            document["sections"].append({"id": "profile-achievements", "title": "Achievements", "items": [text[i:i+4000] for i in range(0, len(text), 4000)]})
        years = facts.get("experience_years")
        if type(years) in (int, float) and 0 <= years <= 80:
            document["sections"].append({"id": "profile-experience-years", "title": "Experience years", "items": [str(years)]})
        document["evidence"] = make_evidence(document, "extracted_unconfirmed", "import", record["id"])
        return document

    def review_document(self, cv_id):
        with self._locked() as state:
            return self._review_record(self._find(state, cv_id))

    def confirm(self, cv_id, revision, confirmed):
        from resume_model import make_evidence
        with self._locked() as state:
            record = self._find(state, cv_id)
            if confirmed is not True:
                raise CVLibraryError("Explicit confirmation of the displayed CV facts is required.")
            if type(revision) is not int or revision != record.get("revision", 1):
                raise CVLibraryError("CV changed; review the current revision before confirming.", 409, "REVISION_CONFLICT")
            document = self._review_record(record)
            document["evidence"] = make_evidence(document, "verified", "user", cv_id)
            record["confirmed_document"] = document
            record["confirmation_status"] = "confirmed"
            record["confirmed_revision"] = revision
            record["needs_reconfirmation"] = False
            self._save(state)
            return self._public(record, state)

    def delete(self, cv_id=None):
        with self._locked() as state:
            selection = state.get("active_cv_id") if cv_id is None else cv_id
            if selection is None:
                return None
            record = self._find(state, selection)
            was_active = selection == state.get("active_cv_id")
            state["cvs"] = [item for item in state["cvs"] if item["id"] != selection]
            if was_active:
                state["active_cv_id"] = state["cvs"][-1]["id"] if state["cvs"] else None
            self._save(state)
            shutil.rmtree(self.originals / selection, ignore_errors=True)
            return {"deleted_cv_id": record["id"], "was_active": was_active, "active_cv_id": state["active_cv_id"]}

    def source(self, cv_id):
        with self._locked() as state:
            record = self._find(state, cv_id)
            filename = record.get("stored_as", "")
            if filename not in {"source" + extension for extension in ALLOWED_CV_EXTENSIONS}:
                raise CVLibraryError("CV source is unavailable.", 404, "CV_SOURCE_UNAVAILABLE")
            path = self.originals / cv_id / filename
            if not record.get("original_available") or not path.is_file() or path.is_symlink():
                raise CVLibraryError("CV source is unavailable.", 404, "CV_SOURCE_UNAVAILABLE")
            return path, display_filename(record["filename"])
