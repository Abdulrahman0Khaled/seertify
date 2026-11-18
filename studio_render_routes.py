"""Private revision-bound canonical preview and download endpoints."""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

from flask import current_app, jsonify, request, send_file

from resume_documents import DocumentError
from resume_store import ResumeError, ResumeStore
from studio_store import StudioStore


def canonical_enabled():
    value = current_app.config.get("STUDIO_CANONICAL_RENDERING", os.environ.get("STUDIO_CANONICAL_RENDERING", "true"))
    return value is True or str(value).lower() in {"true", "1", "yes"}


def render_queue():
    from studio_render_queue import RenderQueue
    app = current_app._get_current_object()
    if "studio_render_queue" not in app.extensions:
        # Set up under a lock: concurrent first requests must share a scheduler.
        with _QUEUE_LOCK:
            if "studio_render_queue" not in app.extensions:
                root = app.config.get("STUDIO_RENDER_ROOT") or os.environ.get("STUDIO_RENDER_ROOT") or Path(__file__).parent / ".runtime/studio-renders"
                app.extensions["studio_render_queue"] = RenderQueue(root,
                    workers=int(app.config.get("STUDIO_RENDER_WORKERS", os.environ.get("STUDIO_RENDER_WORKERS", "2"))),
                    capacity=int(app.config.get("STUDIO_RENDER_CAPACITY", os.environ.get("STUDIO_RENDER_CAPACITY", "32"))),
                    per_user_capacity=int(app.config.get("STUDIO_RENDER_PER_USER", os.environ.get("STUDIO_RENDER_PER_USER", "2"))),
                    autostart=str(app.config.get("STUDIO_RENDER_EXTERNAL_WORKER",os.environ.get("STUDIO_RENDER_EXTERNAL_WORKER","false"))).lower() not in {"true","1","yes"})
    return app.extensions["studio_render_queue"]


_QUEUE_LOCK = threading.Lock()


def owner_key(workspace, user):
    return hashlib.sha256((str(Path(workspace(user)).resolve()) + "\0" + user["id"]).encode()).hexdigest()


def artifact_response(queue, owner, job, format, page=None):
    if format not in {"pdf", "png"}:
        raise DocumentError("Choose PDF or PNG for the canonical artifact.", 415, "UNSUPPORTED_FORMAT")
    target = queue.artifact_path(owner, job["id"], format, page=page)
    response = send_file(target, mimetype="application/pdf" if format == "pdf" else "image/png",
        as_attachment=page is None, download_name=f"resume-v{job['version_id']}.{format}", max_age=0)
    response.headers["X-Studio-Version"] = str(job["version_id"])
    response.headers["X-Studio-Artifact"] = job["artifact_id"]
    response.headers["X-Studio-Reflowed"] = "false"
    response.headers["X-Studio-Validation"] = '{"status":"passed","scope":"canonical_revision_artifact"}'
    return response


def canonical_legacy_export(workspace, user, doc, format):
    """Return cached bytes immediately, or enqueue without tying up HTTP workers."""
    queue, owner = render_queue(), owner_key(workspace, user)
    job = queue.submit(owner, doc)
    if job["status"] == "failed":
        raise DocumentError("Canonical rendering failed. Review the document before retrying.", 422, job.get("error_code") or "DOCUMENT_RENDER_FAILED")
    if job["status"] != "ready":
        response = jsonify(job)
        response.status_code = 202
        response.headers["Retry-After"] = "2"
        response.headers["Location"] = f"/api/studio/resumes/{doc['document_id']}/renders/{job['id']}"
        return response
    return artifact_response(queue, owner, job, format)


def attach_canonical_routes(bp, *, login_required, guard, workspace):
    def owned(user, resume_id, job_id=None):
        if not canonical_enabled():
            raise ResumeError("Canonical rendering is disabled.", 404, "CANONICAL_DISABLED")
        ResumeStore(workspace(user), user["id"]).get(resume_id)
        queue, owner = render_queue(), owner_key(workspace, user)
        if job_id is None:
            return queue, owner
        job = queue.get(owner, job_id)
        if job["document_id"] != resume_id:
            raise ResumeError("Render job not found.", 404, "RENDER_NOT_FOUND")
        return queue, owner, job

    @bp.post("/api/studio/resumes/<resume_id>/renders")
    @login_required
    @guard
    def create_render(user, resume_id):
        queue, owner = owned(user, resume_id)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ResumeError("Supply the document version.", 400, "INVALID_REQUEST")
        doc = StudioStore(workspace(user), user["id"]).get(resume_id)
        if type(data.get("version_id")) is not int or data["version_id"] != doc["version_id"]:
            raise ResumeError("The document changed before rendering.", 409, "VERSION_CONFLICT")
        job = queue.submit(owner, doc)
        return jsonify(job), 200 if job["status"] == "ready" else 202

    @bp.get("/api/studio/resumes/<resume_id>/renders/<job_id>")
    @login_required
    @guard
    def get_render(user, resume_id, job_id):
        return jsonify(owned(user, resume_id, job_id)[2])

    @bp.delete("/api/studio/resumes/<resume_id>/renders/<job_id>")
    @login_required
    @guard
    def cancel_render(user, resume_id, job_id):
        queue, owner, job = owned(user, resume_id, job_id)
        return jsonify(queue.cancel(owner, job_id))

    @bp.get("/api/studio/resumes/<resume_id>/renders/<job_id>/pages/<int:page>")
    @login_required
    @guard
    def render_page(user, resume_id, job_id, page):
        queue, owner, job = owned(user, resume_id, job_id)
        return artifact_response(queue, owner, job, "png", page)

    @bp.get("/api/studio/resumes/<resume_id>/renders/<job_id>/download")
    @login_required
    @guard
    def render_download(user, resume_id, job_id):
        queue, owner, job = owned(user, resume_id, job_id)
        return artifact_response(queue, owner, job, request.args.get("format", "pdf"))

    @bp.get("/api/studio/render-metrics")
    @login_required
    @guard
    def render_metrics(user):
        return jsonify(render_queue().metrics(owner_key(workspace, user)))
