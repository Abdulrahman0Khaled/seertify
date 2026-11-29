"""Host-authenticated import/export endpoints for the visual editor."""
from __future__ import annotations

import importlib.util
import io
import json
import logging
import shutil
import sqlite3
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request, send_file
from pydantic import ValidationError

from resume_documents import DocumentError
from resume_store import ResumeError, ResumeStore
from studio_documents import import_studio_document, render_studio_document, reconstruct_document
from studio_store import StudioStore


def register_studio_io_routes(app, *, login_required, workspace, ai_service):
    bp=Blueprint("visual_studio_io",__name__)
    def guard(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            try:
                return fn(*args,**kwargs)
            except (DocumentError,ResumeError) as exc:
                body={"error":str(exc),"code":exc.code}
                if isinstance(getattr(exc,"usage",None),dict):
                    body["usage"]=exc.usage
                response=jsonify(body)
                response.status_code=exc.status
                if exc.status in {429,503}:
                    response.headers["Retry-After"]="2"
                return response
            except (ValidationError,ValueError,TypeError,KeyError):
                return jsonify(error="Invalid document data.",code="INVALID_DOCUMENT"),422
            except (OSError,sqlite3.Error):
                logging.getLogger("ai_job_search.studio").error("Visual document storage unavailable: %s",request.endpoint)
                return jsonify(error="Document storage is unavailable.",code="STUDIO_UNAVAILABLE"),503
        return wrapped

    @bp.before_request
    def origin_guard():
        origin=request.headers.get("Origin")
        if request.method not in {"GET","HEAD","OPTIONS"} and (request.headers.get("Sec-Fetch-Site")=="cross-site" or
                (origin and urlsplit(origin).netloc!=request.host)):
            return jsonify(error="Cross-site request blocked.",code="CROSS_SITE_REQUEST"),403

    @bp.after_request
    def private_response(response):
        response.headers.update({"Cache-Control":"no-store, private","X-Content-Type-Options":"nosniff","Referrer-Policy":"same-origin"})
        return response

    @bp.get("/api/studio/io-capabilities")
    @login_required
    @guard
    def io_capabilities(user):
        from studio_render_routes import canonical_enabled
        status=ai_service(user).resume_ocr_status()
        return jsonify(import_formats=["pdf","docx","png","jpg","jpeg","webp","txt","json"],
            export_formats=["pdf","docx","html","json","png"],
            local_ocr=bool(shutil.which("tesseract") and importlib.util.find_spec("pytesseract")),
            pdf_renderer=bool(importlib.util.find_spec("weasyprint")),external_ocr=status,
            max_source_bytes=5*1024*1024,canonical_rendering=canonical_enabled())

    @bp.post("/api/studio/import")
    @login_required
    @guard
    def import_document(user):
        upload=request.files.get("file")
        if upload is None:
            raise DocumentError("Choose a document.")
        processing=request.form.get("processing_mode","auto")
        blob=upload.read(5*1024*1024+1)
        result=import_studio_document(blob,upload.filename or "upload",processing_mode=processing,
            ocr_service=ai_service(user) if processing!="local" else None,user_id=user["id"],
            reconstruction=request.form.get("reconstruction","professional"),
            language_hint=request.form.get("language_hint","auto"))
        canonical=ResumeStore(workspace(user),user["id"])
        # Preserve unclassified OCR/native lines in the professional content
        # before its first revision, so the visual editor and canonical API agree.
        visual=reconstruct_document({"id":"0"*32,"document":result["document"],"sources":[
            {**result["source"],"source_id":result["source"]["sha256"],"extraction":result["extraction"]}]})
        result["document"]=visual["content"]
        item=canonical.create(result["document"],title=request.form.get("title") or result["source"]["filename"],
            source={**result["source"],"blob":blob,"extraction":result["extraction"]},
            idempotency_key=request.headers.get("Idempotency-Key",""))
        # Reconstruction is validated above. If storage later becomes unavailable,
        # retain the recoverable source; an idempotent retry may refer to an existing resume.
        doc=StudioStore(workspace(user),user["id"]).get(item["id"])
        return jsonify(**item,visual_document=doc,extraction=result["extraction"],usage=result["usage"]),201

    @bp.post("/api/studio/resumes/<resume_id>/export")
    @login_required
    @guard
    def export_document(user,resume_id):
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            raise DocumentError("Supply an export JSON object.")
        doc=StudioStore(workspace(user),user["id"]).get(resume_id)
        if type(data.get("version_id")) is not int or data["version_id"]!=doc["version_id"]:
            raise ResumeError("The document changed. Save and export the current version.",409,"VERSION_CONFLICT")
        export_format=data.get("format","pdf")
        from studio_render_routes import canonical_enabled, canonical_legacy_export
        if export_format in {"pdf","png"} and canonical_enabled():
            return canonical_legacy_export(workspace,user,doc,export_format)
        artifact=render_studio_document(doc,export_format)
        response=send_file(io.BytesIO(artifact["blob"]),mimetype=artifact["mime"],as_attachment=True,
            download_name=artifact["filename"],max_age=0)
        validation={k:v for k,v in artifact["validation"].items() if k!="extracted_text"}
        response.headers["X-Studio-Validation"]=json.dumps(validation,ensure_ascii=True,separators=(",",":"))
        response.headers["X-Studio-Version"]=str(doc["version_id"])
        response.headers["X-Studio-Reflowed"]="false"
        return response

    from studio_render_routes import attach_canonical_routes
    attach_canonical_routes(bp,login_required=login_required,guard=guard,workspace=workspace)
    app.register_blueprint(bp)
