import os
from uuid import uuid4

import click

from flask import Flask, Response, current_app, g, jsonify, request, send_file, send_from_directory
from flask_login import current_user
from werkzeug.utils import secure_filename

from backend import (
    analyzer, audit_log, auth, case_service, config, database, drafter, exporters, extractor, jobs, legal_research, qa,
    retrieval, storage, timeline, validator,
)
from backend.database import db
from backend.models import AuditLog
from sqlalchemy import select

app = Flask(__name__, static_folder=str(config.FRONTEND_DIR), static_url_path="/static")
database.init_app(app)
auth.init_app(app)

PUBLIC_ENDPOINTS = {"index", "static", "auth.login", "auth.register", "auth.me"}


@app.before_request
def authenticate_and_scope_case():
    if request.method == "OPTIONS" or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not current_user.is_authenticated:
        return jsonify(error="Authentication required.", code="authentication_required"), 401
    case_service.load_active_case()
    return None


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Cache-Control", "no-store" if request.path.startswith(("/case", "/ask", "/draft")) else "no-cache")
    return response


@app.errorhandler(413)
def upload_too_large(_error):
    return jsonify(error=f"PDF exceeds the {config.MAX_UPLOAD_MB} MB upload limit."), 413


@app.errorhandler(storage.ConcurrentCaseUpdate)
def concurrent_update(error):
    return jsonify(error=str(error), code="concurrent_update"), 409


def _summary(doc):
    return {
        "doc_id": doc["doc_id"],
        "filename": doc["filename"],
        "page_count": doc["page_count"],
        "ocr_pages": doc["ocr_pages"],
        "document_type": doc["document_type"],
        "chunk_count": len(doc["chunks"]),
        "facts": doc["facts"],
        "unverified_facts": doc["unverified_facts"],
        "extraction_error": doc.get("extraction_error"),
    }


def _body():
    body = request.get_json(silent=True)
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object.")
    return body


def _run(fn, *args, **kwargs):
    try:
        result = fn(*args, **kwargs)
        if isinstance(result, Response) or isinstance(result, tuple):
            return result
        return jsonify(result)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except storage.ConcurrentCaseUpdate:
        raise
    except Exception:
        current_app.logger.exception("Request failed: %s %s", request.method, request.path)
        return jsonify(error="The operation failed. Check the server log or try again."), 500


def _job_response(job):
    if job["status"] == "succeeded":
        return jsonify(job["result"])
    if job["status"] == "failed":
        return jsonify(error=job.get("error") or "The background operation failed.", job=job), 500
    return jsonify(job=job), 202


@app.get("/jobs/<job_id>")
def job_status(job_id):
    return _run(lambda: jobs.as_dict(jobs.get_owned_job(job_id, current_user.id)))


@app.get("/")
def index():
    return send_from_directory(config.FRONTEND_DIR, "index.html")


@app.get("/cases")
def cases():
    return jsonify(
        cases=case_service.list_cases(current_user.id),
        active_case_id=g.case_id,
    )


@app.post("/cases")
def create_case():
    body = _body()
    record = case_service.create_case(current_user.id, body.get("name") or "Untitled case")
    case_service.activate_case(record.id, current_user.id)
    audit_log.record("case.created", case_id=record.id, entity_type="case", entity_id=record.id, details={"name": record.name})
    return jsonify(case=record.as_dict(), cases=case_service.list_cases(current_user.id)), 201


@app.post("/cases/<case_id>/activate")
def activate_case(case_id):
    record = case_service.activate_case(case_id, current_user.id)
    return jsonify(case=record.as_dict())


@app.patch("/cases/<case_id>")
def rename_case(case_id):
    record = case_service.owned_case(case_id, current_user.id)
    if not record:
        return jsonify(error="Case not found or access denied."), 404
    name = " ".join(str(_body().get("name") or "").split())[:200]
    if not name:
        return jsonify(error="Case name is required."), 400
    record.name = name
    db.session.commit()
    audit_log.record("case.renamed", case_id=record.id, entity_type="case", entity_id=record.id)
    return jsonify(case=record.as_dict())


