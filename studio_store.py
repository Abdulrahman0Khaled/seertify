"""Private visual snapshots, atomic command batches, and reviewable proposals."""
from __future__ import annotations

import copy
import json
import uuid

from resume_store import ResumeError, ResumeStore, _json, _now
from studio_model import BUILTIN_TEMPLATES, apply_operations, from_resume, validate_studio_document, validate_template


class StudioStore:
    def __init__(self, workspace, user_id):
        self.resumes = ResumeStore(workspace, user_id)
        self.user_id = self.resumes.user_id
        with self.resumes._connect() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS visual_documents(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, version INTEGER NOT NULL,
                document TEXT NOT NULL, updated_at TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS visual_versions(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, version INTEGER NOT NULL,
                document TEXT NOT NULL, operations TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(user_id,resume_id,version))""")
            con.execute("""CREATE TABLE IF NOT EXISTS visual_proposals(
                user_id TEXT NOT NULL, resume_id TEXT NOT NULL, id TEXT NOT NULL,
                base_version INTEGER NOT NULL, data TEXT NOT NULL, decision TEXT NOT NULL,
                created_at TEXT NOT NULL, PRIMARY KEY(user_id,resume_id,id))""")
            con.execute("""CREATE TABLE IF NOT EXISTS visual_templates(
                user_id TEXT NOT NULL,id TEXT NOT NULL,data TEXT NOT NULL,updated_at TEXT NOT NULL,
                PRIMARY KEY(user_id,id))""")
            columns = {row["name"] for row in con.execute("PRAGMA table_info(visual_documents)")}
            if "canonical_revision" not in columns:
                con.execute("ALTER TABLE visual_documents ADD COLUMN canonical_revision INTEGER NOT NULL DEFAULT 1")

    def _owned(self, resume_id):
        # Existing canonical ownership remains the access-control authority,
        # including after a resume has been deleted by its original editor.
        return self.resumes.get(resume_id)

    def _row(self, con, resume_id, *, check_canonical=True):
        row = con.execute("SELECT * FROM visual_documents WHERE user_id=? AND resume_id=?", (self.user_id, resume_id)).fetchone()
        if row is None:
            raise ResumeError("Visual resume not found", 404, "STUDIO_NOT_FOUND")
        canonical = self.resumes._row(con, resume_id)
        if check_canonical and row["canonical_revision"] != canonical["revision"]:
            error = ResumeError("The source resume changed in the structured editor. Synchronize it before editing this design.", 409, "CANONICAL_VERSION_CONFLICT")
            error.current_version = row["version"]
            raise error
        return row

    @staticmethod
    def _version(value):
        if type(value) is not int or value < 1:
            raise ResumeError("Supply the current integer version_id", 428, "VERSION_REQUIRED")
        return value

    def get(self, resume_id):
        resume = self._owned(resume_id)
        with self.resumes._connect() as con:
            row = con.execute("SELECT * FROM visual_documents WHERE user_id=? AND resume_id=?", (self.user_id, resume_id)).fetchone()
        if row:
            if row["canonical_revision"] != resume["revision"]:
                error = ResumeError("The source resume changed in the structured editor. Synchronize it before editing this design.", 409, "CANONICAL_VERSION_CONFLICT")
                error.current_version = row["version"]
                raise error
            return json.loads(row["document"])
        try:
            from studio_documents import reconstruct_document
            doc = reconstruct_document(resume)
        except ImportError:
            doc = from_resume(resume["document"], resume_id, resume.get("sources"))
        doc = validate_studio_document(doc)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            # Concurrent first loads share the same initial stable identifiers.
            row = con.execute("SELECT * FROM visual_documents WHERE user_id=? AND resume_id=?", (self.user_id, resume_id)).fetchone()
            if row:
                return json.loads(row["document"])
            encoded, now = _json(doc), _now()
            canonical = self.resumes._row(con, resume_id)
            if canonical["revision"] != resume["revision"]:
                raise ResumeError("The source resume changed during reconstruction; reload it", 409, "CANONICAL_VERSION_CONFLICT")
            canonical_version = resume["revision"]
            if json.loads(canonical["document"]) != doc["content"]:
                canonical_version += 1
                con.execute("UPDATE resumes SET revision=?,document=?,updated_at=? WHERE user_id=? AND id=?", (canonical_version, _json(doc["content"]), now, self.user_id, resume_id))
                con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, canonical_version, now, _json(doc["content"]), canonical["title"]))
            con.execute("INSERT INTO visual_documents(user_id,resume_id,version,document,updated_at,canonical_revision) VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, 1, encoded, now, canonical_version))
            con.execute("INSERT INTO visual_versions VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, 1, encoded, "[]", now))
        return doc

    def _commit(self, con, resume_id, version, doc, operations, *, sync=False):
        self._version(version)
        row = self._row(con, resume_id, check_canonical=not sync)
        if row["version"] != version:
            raise ResumeError("The document changed; reload before applying these changes", 409, "VERSION_CONFLICT")
        count = con.execute("SELECT COUNT(*) FROM visual_versions WHERE user_id=?", (self.user_id,)).fetchone()[0]
        if count >= 2000:
            raise ResumeError("Visual version quota reached", 400, "VERSION_LIMIT")
        doc = copy.deepcopy(doc)
        doc["version_id"] = version + 1
        # The audit trail contains only allowlisted commands and stable IDs;
        # actual sensitive text remains in the private revision snapshots.
        audit = [{"tool": op["tool"], **{k: op[k] for k in ("element_id", "section_id", "page_id", "template_id") if k in op}} for op in operations]
        doc["agent_operations"] = (doc["agent_operations"] + audit)[-200:]
        doc = validate_studio_document(doc)
        encoded, now = _json(doc), _now()
        for operation in operations:
            if operation["tool"] == "create_template":
                template = validate_template(operation["template"])
                if con.execute("SELECT 1 FROM visual_templates WHERE user_id=? AND id=?", (self.user_id, template["id"])).fetchone():
                    raise ResumeError("A template with this identifier already exists", 409, "TEMPLATE_CONFLICT")
                if con.execute("SELECT COUNT(*) FROM visual_templates WHERE user_id=?", (self.user_id,)).fetchone()[0] >= 100:
                    raise ResumeError("Template quota reached", 400, "TEMPLATE_LIMIT")
                con.execute("INSERT INTO visual_templates VALUES(?,?,?,?)", (self.user_id, template["id"], _json(template), now))
        canonical = self.resumes._row(con, resume_id)
        canonical_version = canonical["revision"]
        if json.loads(canonical["document"]) != doc["content"]:
            canonical_version += 1
            con.execute("UPDATE resumes SET revision=?,document=?,updated_at=? WHERE user_id=? AND id=?", (canonical_version, _json(doc["content"]), now, self.user_id, resume_id))
            con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, canonical_version, now, _json(doc["content"]), canonical["title"]))
        con.execute("UPDATE visual_documents SET version=?,document=?,updated_at=?,canonical_revision=? WHERE user_id=? AND resume_id=? AND version=?", (version + 1, encoded, now, canonical_version, self.user_id, resume_id, version))
        con.execute("INSERT INTO visual_versions VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, version + 1, encoded, _json(audit), now))
        return doc

    def sync(self, resume_id, version):
        """Explicitly rebuild from canonical edits, retaining old visual history."""
        self._version(version)
        resume = self._owned(resume_id)
        from studio_documents import reconstruct_document
        # An old imported visual snapshot is historical, not the latest source.
        resume = copy.deepcopy(resume)
        for source in resume.get("sources", []):
            source.get("extraction", {}).pop("visual_document", None)
            source.get("extraction", {}).pop("visual_layout", None)
        document = reconstruct_document(resume)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if self.resumes._row(con, resume_id)["revision"] != resume["revision"]:
                raise ResumeError("The source resume changed; synchronize again", 409, "CANONICAL_VERSION_CONFLICT")
            return self._commit(con, resume_id, version, document, [{"tool": "sync_canonical"}], sync=True)

    def update(self, resume_id, version, operations):
        self._version(version)
        self.get(resume_id)
        templates = self.templates()
        with self.resumes._connect() as con:
            row = self._row(con, resume_id)
            if row["version"] != version:
                raise ResumeError("The document changed; reload before saving", 409, "VERSION_CONFLICT")
            snapshot = json.loads(row["document"])
        # Font measurement and pagination must not hold SQLite's write lock.
        # _commit rechecks visual AND canonical revisions inside the short write
        # transaction, so a concurrent winner cannot be silently overwritten.
        doc, _, _ = apply_operations(snapshot, operations, templates)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            return self._commit(con, resume_id, version, doc, operations)

    def rename(self, resume_id, version, title):
        self._version(version)
        title = self.resumes._title(title)
        self.get(resume_id)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, resume_id)
            document = self._commit(con, resume_id, version, json.loads(row["document"]), [{"tool": "set_title"}])
            canonical = self.resumes._row(con, resume_id)
            next_revision, now = canonical["revision"] + 1, _now()
            con.execute("UPDATE resumes SET title=?,revision=?,updated_at=? WHERE user_id=? AND id=?", (title, next_revision, now, self.user_id, resume_id))
            con.execute("INSERT INTO resume_versions VALUES(?,?,?,?,?,?)", (self.user_id, resume_id, next_revision, now, canonical["document"], title))
            con.execute("UPDATE visual_documents SET canonical_revision=? WHERE user_id=? AND resume_id=?", (next_revision, self.user_id, resume_id))
            return document

    def verify(self, resume_id, version, *, confirmed=False, field_paths=None):
        self._version(version)
        if confirmed is not True:
            raise ResumeError("Explicit confirmation of the displayed facts is required", 422, "CONFIRMATION_REQUIRED")
        if field_paths is not None and (not isinstance(field_paths, list) or not all(isinstance(path, str) for path in field_paths)):
            raise ValueError("field_paths must be a list of paths")
        self.get(resume_id)
        from resume_fact_guard import professional_fact_blockers
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con, resume_id)
            document = json.loads(row["document"])
            blockers = [issue for issue in professional_fact_blockers(document["content"]) if field_paths is None or issue["field_path"] in field_paths]
            if blockers:
                raise ResumeError("Correct conflicting facts or invalid dates before confirming them", 422, "FACT_REVIEW_REQUIRED")
            for evidence in document["content"]["evidence"]:
                if (field_paths is None or evidence["field_path"] in field_paths) and evidence["status"] not in {"missing", "conflicting"}:
                    evidence.update(status="verified", updated_at=_now())
            return self._commit(con, resume_id, version, document, [{"tool": "verify_facts"}])

    def preview(self, resume_id, version, operations, *, agent=False, message=""):
        self._version(version)
        current = self.get(resume_id)
        if current["version_id"] != version:
            raise ResumeError("The document changed; generate a new preview", 409, "VERSION_CONFLICT")
        doc, changes, warnings = apply_operations(current, operations, self.templates(), agent=agent)
        proposal = {"proposal_id": uuid.uuid4().hex, "base_version": version, "document": doc,
                    "operations": operations, "changes": changes, "warnings": warnings,
                    "status": "pending", "agent": bool(agent), "message": message,
                    "requires_confirmation": any(op["tool"] in {"delete_section", "delete_element", "delete_page", "apply_template", "set_mode"} for op in operations) or len(operations) > 3}
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if self._row(con, resume_id)["version"] != version:
                raise ResumeError("The document changed while generating the preview", 409, "VERSION_CONFLICT")
            count = con.execute("SELECT COUNT(*) FROM visual_proposals WHERE user_id=? AND decision='pending'", (self.user_id,)).fetchone()[0]
            if count >= 100:
                raise ResumeError("Review existing proposals before creating more", 400, "PROPOSAL_LIMIT")
            con.execute("INSERT INTO visual_proposals VALUES(?,?,?,?,?,?,?)", (self.user_id, resume_id, proposal["proposal_id"], version, _json(proposal), "pending", _now()))
        return proposal

    def decision(self, resume_id, proposal_id, version=None, *, apply=False):
        self._owned(resume_id)
        if not isinstance(proposal_id, str) or len(proposal_id) != 32:
            raise ResumeError("Proposal not found", 404, "PROPOSAL_NOT_FOUND")
        if apply:
            self._version(version)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM visual_proposals WHERE user_id=? AND resume_id=? AND id=?", (self.user_id, resume_id, proposal_id)).fetchone()
            if row is None:
                raise ResumeError("Proposal not found", 404, "PROPOSAL_NOT_FOUND")
            if row["decision"] != "pending":
                raise ResumeError("The proposal was already reviewed", 409, "PROPOSAL_REVIEWED")
            proposal = json.loads(row["data"])
            if apply:
                if version != row["base_version"]:
                    raise ResumeError("The proposal belongs to an older version", 409, "VERSION_CONFLICT")
                result = self._commit(con, resume_id, version, proposal["document"], proposal["operations"])
            else:
                result = {"proposal_id": proposal_id, "status": "rejected"}
            con.execute("UPDATE visual_proposals SET decision=? WHERE user_id=? AND resume_id=? AND id=?", ("applied" if apply else "rejected", self.user_id, resume_id, proposal_id))
            return result

    def versions(self, resume_id):
        self.get(resume_id)
        with self.resumes._connect() as con:
            return [dict(row) for row in con.execute("SELECT version AS version_id,created_at,operations FROM visual_versions WHERE user_id=? AND resume_id=? ORDER BY version DESC LIMIT 2000", (self.user_id, resume_id))]

    def snapshot(self, reference):
        if not isinstance(reference, dict) or set(reference) - {"resume_id", "version_id", "operations"}:
            raise ValueError("Invalid snapshot reference")
        resume_id = reference.get("resume_id")
        self._owned(resume_id)
        version = reference.get("version_id")
        if version is None:
            doc = self.get(resume_id)
        else:
            self._version(version)
            with self.resumes._connect() as con:
                row = con.execute("SELECT document FROM visual_versions WHERE user_id=? AND resume_id=? AND version=?", (self.user_id,resume_id,version)).fetchone()
            if row is None:
                raise ResumeError("Version not found",404,"VERSION_NOT_FOUND")
            doc = json.loads(row["document"])
        if reference.get("operations"):
            doc, _, _ = apply_operations(doc, reference["operations"], self.templates())
        return doc

    def compare(self, left, right):
        from studio_comparison import compare_documents
        return compare_documents(self.snapshot(left), self.snapshot(right))

    def restore_difference(self, resume_id, version, source, expected, change_id):
        from studio_comparison import restoration_operation
        if expected.get("resume_id") != resume_id or expected.get("operations"):
            raise ValueError("Restore target must be a saved comparison snapshot")
        # Both source and comparison target must belong to the authenticated user.
        src, prior = self.snapshot(source), self.snapshot(expected)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = self._row(con,resume_id)
            if row["version"] != self._version(version):
                raise ResumeError("Reload before restoring",409,"VERSION_CONFLICT")
            current = json.loads(row["document"])
            op = restoration_operation(current,src,prior,change_id)
            updated, _, _ = apply_operations(current,[op],self.templates())
            return self._commit(con,resume_id,version,updated,[op])

    def applied_changes(self, resume_id):
        self._owned(resume_id)
        with self.resumes._connect() as con:
            rows = con.execute("SELECT id,data FROM visual_proposals WHERE user_id=? AND resume_id=? AND decision='applied' ORDER BY created_at DESC LIMIT 40", (self.user_id, resume_id))
            result = []
            for row in rows:
                proposal = json.loads(row["data"])
                for index, op in enumerate(proposal["operations"]):
                    if op["tool"] in {"replace_text", "set_element_style"}:
                        result.append({"proposal_id": row["id"], "index": index, "tool": op["tool"], "element_id": op["element_id"], "version_id": proposal["base_version"] + 1})
            return result

    def revert_change(self, resume_id, version, proposal_id, index):
        """Revert one applied text/style operation without erasing later work.

        Only unchanged target properties may be reverted; a conflicting manual
        edit produces 409. Full redesign/section changes use version restoration.
        """
        self._version(version)
        self._owned(resume_id)
        templates = self.templates()
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            current = self._row(con, resume_id)
            if current["version"] != version:
                raise ResumeError("Document changed; reload before reverting", 409, "VERSION_CONFLICT")
            row = con.execute("SELECT data FROM visual_proposals WHERE user_id=? AND resume_id=? AND id=? AND decision='applied'", (self.user_id, resume_id, proposal_id)).fetchone()
            if row is None:
                raise ResumeError("Applied change not found", 404, "PROPOSAL_NOT_FOUND")
            proposal = json.loads(row["data"])
            if type(index) is not int or not 0 <= index < len(proposal["operations"]):
                raise ValueError("Invalid operation index")
            op, change = proposal["operations"][index], proposal["changes"][index]
            document = json.loads(current["document"])
            from studio_model import get_element
            element = get_element(document, op.get("element_id"))
            before, after = change.get("before", {}), change.get("after", {})
            if op["tool"] == "replace_text":
                if element["text"] != after.get("text") or element["rich_text"] != after.get("rich_text"):
                    raise ResumeError("This paragraph changed later; use the version history to compare", 409, "REVERT_CONFLICT")
                inverse = {"tool": "replace_text", "element_id": element["id"], "text": before["text"], "rich_text": before["rich_text"]}
            elif op["tool"] == "set_element_style":
                keys = op["style"]
                if any(element["style"][key] != after["style"][key] for key in keys):
                    raise ResumeError("This style changed later; use the version history to compare", 409, "REVERT_CONFLICT")
                inverse = {"tool": "set_element_style", "element_id": element["id"], "style": {key: before["style"][key] for key in keys}}
            else:
                raise ResumeError("Use version restoration for this operation", 422, "REVERT_UNSUPPORTED")
            updated, _, _ = apply_operations(document, [inverse], templates)
            return self._commit(con, resume_id, version, updated, [inverse])

    def restore(self, resume_id, version, restore_version):
        self._version(version)
        self._version(restore_version)
        self.get(resume_id)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT document FROM visual_versions WHERE user_id=? AND resume_id=? AND version=?", (self.user_id, resume_id, restore_version)).fetchone()
            if row is None:
                raise ResumeError("Version not found", 404, "VERSION_NOT_FOUND")
            return self._commit(con, resume_id, version, json.loads(row["document"]), [{"tool": "restore_version"}])

    def templates(self):
        with self.resumes._connect() as con:
            custom = [json.loads(row["data"]) for row in con.execute("SELECT data FROM visual_templates WHERE user_id=? ORDER BY updated_at DESC", (self.user_id,))]
        return copy.deepcopy(BUILTIN_TEMPLATES) + custom

    def save_template(self, data, document_id=None):
        if document_id:
            doc = self.get(document_id)
            body = next((element for element in doc["elements"] if element["type"] == "text"), None)
            data = {"name": data.get("name", "My template"), "description": data.get("description", ""),
                    "layout": doc["layout"], "style": body["style"] if body else {},
                    "pages": doc["pages"], "sections": doc["sections"], "elements": doc["elements"]}
            if doc["styles"]:
                data["tokens"] = doc["styles"]
        data = {**data, "id": "template-" + uuid.uuid4().hex}
        template = validate_template(data)
        with self.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT COUNT(*) FROM visual_templates WHERE user_id=?", (self.user_id,)).fetchone()[0] >= 100:
                raise ResumeError("Template quota reached", 400, "TEMPLATE_LIMIT")
            con.execute("INSERT INTO visual_templates VALUES(?,?,?,?)", (self.user_id, template["id"], _json(template), _now()))
        return template
