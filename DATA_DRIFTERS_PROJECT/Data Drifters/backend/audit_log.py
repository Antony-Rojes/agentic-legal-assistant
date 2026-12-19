from flask import g
from flask_login import current_user

from backend.database import db
from backend.models import AuditLog


def record(action, case_id=None, entity_type=None, entity_id=None, details=None, commit=True):
    user_id = current_user.get_id() if current_user.is_authenticated else getattr(g, "worker_user_id", None)
    entry = AuditLog(
        user_id=int(user_id) if user_id is not None else None,
        case_id=case_id or getattr(g, "case_id", None),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
