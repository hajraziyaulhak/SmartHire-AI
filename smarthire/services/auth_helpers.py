import secrets
from functools import wraps
from flask import jsonify, redirect, request, session, url_for

from smarthire.extensions import db
from smarthire.models import AuditLog, Notification, User


def ensure_csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf() -> bool:
    expected = session.get("csrf_token")
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
    if not expected or not provided:
        return False
    return secrets.compare_digest(expected, provided)


def get_current_user() -> User | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        session.pop("user_id", None)
        return None
    return user


def login_required_api(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        return fn(user, *args, **kwargs)

    return wrapper


def role_required_api(*allowed_roles: str):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"error": "Authentication required."}), 401
            if user.role not in allowed_roles:
                return jsonify({"error": "You do not have permission to perform this action."}), 403
            return fn(user, *args, **kwargs)

        return wrapper

    return decorator


def login_required_page(allowed_roles: tuple[str, ...] | None = None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return redirect(url_for("pages.login_page", next=request.path))
            if allowed_roles and user.role not in allowed_roles:
                return redirect(url_for("pages.dashboard_redirect"))
            return fn(user, *args, **kwargs)

        return wrapper

    return decorator


def create_notification(
    user_id: int,
    title: str,
    message: str,
    category: str = "system",
    link_url: str | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title[:180],
        message=message,
        category=category[:40],
        link_url=link_url,
    )
    db.session.add(notif)
    return notif


def record_audit(
    actor_user_id: int | None,
    action: str,
    target_type: str | None = None,
    target_id: int | None = None,
    details: dict | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action[:80],
        target_type=target_type[:60] if target_type else None,
        target_id=target_id,
        details_json=details or {},
        ip_address=(request.headers.get("X-Forwarded-For", request.remote_addr or "")[:64]) if request else None,
    )
    db.session.add(entry)
    return entry
