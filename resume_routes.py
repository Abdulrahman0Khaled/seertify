"""Resume Studio integration. Identity and shared services come from the host app."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, render_template, request, send_file
from pydantic import ValidationError


def register_resume_routes(app, *, login_required, workspace, profile, archive, ai_service, tracker):
    from resume_model import from_profile, validate_resume, make_evidence
    from resume_store import ResumeStore, ResumeError
    from resume_intelligence import analyze_resume, suggestions, tailor_document, validate_rewrite, protected_resume_facts
    from resume_documents import (DocumentError, TEMPLATES, capabilities, ingest_document,
                                  render_document, validate_artifact)

    bp = Blueprint("resume_studio", __name__)
    log = logging.getLogger("ai_job_search.resume")

    def store(user):
        return ResumeStore(workspace(user), user["id"])

    def payload():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ResumeError("A JSON object is required.", 400, "INVALID_REQUEST")
        return data

    def revision(data):
        value = data.get("revision")
        if type(value) is not int or value < 1:
            raise ResumeError("Supply the current integer revision.", 428, "REVISION_REQUIRED")
        return value

    def guard(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (ResumeError, DocumentError) as exc:
                body = {"error": str(exc), "code": exc.code}
                if isinstance(getattr(exc, "usage", None), dict):
                    body["usage"] = exc.usage
                return jsonify(body), exc.status
            except ValidationError as exc:
                return jsonify(error="Resume fields do not match the supported schema.",
                               code="INVALID_RESUME", fields=[".".join(map(str, x["loc"]))
                               for x in exc.errors(include_input=False)[:20]]), 422
            except (ValueError, TypeError, KeyError, IndexError):
                return jsonify(error="Invalid resume request.", code="INVALID_REQUEST"), 400
            except (OSError, sqlite3.Error) as exc:
                # Exception text may contain personal data or private paths.
                log.error("resume operation failed: %s", request.endpoint)
                body = {"error": "Resume storage is temporarily unavailable.", "code": "RESUME_UNAVAILABLE"}
                if isinstance(getattr(exc, "usage", None), dict):
                    body["usage"] = exc.usage
                return jsonify(body), 503
        return wrapped

    @bp.before_request
    def same_origin():
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and
                    urlsplit(origin).netloc != request.host):
                return jsonify(error="Cross-site requests are not allowed.", code="CROSS_SITE_REQUEST"), 403

    @bp.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @bp.get("/resume-studio")
    @login_required
    def studio(user):
        response = app.make_response(render_template("resume_studio.html"))
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-src 'self' blob:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @bp.get("/api/resumes/capabilities")
    @login_required
    @guard
    def get_capabilities(user):
        available = capabilities()
        from ai_service import AIError
        try:
            remote = ai_service(user).resume_ocr_status()
        except (AIError, OSError, sqlite3.Error):
            remote = {"enabled": False, "code": "OCR_NOT_CONFIGURED", "requires_upload_choice": False}
        available["ingest"].update({"ocr": bool(remote.get("enabled")), "external_ocr": remote,
            "ocr_languages": remote.get("languages", []), "ocr_execution": "external_provider"})
        return jsonify(capabilities=available, templates=TEMPLATES,
                       schema_version="1.0", privacy="External document processing is optional per upload. Selected pages may contain contact details; normal local imports and exports do not call AI.")

    @bp.get("/api/resumes/jobs")
    @login_required
    @guard
    def jobs(user):
        query = str(request.args.get("q", ""))[:100]
        with archive()._connect() as connection:
            rows = connection.execute(
                "SELECT job_id,title,company,location FROM jobs WHERE COALESCE(is_duplicate,0)=0 AND (title LIKE ? "
                "OR company LIKE ?) ORDER BY last_seen_at DESC LIMIT 50",
                ("%" + query + "%", "%" + query + "%")).fetchall()
        return jsonify(jobs=[dict(row) for row in rows])

    def target(data):
        job_id = data.get("job_id")
        if job_id:
            if not isinstance(job_id, str) or len(job_id) > 240:
                raise ResumeError("Invalid job ID.")
            with archive()._connect() as connection:
                row = connection.execute(
                    "SELECT job_id,title,company,location,description,url,skills FROM jobs WHERE job_id=?",
                    (job_id,)).fetchone()
                if row is None:
                    raise ResumeError("Saved job not found.", 404, "JOB_NOT_FOUND")
                job = dict(row)
                job["requirements"] = [dict(x) for x in connection.execute(
                    "SELECT kind,value FROM job_requirements WHERE job_id=?", (job_id,))]
            job["source"] = "existing_job_archive"
        else:
            description = data.get("description", "")
            if not isinstance(description, str) or not 20 <= len(description) <= 30000:
                raise ResumeError("Select a saved job or supply 20–30000 characters of job description.")
            job = {"title": str(data.get("job_title", "Target role"))[:240],
                   "description": description, "source": "user_description"}
        job["snapshot_at"] = datetime.now(timezone.utc).isoformat()
        job["description_sha256"] = hashlib.sha256(job.get("description", "").encode()).hexdigest()
        return job

    @bp.route("/api/resumes", methods=["GET", "POST"])
    @login_required
    @guard
    def collection(user):
        service = store(user)
        if request.method == "GET":
            return jsonify(resumes=service.list())
        data = payload()
        if data.get("from_profile") is True:
            document = from_profile(profile(user))
        else:
            document = validate_resume(data.get("document", {}))
            if not document["evidence"]:
                document["evidence"] = make_evidence(document)
        result = service.create(document, title=data.get("title", "Master Resume"),
                                idempotency_key=request.headers.get("Idempotency-Key", ""))
        return jsonify(result), 201

    @bp.post("/api/resumes/import")
    @login_required
    @guard
    def import_resume(user):
        if request.form.get("mode", "rebuild") != "rebuild":
            raise ResumeError("Original DOCX layout editing is not available; use rebuild mode.",
                              422, "UNSUPPORTED_LAYOUT_MODE")
        file = request.files.get("file")
        if file is None:
            raise ResumeError("Choose a PDF, DOCX, TXT or supported JSON file.")
        blob = file.read(5 * 1024 * 1024 + 1)
        processing = request.form.get("processing_mode", "auto")
        if processing not in {"local", "auto", "external"}:
            raise ResumeError("Choose local, auto or external document processing.")
        is_pdf = str(file.filename or "").lower().endswith(".pdf")
        if processing == "external" and not is_pdf:
            raise ResumeError("External document processing currently accepts PDF files.", 415, "OCR_PDF_REQUIRED")
        if is_pdf and processing != "local":
            from resume_ingestion import ingest_pdf_hybrid
            processor = ai_service(user)
            result = ingest_pdf_hybrid(blob, file.filename or "upload.pdf", user_id=user["id"],
                ocr_service=processor, language_hint=request.form.get("language_hint", "auto"),
                processing_mode=processing)
        else:
            processing = "local"
            result = ingest_document(blob, file.filename or "upload")
        extraction = result["extraction"]
        extraction["text_sha256"] = hashlib.sha256(extraction["text"].encode("utf-8")).hexdigest()
        from resume_fact_guard import review_professional_facts
        extraction["fact_review"] = review_professional_facts(result["document"], [extraction["text"]])
        # Persist the full immutable transcript independently of editable fields.
        source = {**result["source"], "blob": blob, "extraction": extraction}
        try:
            item = store(user).create(result["document"], title=request.form.get("title") or file.filename,
                                      source=source, idempotency_key=request.headers.get("Idempotency-Key", ""))
        except Exception as exc:
            if result["extraction"].get("ocr_used"):
                if isinstance(exc, (ResumeError, DocumentError, OSError, sqlite3.Error)):
                    exc.usage = result.get("usage", {})
                try:
                    processor.clear_document_cache(user["id"], result["source"]["sha256"])
                except (OSError, sqlite3.Error):
                    log.error("resume OCR cache cleanup unavailable")
            raise
        return jsonify(**item, extraction=result["extraction"], mode="rebuild",
                       usage=result.get("usage", {"charged": False}), processing_mode=processing), 201

    @bp.route("/api/resumes/<resume_id>", methods=["GET", "PATCH", "DELETE"])
    @login_required
    @guard
    def item(user, resume_id):
        service = store(user)
        if request.method == "GET":
            return jsonify(service.get(resume_id))
        if request.method == "DELETE":
            current = service.get(resume_id)
            fingerprints = {entry.get("sha256") for entry in current.get("sources", [])}
            fingerprints.update(entry.get("source_id") for entry in current["document"].get("evidence", []))
            import re
            fingerprints = {value for value in fingerprints if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)}
            service.delete(resume_id)
            ai_database = workspace(user) / "ai.sqlite3"
            if fingerprints and ai_database.exists():
                from ai_service import AIService
                cache_service = AIService(db_path=ai_database)
                for fingerprint in fingerprints:
                    cache_service.clear_document_cache(user["id"], fingerprint)
            return jsonify(deleted=True)
        data = payload()
        return jsonify(service.update(resume_id, data["document"], revision(data), title=data.get("title")))

    @bp.get("/api/resumes/<resume_id>/versions")
    @login_required
    @guard
    def versions(user, resume_id):
        return jsonify(versions=store(user).versions(resume_id))

    @bp.post("/api/resumes/<resume_id>/restore")
    @login_required
    @guard
    def restore(user, resume_id):
        data = payload()
        if type(data.get("restore_revision")) is not int:
            raise ResumeError("Choose a saved revision.")
        return jsonify(store(user).restore(resume_id, data["restore_revision"], revision(data)))

    @bp.get("/api/resumes/<resume_id>/sources/<source_id>")
    @login_required
    @guard
    def source(user, resume_id, source_id):
        record = store(user).source(resume_id, source_id)
        return send_file(io.BytesIO(record["blob"]), mimetype="application/octet-stream", as_attachment=True,
                         download_name=record.get("filename", "source"))

    @bp.post("/api/resumes/<resume_id>/verify")
    @login_required
    @guard
    def verify(user, resume_id):
        data = payload()
        if data.get("confirmed") is not True:
            raise ResumeError("Explicit confirmation of the displayed facts is required.")
        service = store(user)
        current = service.get(resume_id)
        document = current["document"]
        paths = data.get("field_paths")
        if paths is not None and (not isinstance(paths, list) or not all(isinstance(x, str) for x in paths)):
            raise ResumeError("field_paths must be an array of field paths.")
        from resume_fact_guard import professional_fact_blockers
        blocking = [issue for issue in professional_fact_blockers(document)
                    if paths is None or issue["field_path"] in paths]
        if blocking:
            return jsonify(error="Correct conflicting facts or invalid dates before confirming them.",
                           code="FACT_REVIEW_REQUIRED", fact_review=current["fact_review"],
                           blockers=blocking[:80], blocker_count=len(blocking)), 422
        for entry in document.get("evidence", []):
            if paths is None or entry["field_path"] in paths:
                if entry["status"] not in {"missing", "conflicting"}:
                    entry["status"] = "verified"
                    entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        return jsonify(service.update(resume_id, document, revision(data)))

    @bp.post("/api/resumes/<resume_id>/analyze")
    @login_required
    @guard
    def analyze(user, resume_id):
        data = payload()
        current = store(user).get(resume_id)
        document = current["document"]
        job = target(data) if data.get("job_id") or data.get("description") else None
        return jsonify(**analyze_resume(document, job), fact_review=current["fact_review"])

    @bp.get("/api/resumes/<resume_id>/career-context")
    @login_required
    @guard
    def career_context(user, resume_id):
        from resume_career import confirmed_profile
        from career_engine import build_career_graph, categorize_gaps, compute_role_readiness
        item = store(user).get(resume_id)
        candidate = confirmed_profile(item["document"])
        graph = build_career_graph(candidate)
        role = str(request.args.get("target_role") or candidate.get("title") or "")[:200]
        gaps = categorize_gaps(graph, role) if role else None
        readiness = compute_role_readiness(graph, role, gap_analysis=gaps) if role else None
        return jsonify(resume_id=resume_id, revision=item["revision"], profile=candidate,
                       career_graph=graph, gap_analysis=gaps, readiness=readiness,
                       data_source="confirmed_resume_fields_and_existing_role_catalog",
                       limitations=["Learning recommendations are not candidate facts.",
                                    "Years of experience are not inferred from dates.",
                                    "Role catalog estimates are not live vacancy or hiring probabilities."])

    @bp.post("/api/resumes/<resume_id>/link-application")
    @login_required
    @guard
    def link_application(user, resume_id):
        data = payload()
        service = store(user)
        item = service.get(resume_id)
        export = service.export(resume_id, data.get("export_id", ""))
        if revision(data) != export["revision"]:
            raise ResumeError("Choose an export from the specified resume revision.", 409, "REVISION_CONFLICT")
        job = item.get("job_target") or {}
        company = str(job.get("company") or data.get("company") or "").strip()[:240]
        role = str(job.get("title") or data.get("role") or "").strip()[:240]
        if not company or not role:
            raise ResumeError("A target company and role are required for an application record.")
        reference = f"resume:{resume_id}:r{export['revision']}:{export['export_id']}"
        application_store = tracker(user)
        rows, _ = application_store.snapshot()
        if any(row.get("cv_file") == reference for row in rows):
            return jsonify(recorded=True, already_linked=True, reference=reference, submitted=False)
        row = {"date": datetime.now(timezone(timedelta(hours=3))).date().isoformat(), "company": company, "role": role,
               "status": "drafted", "source": job.get("url", ""), "cv_file": reference,
               "notes": "Resume version recorded in Resume Studio; no application was submitted."}
        application_store.add(row)
        return jsonify(recorded=True, reference=reference, submitted=False), 201

    @bp.post("/api/resumes/<resume_id>/tailor")
    @login_required
    @guard
    def tailor(user, resume_id):
        data = payload()
        service = store(user)
        current = service.get(resume_id)
        if revision(data) != current["revision"]:
            raise ResumeError("Resume changed; reload before tailoring.", 409, "REVISION_CONFLICT")
        if current.get("confirmation_status") != "confirmed":
            raise ResumeError("Review and confirm this resume revision before tailoring.", 422, "CV_CONFIRMATION_REQUIRED")
        job = target(data)
        document, changes = tailor_document(current["document"], job)
        job = {**job, "source_cv_id": resume_id, "source_cv_revision": current["revision"]}
        item = service.create(document, title=data.get("title") or f"{current['title']} · {job['title']}",
                              parent_id=resume_id, job_target=job,
                              idempotency_key=request.headers.get("Idempotency-Key", ""))
        return jsonify(**item, changes=changes), 201

    @bp.route("/api/resumes/<resume_id>/suggest", methods=["GET", "POST"])
    @login_required
    @guard
    def suggest(user, resume_id):
        service = store(user)
        current = service.get(resume_id)
        if request.method == "GET":
            return jsonify(suggestions=service.get_suggestions(resume_id),
                           guidance=suggestions(current["document"]))
        data = payload()
        if revision(data) != current["revision"]:
            raise ResumeError("Resume changed; reload before requesting a suggestion.", 409, "REVISION_CONFLICT")
        path = data.get("field_path", "")
        # Identity, employers, dates and credentials are edited by the user, never rewritten by AI.
        parts = path.split(".") if isinstance(path, str) else []
        allowed = path == "basics.summary" or (len(parts) == 4 and parts[0] in {"work", "projects"}
                    and parts[1].isdigit() and parts[2] == "highlights" and parts[3].isdigit())
        if not allowed:
            raise ResumeError("Choose a summary or a single experience/project bullet.")
        value = current["document"]
        for part in parts:
            value = value[int(part)] if isinstance(value, list) else value[part]
        if not isinstance(value, str) or not value.strip() or len(value) > 2400:
            raise ResumeError("Choose text between 1 and 2400 characters.")
        evidence = [x for x in current["document"]["evidence"] if x["field_path"] == path
                    and x["status"] in {"verified", "user_supplied"} and x.get("original_text") == value]
        if not evidence:
            raise ResumeError("Review and confirm this source field before requesting a rewrite.",
                              422, "EVIDENCE_REQUIRED")
        if data.get("use_ai") is not True:
            return jsonify(guidance=suggestions(current["document"]), usage={"charged": False})
        service_ai = ai_service(user)
        result = service_ai.rewrite_resume_fragment(user["id"], value, evidence,
                        language=current["document"]["language"], operation=data.get("operation", "rewrite"))
        if not result.get("ok"):
            return jsonify(error=result.get("error", "AI unavailable"), code=result.get("code"),
                           usage=result.get("usage", {})), 503
        proposal = result["data"]
        check = validate_rewrite(value, proposal["proposed_text"], evidence, protected_resume_facts(current["document"]))
        if not check.get("accepted", False):
            return jsonify(error="The proposal requires unsupported factual changes and was rejected.",
                           code="UNSUPPORTED_REWRITE", validation=check, usage=result.get("usage")), 422
        saved = service.add_suggestion(resume_id, {
            "field_path": path, "original_text": value, "proposed_text": proposal["proposed_text"],
            "reason": proposal["reason"], "evidence_ids": [x["id"] for x in evidence],
            "base_revision": current["revision"], "validation": check})
        return jsonify(suggestion=saved, usage=result.get("usage", {}), questions=proposal.get("questions", [])), 201

    @bp.post("/api/resumes/<resume_id>/suggestions/<suggestion_id>")
    @login_required
    @guard
    def decide(user, resume_id, suggestion_id):
        data = payload()
        if data.get("decision") not in {"accept", "reject"}:
            raise ResumeError("Choose accept or reject.")
        service = store(user)
        decision, edited = data["decision"], None
        if decision == "accept" and data.get("proposed_text") is not None:
            proposal = next((x for x in service.get_suggestions(resume_id) if x["id"] == suggestion_id), None)
            if proposal is None:
                raise ResumeError("Suggestion not found.", 404, "SUGGESTION_NOT_FOUND")
            if data["proposed_text"] != proposal["proposed_text"]:
                decision, edited = "edited", data["proposed_text"]
        return jsonify(service.decide_suggestion(resume_id, suggestion_id,
                decision, revision(data), proposed_text=edited))

    @bp.post("/api/resumes/<resume_id>/render")
    @login_required
    @guard
    def render(user, resume_id):
        data = payload()
        if not isinstance(data.get("format", "docx"), str) or data.get("format", "docx") not in {"docx", "pdf", "json", "txt", "md", "html"}:
            raise ResumeError("Choose a supported export format.", 400, "UNSUPPORTED_FORMAT")
        service = store(user)
        current = service.get(resume_id)
        if revision(data) != current["revision"]:
            raise ResumeError("Save or reload the current revision before exporting.", 409, "REVISION_CONFLICT")
        result = render_document(current["document"], format=data.get("format", "docx"),
                                 template_id=data.get("template_id", "ats-classic"))
        if result["validation"]["status"] == "failed":
            return jsonify(error="Export verification detected missing content.", code="EXPORT_VALIDATION_FAILED",
                           validation=result["validation"]), 422
        export = service.add_export(resume_id, current["revision"], data.get("format", "docx"),
                                     result["blob"], result["validation"])
        return jsonify(export=export, validation=result["validation"],
                       download_url=f"/api/resumes/{resume_id}/download?export_id={export['id']}"), 201

    @bp.get("/api/resumes/<resume_id>/download")
    @login_required
    @guard
    def download(user, resume_id):
        export = store(user).export(resume_id, request.args.get("export_id", ""))
        mime = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "pdf": "application/pdf", "json": "application/json", "txt": "text/plain; charset=utf-8",
                "html": "text/html; charset=utf-8", "md": "text/markdown; charset=utf-8"}
        return send_file(io.BytesIO(export["blob"]), mimetype=mime.get(export["format"], "application/octet-stream"),
                         as_attachment=True, download_name=f"resume-r{export['revision']}.{export['format']}")

    @bp.post("/api/resumes/<resume_id>/validate")
    @login_required
    @guard
    def validate(user, resume_id):
        data = payload()
        service = store(user)
        current = service.get(resume_id)
        if data.get("export_id"):
            export = service.export(resume_id, data["export_id"])
            # Stored validation refers to its immutable source revision, not the current one.
            return jsonify(validation=export["validation"], revision=export["revision"],
                           current_revision=current["revision"], stale=export["revision"] != current["revision"])
        return jsonify(analysis=analyze_resume(current["document"]), revision=current["revision"])

    app.register_blueprint(bp)
