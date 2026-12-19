"""RQ task entry point. Every task re-binds the user and case before storage access."""
from datetime import datetime, timezone
from pathlib import Path

from backend import analyzer, drafter, extractor, retrieval, storage, timeline
from backend.database import db
from backend.models import ProcessingJob


def _summary(doc):
    return {
        "doc_id": doc["doc_id"], "filename": doc["filename"], "page_count": doc["page_count"],
        "ocr_pages": doc["ocr_pages"], "document_type": doc["document_type"],
        "chunk_count": len(doc["chunks"]), "facts": doc["facts"],
        "unverified_facts": doc["unverified_facts"], "extraction_error": doc.get("extraction_error"),
    }


def _update(record, **values):
    for key, value in values.items():
        setattr(record, key, value)
    record.updated_at = datetime.now(timezone.utc)
    db.session.commit()


def execute_job(job_id, kind, payload):
    # Imported lazily so RQ can resolve this function without circular application imports.
    from app import app
    with app.app_context():
        record = db.session.get(ProcessingJob, job_id)
        if not record:
            raise ValueError("Processing job record is missing.")
        if record.status == "succeeded":
            return record.result
        _update(record, status="running", progress=10, error=None)
        try:
            with storage.use_case(record.case_id, record.owner_id):
                if kind == "document":
                    path = Path(payload["path"])
                    doc = extractor.process_pdf(path, payload["doc_id"], payload["filename"], payload["sha"])
                    storage.add_document(doc)
                    result = {"duplicate": False, "document": _summary(doc)}
                elif kind == "analysis":
                    result = analyzer.analyze_case(payload.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE))
                elif kind == "draft":
                    result = drafter.draft(
                        payload.get("draft_type", analyzer.DEFAULT_DRAFT_TYPE),
                        instructions=payload.get("instructions", ""),
                        retrieval_mode=payload.get("mode") or retrieval.DEFAULT_MODE,
                    )
                    result.pop("raw_sections", None)
                elif kind == "timeline":
                    result = timeline.build_timeline()
                else:
                    raise ValueError("Unknown job type.")
            _update(record, status="succeeded", progress=100, result=result)
            return result
        except Exception as exc:
            db.session.rollback()
            if kind == "document" and payload.get("path"):
                Path(payload["path"]).unlink(missing_ok=True)
            failed = db.session.get(ProcessingJob, job_id)
            _update(failed, status="failed", progress=100,
                    error="The operation failed. Check the worker log or try again.", result={})
            app.logger.exception("Background job %s (%s) failed: %s", job_id, kind, exc)
            return {}
