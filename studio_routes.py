"""Authenticated API for the visual editor; host identity is never client input."""
from __future__ import annotations

import logging
import sqlite3
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, render_template, render_template_string, request, redirect, url_for
from pydantic import ValidationError

from resume_store import ResumeError
from studio_agent import inspect_layout, plan_document_edit, selection_context
from studio_model import TOOL_FIELDS, get_element
from studio_store import StudioStore


def register_studio_routes(app, *, login_required, workspace, ai_service, profile=None):
    bp = Blueprint("visual_resume_studio", __name__)
    log = logging.getLogger("ai_job_search.studio")

    def store(user):
        return StudioStore(workspace(user), user["id"])

    def payload():
        value = request.get_json(silent=True)
        if not isinstance(value, dict):
            raise ResumeError("A JSON object is required", 400, "INVALID_REQUEST")
        return value

    def guard(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except ResumeError as exc:
                body = {"error": str(exc), "code": exc.code}
                if hasattr(exc, "usage"):
                    body["usage"] = exc.usage
                if hasattr(exc, "provider_code"):
                    body["provider_code"] = exc.provider_code
                if getattr(exc, "incident_id", None):
                    body["incident_id"] = exc.incident_id
                if hasattr(exc, "current_version"):
                    body["current_version"] = exc.current_version
                return jsonify(body), exc.status
            except ValidationError as exc:
                return jsonify(error="Visual document data did not pass validation", code="INVALID_STUDIO_DOCUMENT", fields=[".".join(str(k) for k in item["loc"]) for item in exc.errors(include_input=False)[:20]]), 422
            except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                return jsonify(error="Invalid visual editor request", code="INVALID_REQUEST"), 422
            except (OSError, sqlite3.Error):
                log.error("visual editor storage failure endpoint=%s", request.endpoint)
                return jsonify(error="Visual editor storage is temporarily unavailable", code="STUDIO_UNAVAILABLE"), 503
        return wrapped

    @bp.before_request
    def same_origin():
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and urlsplit(origin).netloc != request.host):
                return jsonify(error="Cross-site requests are not allowed", code="CROSS_SITE_REQUEST"), 403

    @bp.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @bp.get("/resume-studio/visual")
    @login_required
    def editor(user):
        import hashlib
        draft_id = request.args.get("resume", "")
        if draft_id:
            from cv_drafts import CVDraftStore
            try:
                draft = CVDraftStore(workspace(user)).get(draft_id)
            except (KeyError, ValueError):
                draft = None
            if draft:
                return render_template_string("""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>فتح المسودة</title><h1>فتح {{ name }} في الاستوديو</h1><p>سيُنشأ سجل مستقل للتحرير.</p><form method="post" action="{{ action }}"><button type="submit">إنشاء نسخة وفتحها</button></form><a href="/app/resumes">العودة إلى المسودات</a></html>""", name=draft.get("name"), action=url_for("visual_resume_studio.import_draft", draft_id=draft_id))
        response = app.make_response(render_template("visual_resume_studio.html", studio_scope=hashlib.sha256(user["id"].encode()).hexdigest()[:24]))
        response.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; worker-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @bp.post("/api/studio/import-draft/<draft_id>")
    @login_required
    @guard
    def import_draft(draft_id, user):
        import hashlib
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        parsed = urlsplit(origin or "")
        if request.headers.get("Sec-Fetch-Site") == "cross-site" or parsed.netloc != request.host or parsed.scheme != request.scheme:
            return jsonify(error="Cross-site requests are not allowed"), 403
        from cv_drafts import CVDraftStore
        try:
            draft = CVDraftStore(workspace(user)).get(draft_id)
        except (KeyError, ValueError):
            return jsonify(error="Draft not found"), 404
        from cv_parser import parse_cv
        from resume_model import from_parsed
        text = draft["body_markdown"]
        document = from_parsed(parse_cv(text), raw=text)
        item = store(user).resumes.create(document, title=draft.get("name") or "سيرة ذاتية", idempotency_key="cv-draft:" + draft_id + ":" + str(draft["revision"]) + ":" + hashlib.sha256((draft.get("name") or "").encode()).hexdigest()[:12])
        return redirect(url_for("visual_resume_studio.editor", design="orbit", resume=item["id"]))

    @bp.get("/api/studio/capabilities")
    @login_required
    @guard
    def capabilities(user):
        return jsonify(schema_version="1.0", tools=sorted(TOOL_FIELDS), modes=["ats", "free"],
            selection="stable_element_id_and_character_range", proposals_require_acceptance=True,
            model_planning="existing_ai_service_structured_output", storage="private_revisioned_sqlite")

    @bp.route("/api/studio/builder/drafts", methods=["GET", "POST"])
    @login_required
    @guard
    def builder_drafts(user):
        from studio_builder import BuilderStore
        builder = BuilderStore(store(user))
        if request.method == "GET":
            return jsonify(drafts=builder.list())
        return jsonify(builder.save(payload().get("state", {}))), 201

    @bp.route("/api/studio/builder/drafts/<draft_id>", methods=["GET", "PATCH", "DELETE"])
    @login_required
    @guard
    def builder_draft(user, draft_id):
        from studio_builder import BuilderStore
        builder = BuilderStore(store(user))
        if request.method == "GET":
            return jsonify(builder.get(draft_id))
        data = payload()
        if request.method == "DELETE":
            return jsonify(builder.delete(draft_id, data.get("revision")))
        return jsonify(builder.save(data.get("state"), draft_id, data.get("revision")))

    @bp.post("/api/studio/builder/drafts/<draft_id>/finish")
    @login_required
    @guard
    def finish_builder(user, draft_id):
        from studio_builder import BuilderStore
        return jsonify(BuilderStore(store(user)).finish(draft_id, payload().get("revision"))), 201

    @bp.get("/api/studio/builder/profile")
    @login_required
    @guard
    def builder_profile(user):
        from resume_model import from_profile
        return jsonify(document=from_profile(profile(user) if profile else {}))

    @bp.post("/api/studio/builder/extract")
    @login_required
    @guard
    def builder_extract(user):
        from studio_builder import extract_answers, extract_with_provider
        data = payload()
        from studio_builder import BuilderState
        skipped = BuilderState(skipped_sections=data.get("skipped_sections", [])).skipped_sections
        if data.get("use_provider") is True:
            return jsonify(extract_with_provider(ai_service(user), user["id"], data.get("text"), data.get("document", {}), skipped))
        result = extract_answers(data.get("text"), data.get("document", {}))
        result["proposals"] = [p for p in result["proposals"] if p["path"].split(".")[0] not in skipped]
        return jsonify(result)

    @bp.post("/api/studio/resumes/<resume_id>/variant")
    @login_required
    @guard
    def variant(user, resume_id):
        data = payload()
        service = store(user)
        current = service.get(resume_id)
        if service._version(data.get("version_id")) != current["version_id"]:
            raise ResumeError("Document changed; reload before creating a variant", 409, "VERSION_CONFLICT")
        job = data.get("job") or {}
        if not isinstance(job, dict) or set(job) - {"title", "description"} or any(not isinstance(v, str) or len(v) > 30000 for v in job.values()):
            raise ValueError("Invalid target job")
        # Preserve the exact design and evidence in a new independently owned
        # document. Master history and facts remain untouched.
        import copy
        from resume_store import _json, _now
        design = copy.deepcopy(current)
        if data.get("tailor") is True and job:
            from resume_intelligence import tailor_document
            from studio_model import reflow_document, validate_studio_document
            from collections import defaultdict, deque
            import json
            tailored, _ = tailor_document(current["content"], job)
            positions = defaultdict(deque)
            for index, entry in enumerate(tailored["work"]):
                positions[json.dumps(entry, sort_keys=True)].append(index)
            mapping = {index: positions[json.dumps(entry, sort_keys=True)].popleft() for index, entry in enumerate(current["content"]["work"])}
            for element in design["elements"]:
                parts = element["field_path"].split(".")
                if len(parts) > 2 and parts[0] == "work":
                    element["field_path"] = ".".join(["work", str(mapping[int(parts[1])]), *parts[2:]])
            work_elements = sorted((e for e in design["elements"] if e["field_path"].startswith("work.")), key=lambda e: (int(e["field_path"].split(".")[1]), e["reading_order"]))
            orders = sorted(e["reading_order"] for e in work_elements)
            for order, element in zip(orders, work_elements):
                element["reading_order"] = order
            design["content"] = tailored
            design = validate_studio_document(reflow_document(design))
        item = service.resumes.create(design["content"], data.get("title") or "Resume variant", parent_id=resume_id, job_target=job,
                                      idempotency_key=request.headers.get("Idempotency-Key", ""))
        design.update(document_id=item["id"], version_id=1, agent_operations=[])
        with service.resumes._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if not con.execute("SELECT 1 FROM visual_documents WHERE user_id=? AND resume_id=?", (service.user_id, item["id"])).fetchone():
                encoded, now = _json(design), _now()
                con.execute("INSERT INTO visual_documents(user_id,resume_id,version,document,updated_at,canonical_revision) VALUES(?,?,?,?,?,?)", (service.user_id, item["id"], 1, encoded, now, item["revision"]))
                con.execute("INSERT INTO visual_versions VALUES(?,?,?,?,?,?)", (service.user_id, item["id"], 1, encoded, "[]", now))
        return jsonify(service.resumes.get(item["id"])), 201

    @bp.route("/api/studio/resumes/<resume_id>", methods=["GET", "PATCH"])
    @login_required
    @guard
    def document(user, resume_id):
        service = store(user)
        if request.method == "GET":
            return jsonify(service.get(resume_id))
        data = payload()
        return jsonify(service.update(resume_id, data.get("version_id"), data.get("operations")))

    @bp.post("/api/studio/resumes/<resume_id>/preview")
    @login_required
    @guard
    def preview(user, resume_id):
        data = payload()
        return jsonify(store(user).preview(resume_id, data.get("version_id"), data.get("operations")))

    @bp.post("/api/studio/resumes/<resume_id>/title")
    @login_required
    @guard
    def rename(user, resume_id):
        data = payload()
        return jsonify(store(user).rename(resume_id, data.get("version_id"), data.get("title")))

    @bp.post("/api/studio/resumes/<resume_id>/verify")
    @login_required
    @guard
    def verify(user, resume_id):
        data = payload()
        return jsonify(store(user).verify(resume_id, data.get("version_id"), confirmed=data.get("confirmed"), field_paths=data.get("field_paths")))

    @bp.post("/api/studio/resumes/<resume_id>/proposals/<proposal_id>/apply")
    @login_required
    @guard
    def apply(user, resume_id, proposal_id):
        return jsonify(store(user).decision(resume_id, proposal_id, payload().get("version_id"), apply=True))

    @bp.post("/api/studio/resumes/<resume_id>/proposals/<proposal_id>/reject")
    @login_required
    @guard
    def reject(user, resume_id, proposal_id):
        return jsonify(store(user).decision(resume_id, proposal_id))

    @bp.get("/api/studio/resumes/<resume_id>/versions")
    @login_required
    @guard
    def versions(user, resume_id):
        service = store(user)
        return jsonify(versions=service.versions(resume_id), individual_changes=service.applied_changes(resume_id))

    @bp.post("/api/studio/compare")
    @login_required
    @guard
    def compare(user):
        data = payload()
        return jsonify(store(user).compare(data.get("left"),data.get("right")))

    @bp.post("/api/studio/resumes/<resume_id>/restore-difference")
    @login_required
    @guard
    def restore_difference(user,resume_id):
        data = payload()
        return jsonify(store(user).restore_difference(resume_id,data.get("version_id"),data.get("source"),data.get("expected"),data.get("change_id")))

    @bp.post("/api/studio/resumes/<resume_id>/revert-change")
    @login_required
    @guard
    def revert_change(user, resume_id):
        data = payload()
        return jsonify(store(user).revert_change(resume_id, data.get("version_id"), data.get("proposal_id"), data.get("index")))

    @bp.post("/api/studio/resumes/<resume_id>/restore")
    @login_required
    @guard
    def restore(user, resume_id):
        data = payload()
        return jsonify(store(user).restore(resume_id, data.get("version_id"), data.get("restore_version")))

    @bp.post("/api/studio/resumes/<resume_id>/undo")
    @login_required
    @guard
    def undo(user, resume_id):
        data = payload()
        version = data.get("version_id")
        if type(version) is not int or version <= 1:
            raise ResumeError("No earlier version is available", 422, "NO_UNDO")
        return jsonify(store(user).restore(resume_id, version, version - 1))

    @bp.post("/api/studio/resumes/<resume_id>/sync")
    @login_required
    @guard
    def sync(user, resume_id):
        return jsonify(store(user).sync(resume_id, payload().get("version_id")))

    @bp.route("/api/studio/templates", methods=["GET", "POST"])
    @login_required
    @guard
    def templates(user):
        service = store(user)
        if request.method == "GET":
            return jsonify(templates=service.templates())
        data = payload()
        document_id = data.pop("document_id", None)
        return jsonify(template=service.save_template(data.get("template", data), document_id)), 201

    @bp.post("/api/studio/resumes/<resume_id>/inspect")
    @login_required
    @guard
    def inspect(user, resume_id):
        doc = store(user).get(resume_id)
        data = payload()
        tool = data.get("tool", "inspect_document")
        if tool == "inspect_document":
            return jsonify(document=doc)
        if tool == "inspect_layout":
            return jsonify(layout=inspect_layout(doc))
        if tool == "get_element":
            return jsonify(element=get_element(doc, data.get("element_id")))
        if tool == "get_selected_text":
            return jsonify(selection=selection_context(doc, data.get("selection")))
        if tool in {"analyze_resume", "compare_job"}:
            from resume_intelligence import analyze_resume
            return jsonify(analysis=analyze_resume(doc["content"], data.get("job")))
        raise ResumeError("Unknown inspection tool", 422, "INVALID_OPERATION")

    @bp.post("/api/studio/resumes/<resume_id>/template-preview")
    @login_required
    @guard
    def template_preview(user, resume_id):
        from studio_model import apply_operations
        data = payload()
        service = store(user)
        current = service.get(resume_id)
        if service._version(data.get("version_id")) != current["version_id"] and data.get("allow_latest") is not True:
            raise ResumeError("Document changed; refresh the preview", 409, "VERSION_CONFLICT")
        document, _, warnings = apply_operations(current, [{"tool": "apply_template", "template_id": data.get("template_id")}], service.templates())
        return jsonify(document=document, warnings=warnings)

    @bp.post("/api/studio/resumes/<resume_id>/agent")
    @login_required
    @guard
    def agent(user, resume_id):
        data = payload()
        service = store(user)
        doc = service.get(resume_id)
        version = service._version(data.get("version_id"))
        if version != doc["version_id"]:
            raise ResumeError("The document changed; reload before asking the agent", 409, "VERSION_CONFLICT")
        result = plan_document_edit(ai_service(user), user["id"], doc, data.get("instruction"), selection=data.get("selection"), job=data.get("job"), templates=service.templates())
        if result.get("operations"):
            proposal = service.preview(resume_id, version, result["operations"], agent=True, message=result.get("message", ""))
            proposal["usage"] = result.get("usage", {})
            proposal["warnings"] += result.get("warnings", [])
            return jsonify(proposal)
        return jsonify(result)

    app.register_blueprint(bp)
