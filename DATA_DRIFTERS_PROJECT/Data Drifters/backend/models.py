from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from backend.database import db


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(320), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(120), nullable=False, default="")
    password_hash = db.Column(db.String(512), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    cases = db.relationship("LegalCase", back_populates="owner", lazy="dynamic")

    @property
    def is_active(self):
        return self.active

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def as_dict(self):
        return {"id": self.id, "email": self.email, "display_name": self.display_name}


class LegalCase(db.Model):
    __tablename__ = "legal_cases"

    id = db.Column(db.String(48), primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    state = db.Column(db.JSON, nullable=False, default=dict)
    version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User", back_populates="cases")

    def as_dict(self):
        state = self.state or {}
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "document_count": len(state.get("documents") or []),
            "draft_count": len(((state.get("outputs") or {}).get("drafts") or {})),
            "version": self.version,
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    case_id = db.Column(db.String(48), db.ForeignKey("legal_cases.id"), nullable=True, index=True)
    action = db.Column(db.String(100), nullable=False, index=True)
    entity_type = db.Column(db.String(60), nullable=True)
    entity_id = db.Column(db.String(100), nullable=True)
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class ProcessingJob(db.Model):
    __tablename__ = "processing_jobs"

    id = db.Column(db.String(64), primary_key=True)
    case_id = db.Column(db.String(48), db.ForeignKey("legal_cases.id"), nullable=False, index=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    kind = db.Column(db.String(60), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="queued", index=True)
    progress = db.Column(db.Integer, nullable=False, default=0)
    result = db.Column(db.JSON, nullable=False, default=dict)
    error = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class DraftReview(db.Model):
    __tablename__ = "draft_reviews"
    __table_args__ = (db.UniqueConstraint("case_id", "draft_type", "section_id", "sentence_index"),)

    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.String(48), db.ForeignKey("legal_cases.id"), nullable=False, index=True)
    draft_type = db.Column(db.String(60), nullable=False)
    section_id = db.Column(db.String(100), nullable=False)
    sentence_index = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="pending")
    edited_text = db.Column(db.Text, nullable=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class LegalSource(db.Model):
    __tablename__ = "legal_sources"

    id = db.Column(db.Integer, primary_key=True)
    source_key = db.Column(db.String(200), unique=True, nullable=False, index=True)
    title = db.Column(db.String(500), nullable=False)
    provision = db.Column(db.String(200), nullable=True, index=True)
    jurisdiction = db.Column(db.String(100), nullable=False, default="India")
    text = db.Column(db.Text, nullable=False)
    source_url = db.Column(db.String(2000), nullable=False)
    effective_from = db.Column(db.String(20), nullable=True)
    effective_to = db.Column(db.String(20), nullable=True)
    retrieved_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    checksum = db.Column(db.String(64), unique=True, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)

    def as_dict(self, include_text=True):
        data = {
            "source_key": self.source_key,
            "title": self.title,
            "provision": self.provision,
            "jurisdiction": self.jurisdiction,
            "source_url": self.source_url,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "retrieved_at": self.retrieved_at.isoformat() if self.retrieved_at else None,
            "checksum": self.checksum,
        }
        if include_text:
            data["text"] = self.text
        return data
