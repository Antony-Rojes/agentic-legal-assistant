from uuid import uuid4

from flask import g, session
from flask_login import current_user
from sqlalchemy import select

from backend import storage
from backend.database import db
from backend.models import LegalCase


def owned_case(case_id, owner_id):
    if not case_id:
        return None
    return db.session.scalar(select(LegalCase).where(
        LegalCase.id == case_id,
        LegalCase.owner_id == int(owner_id),
    ))


def create_case(owner_id, name="Untitled case", commit=True):
    name = " ".join(str(name or "").split())[:200] or "Untitled case"
    case_id = f"case_{uuid4().hex}"
    record = LegalCase(
        id=case_id,
        owner_id=int(owner_id),
        name=name,
        state=storage.empty_store(case_id),
    )
    db.session.add(record)
    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return record


def list_cases(owner_id):
    records = db.session.scalars(select(LegalCase).where(
        LegalCase.owner_id == int(owner_id),
    ).order_by(LegalCase.updated_at.desc())).all()
    return [record.as_dict() for record in records]


def ensure_case(owner_id):
    record = db.session.scalar(select(LegalCase).where(
        LegalCase.owner_id == int(owner_id),
    ).order_by(LegalCase.updated_at.desc()).limit(1))
    return record or create_case(owner_id)


def activate_case(case_id, owner_id):
    record = owned_case(case_id, owner_id)
    if not record:
        raise ValueError("Case not found or access denied.")
    session["active_case_id"] = record.id
    g.case_id = record.id
    g.case_record = record
    return record


def load_active_case():
    """Resolve the request's case and verify ownership before any storage access."""
    g.case_id = None
    g.case_record = None
    if not current_user.is_authenticated:
        return None
    record = owned_case(session.get("active_case_id"), current_user.id)
    if record is None:
        record = ensure_case(current_user.id)
        session["active_case_id"] = record.id
    g.case_id = record.id
    g.case_record = record
    return record