@app.post("/upload")
def upload():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify(error="No file received."), 400
    if not file.filename.lower().endswith(".pdf"):
        return jsonify(error="Only PDF files are supported."), 400

    filename = secure_filename(file.filename) or "document.pdf"
    upload_dir = storage.case_upload_dir()
    tmp_path = upload_dir / f"_tmp_{uuid4().hex}.pdf"
    final_path = None
    try:
        file.save(tmp_path)
        sha = extractor.file_hash(tmp_path)
        existing = storage.find_by_hash(sha)
        if existing:
            tmp_path.unlink(missing_ok=True)
            return jsonify(duplicate=True, doc_id=existing["doc_id"],
                           message=f"{filename} was already uploaded as {existing['doc_id']}.")
        doc_id = storage.reserve_doc_id()
        final_path = upload_dir / f"{doc_id}_{filename}"
        tmp_path.replace(final_path)
        job = jobs.start("document", {
            "path": str(final_path), "doc_id": doc_id, "filename": filename, "sha": sha,
        })
        audit_log.record("document.processing_started", entity_type="document", entity_id=doc_id,
                         details={"filename": filename, "job_id": job["id"]})
        return _job_response(job)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        if final_path:
            final_path.unlink(missing_ok=True)
        current_app.logger.exception("PDF upload failed")
        return jsonify(error="The PDF could not be processed. Check the server log or try again."), 500


@app.get("/case")
def get_case():
    store = storage.load_store()
    store["case_name"] = g.case_record.name
    store["cases"] = case_service.list_cases(current_user.id)
    if request.args.get("full") == "1":
        store.pop("embeddings", None)
        return jsonify(store)
    return jsonify(case_id=store["case_id"], case_name=store["case_name"],
                   documents=[_summary(doc) for doc in store["documents"]])


@app.get("/chunk/<chunk_id>")
def get_chunk(chunk_id):
    store = storage.load_store()
    for doc in store["documents"]:
        for index, chunk in enumerate(doc["chunks"]):
            if chunk["chunk_id"] == chunk_id:
                return jsonify(doc_id=doc["doc_id"], filename=doc["filename"], chunk=chunk,
                               before=doc["chunks"][index - 1] if index > 0 else None,
                               after=doc["chunks"][index + 1] if index + 1 < len(doc["chunks"]) else None)
    return jsonify(error=f"Chunk {chunk_id} is not in this case."), 404


@app.get("/pdf/<doc_id>")
def get_pdf(doc_id):
    store = storage.load_store()
    doc = next((item for item in store["documents"] if item["doc_id"] == doc_id), None)
    if not doc:
        return jsonify(error="Unknown document."), 404
    filename = f"{doc_id}_{secure_filename(doc['filename']) or 'document.pdf'}"
    path = storage.case_upload_dir() / filename
    if not path.exists() and not storage.current_case_id():
        path = config.UPLOAD_DIR / filename
    if not path.exists():
        return jsonify(error="The PDF file is no longer on disk."), 404
    return send_file(path, mimetype="application/pdf")


@app.delete("/documents/<doc_id>")
def delete_document(doc_id):
    def operation():
        removed = storage.delete_document(doc_id)
        filename = f"{doc_id}_{secure_filename(removed['filename']) or 'document.pdf'}"
        (storage.case_upload_dir() / filename).unlink(missing_ok=True)
        audit_log.record("document.deleted", entity_type="document", entity_id=doc_id)
        return {"ok": True, "doc_id": doc_id}
    return _run(operation)


@app.post("/reset")
def reset():
    record = case_service.create_case(current_user.id, "Untitled case")
    case_service.activate_case(record.id, current_user.id)
    audit_log.record("case.created", case_id=record.id, entity_type="case", entity_id=record.id)
    return jsonify(ok=True, case_id=record.id, case=record.as_dict())


@app.get("/audit")
def audit_trail():
    entries = db.session.scalars(select(AuditLog).where(
        AuditLog.case_id == g.case_id,
    ).order_by(AuditLog.created_at.desc()).limit(100)).all()
    return jsonify(entries=[{
        "id": entry.id,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": entry.entity_id,
        "details": entry.details,
        "created_at": entry.created_at.isoformat(),
    } for entry in entries])


@app.get("/timeline")
def get_timeline():
    store = storage.load_store()
    saved = (store.get("outputs") or {}).get("timeline")
    doc_ids = [doc["doc_id"] for doc in store["documents"]]
    if saved and saved.get("doc_ids") == doc_ids:
        return jsonify(saved)
    return jsonify(events=[], count=0, stale=bool(saved), doc_ids=doc_ids)


@app.post("/timeline")
def build_case_timeline():
    def operation():
        job = jobs.start("timeline", {})
        audit_log.record("timeline.started", entity_type="timeline", details={"job_id": job["id"]})
        return job
    return _run(lambda: _job_response(operation()))


@app.get("/legal/status")
def legal_status():
    return jsonify(legal_research.corpus_status())


@app.get("/legal/search")
def legal_search():
    def operation():
        try:
            k = int(request.args.get("k", 8))
        except (TypeError, ValueError):
            raise ValueError("k must be an integer.")
        return legal_research.search_legal_sources(request.args.get("query", ""), k=k)
    return _run(operation)


@app.get("/legal/sources/<source_key>")
def legal_source(source_key):
    return _run(legal_research.get_source, source_key)


