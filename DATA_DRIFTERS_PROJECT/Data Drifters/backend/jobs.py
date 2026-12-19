"""Job creation and ownership checks for synchronous development or Redis/RQ workers."""
from datetime import datetime, timezone
from uuid import uuid4

from flask import g
from flask_login import current_user
from redis import Redis
from rq import Queue
from sqlalchemy import select

from backend import config
from backend.database import db
from backend.models import ProcessingJob


def as_dict(record):
    return {
        "id": record.id,
        "case_id": record.case_id,
        "kind": record.kind,
        "status": record.status,
        "progress": record.progress,
        "result": record.result or {},
        "error": record.error,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def get_owned_job(job_id, owner_id):
    record = db.session.scalar(select(ProcessingJob).where(
        ProcessingJob.id == job_id,
        ProcessingJob.owner_id == int(owner_id),
    ))
    if not record:
        raise ValueError("Job not found or access denied.")
    return record


def start(kind, payload=None):
    if kind not in ("document", "analysis", "draft", "timeline"):
        raise ValueError("Unknown background job type.")
    record = ProcessingJob(
        id=uuid4().hex,
        case_id=g.case_id,
        owner_id=current_user.id,
        kind=kind,
        status="queued",
        progress=0,
        result={},
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db.session.add(record)
    db.session.commit()
    payload = payload or {}
    if config.SYNC_JOBS:
        from backend import tasks
        tasks.execute_job(record.id, kind, payload)
    else:
        try:
            queue = Queue("default", connection=Redis.from_url(config.REDIS_URL))
            queue.enqueue("backend.tasks.execute_job", record.id, kind, payload,
                          job_id=record.id, job_timeout=1800, result_ttl=3600)
        except Exception:
            record.status = "failed"
            record.error = "The background worker could not be reached."
            record.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            raise
    db.session.expire_all()
    return as_dict(db.session.get(ProcessingJob, record.id))
