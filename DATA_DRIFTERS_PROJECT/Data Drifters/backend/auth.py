import re

from flask import Blueprint, jsonify, request, session
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from sqlalchemy import select

from backend import audit_log, case_service
from backend.database import db
from backend.models import User

bp = Blueprint("auth", __name__, url_prefix="/auth")
login_manager = LoginManager()
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


@login_manager.user_loader
def load_user(user_id):
    try:
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active else None
    except (TypeError, ValueError):
        return None


@login_manager.unauthorized_handler
def unauthorized():
    return jsonify(error="Authentication required.", code="authentication_required"), 401


def init_app(app):
    login_manager.init_app(app)
    app.register_blueprint(bp)


def _body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError("Send a JSON object.")
    return body


def _credentials(body):
    email = str(body.get("email") or "").strip().lower()[:320]
    password = str(body.get("password") or "")
    if not EMAIL_RE.fullmatch(email):
        raise ValueError("Enter a valid email address.")
    if not 10 <= len(password) <= 128:
        raise ValueError("Password must contain between 10 and 128 characters.")
    return email, password


@bp.post("/register")
def register():
    try:
        body = _body()
        email, password = _credentials(body)
        display_name = " ".join(str(body.get("display_name") or "").split())[:120]
        if db.session.scalar(select(User).where(User.email == email)):
            raise ValueError("An account with this email already exists.")
        user = User(email=email, display_name=display_name or email.split("@")[0])
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        record = case_service.create_case(user.id, "My first case", commit=False)
        db.session.commit()
        login_user(user, remember=False)
        session["active_case_id"] = record.id
        audit_log.record("user.registered", case_id=record.id, entity_type="user", entity_id=user.id)
        return jsonify(user=user.as_dict(), case=record.as_dict()), 201
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 400
    except Exception:
        db.session.rollback()
        raise


@bp.post("/login")
def login():
    try:
        body = _body()
        email, password = _credentials(body)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    user = db.session.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not user.check_password(password):
        return jsonify(error="Invalid email or password."), 401
    login_user(user, remember=bool(body.get("remember")))
    record = case_service.ensure_case(user.id)
    session["active_case_id"] = record.id
    audit_log.record("user.logged_in", case_id=record.id, entity_type="user", entity_id=user.id)
    return jsonify(user=user.as_dict(), case=record.as_dict())


@bp.post("/logout")
@login_required
def logout():
    audit_log.record("user.logged_out", entity_type="user", entity_id=current_user.id)
    logout_user()
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
def me():
    if not current_user.is_authenticated:
        return jsonify(authenticated=False)
    record = case_service.load_active_case()
    return jsonify(
        authenticated=True,
        user=current_user.as_dict(),
        active_case=record.as_dict(),
        cases=case_service.list_cases(current_user.id),
    )