@app.get("/draft-types")
def draft_types():
    return jsonify(analyzer.draft_type_list())


@app.post("/analyze")
def analyze():
    def operation():
        body = _body()
        job = jobs.start("analysis", {"draft_type": body.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE)})
        audit_log.record("case.analysis_started", entity_type="analysis", entity_id=body.get("draft_type"))
        return job
    return _run(lambda: _job_response(operation()))


@app.post("/retrieve")
def retrieve():
    def operation():
        body = _body()
        try:
            k = int(body.get("k", 8))
        except (TypeError, ValueError):
            raise ValueError("k must be an integer.")
        if not 1 <= k <= 50:
            raise ValueError("k must be between 1 and 50.")
        return retrieval.retrieve(body.get("query", ""), k=k,
                                  mode=body.get("mode", retrieval.DEFAULT_MODE),
                                  doc_ids=body.get("doc_ids"))
    return _run(operation)


def _draft(body):
    result = drafter.draft(body.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE),
                           instructions=str(body.get("instructions", ""))[:2000],
                           retrieval_mode=body.get("mode", retrieval.DEFAULT_MODE))
    result.pop("raw_sections", None)
    return result


@app.post("/draft")
def draft():
    def operation():
        body = _body()
        job = jobs.start("draft", {
            "draft_type": body.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE),
            "instructions": str(body.get("instructions", ""))[:2000],
            "mode": body.get("mode", retrieval.DEFAULT_MODE),
        })
        audit_log.record("draft.started", entity_type="draft", entity_id=body.get("draft_type"))
        return job
    return _run(lambda: _job_response(operation()))


@app.post("/draft/<draft_type>/review")
def review_draft_statement(draft_type):
    def operation():
        body = _body()
        try:
            sentence_index = int(body.get("sentence_index"))
        except (TypeError, ValueError):
            raise ValueError("sentence_index must be an integer.")
        return drafter.review_statement(
            draft_type,
            str(body.get("section_id") or ""),
            sentence_index,
            str(body.get("action") or ""),
            current_user.id,
            edited_text=body.get("edited_text"),
        )
    return _run(operation)


@app.post("/draft/<draft_type>/approve-all")
def approve_entire_draft(draft_type):
    return _run(drafter.approve_all, draft_type, current_user.id)


@app.get("/draft/<draft_type>.docx")
def draft_docx(draft_type):
    saved = (storage.load_store().get("outputs") or {}).get("drafts", {}).get(draft_type)
    if not saved:
        return jsonify(error="No saved draft of this type."), 404
    return send_file(exporters.draft_docx(saved), as_attachment=True, download_name=f"{draft_type}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.get("/draft/<draft_type>.pdf")
def draft_pdf(draft_type):
    saved = (storage.load_store().get("outputs") or {}).get("drafts", {}).get(draft_type)
    if not saved:
        return jsonify(error="No saved draft of this type."), 404
    return send_file(exporters.draft_pdf(saved), as_attachment=True, download_name=f"{draft_type}.pdf",
                     mimetype="application/pdf")


@app.get("/draft/<draft_type>.txt")
def draft_text(draft_type):
    store = storage.load_store()
    saved = (store.get("outputs") or {}).get("drafts", {}).get(draft_type)
    if not saved:
        return jsonify(error="No saved draft of this type."), 404
    return Response(drafter.as_text(saved), mimetype="text/plain",
                    headers={"Content-Disposition": f"attachment; filename={draft_type}.txt"})


def _validate(body):
    if body.get("sentences") is not None:
        chunks = drafter.all_chunks(storage.load_store()["documents"])
        sentences, removed, stats = validator.validate_sentences(body["sentences"], chunks)
        return {"sentences": sentences, "removed": removed, "validation": stats}
    return drafter.revalidate(body.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE))


@app.post("/validate")
def validate():
    return _run(lambda: _validate(_body()))


def _ask(body):
    history = body.get("history") if isinstance(body.get("history"), list) else []
    result = qa.answer(str(body.get("question", ""))[:1000], history=history,
                       mode=body.get("mode", retrieval.DEFAULT_MODE))
    result.pop("raw_sentences", None)
    return result


@app.post("/ask")
def ask():
    return _run(lambda: _ask(_body()))


@app.cli.command("legal-import")
@click.argument("path")
def legal_import_command(path):
    """Import an approved corpus JSON file: flask --app app.py legal-import PATH."""
    result = legal_research.import_file(path)
    print(result)


@app.cli.command("init-db")
def init_db():
    """Development shortcut; use flask db upgrade for managed deployments."""
    db.create_all()
    print("Database tables created.")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    debug = config.env_bool("FLASK_DEBUG", False)
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Starting Legal Assistant at http://{host}:{port}")
    app.run(debug=debug, port=port, host=host)
