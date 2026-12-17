from flask import Blueprint, jsonify, request, session
from sqlalchemy import text

from smarthire.extensions import db
from smarthire.models import User
from smarthire.services.auth_helpers import (
    create_notification,
    ensure_csrf_token,
    get_current_user,
    login_required_api,
    record_audit,
)

api_auth_bp = Blueprint("api_auth", __name__, url_prefix="/api")


def _admin_exists() -> bool:
    return db.session.query(User.id).filter(User.role == "admin").first() is not None


@api_auth_bp.get("/health")
def health_check():
    db_ok = False
    db_version = None
    try:
        row = db.session.execute(text("SELECT VERSION()")).first()
        db_ok = True
        db_version = row[0] if row else None
    except Exception as exc:
        return jsonify({"status": "degraded", "database": False, "error": str(exc)}), 500

    from flask import current_app
    import os

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    gemini_configured = bool(current_app.config.get("GEMINI_API_KEY"))

    return jsonify(
        {
            "status": "ok",
            "database": db_ok,
            "mysql_version": db_version,
            "gemini_configured": gemini_configured,
            "upload_dir_ready": os.path.isdir(upload_dir),
        }
    )


@api_auth_bp.get("/auth/me")
def auth_me():
    user = get_current_user()
    from flask import current_app

    return jsonify(
        {
            "authenticated": user is not None,
            "user": user.to_dict() if user else None,
            "csrf_token": ensure_csrf_token(),
            "admin_setup_required": not _admin_exists(),
            "bootstrap_passcode_enabled": bool(current_app.config.get("ADMIN_BOOTSTRAP_PASSCODE")),
        }
    )


@api_auth_bp.post("/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or "").strip()
    role = (data.get("role") or "candidate").strip().lower()
    company_name = (data.get("company_name") or "").strip() or None
    headline = (data.get("headline") or "").strip() or None
    location = (data.get("location") or "").strip() or None
    admin_passcode = (data.get("admin_passcode") or "").strip()

    if not email or "@" not in email or len(email) > 255:
        return jsonify({"error": "Please enter a valid email address."}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters long."}), 400
    if not full_name or len(full_name) < 2:
        return jsonify({"error": "Full name is required."}), 400
    if role not in {"candidate", "recruiter", "admin"}:
        return jsonify({"error": "Invalid account role selected."}), 400

    if role == "recruiter" and not company_name:
        return jsonify({"error": "Company name is required for recruiter accounts."}), 400

    if role == "admin":
        from flask import current_app
        import secrets

        configured_passcode = current_app.config.get("ADMIN_BOOTSTRAP_PASSCODE", "")
        has_admin = _admin_exists()
        if configured_passcode:
            if not admin_passcode or not secrets.compare_digest(admin_passcode, configured_passcode):
                return jsonify({"error": "Invalid administrator setup passcode."}), 403
        elif has_admin:
            return jsonify(
                {"error": "An administrator account already exists. Ask an existing admin to grant access."}
            ), 403

    existing = db.session.query(User).filter(User.email == email).first()
    if existing:
        return jsonify({"error": "An account with this email already exists."}), 409

    user = User(
        email=email,
        full_name=full_name,
        role=role,
        company_name=company_name,
        headline=headline,
        location=location,
        skills_json=[],
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    create_notification(
        user_id=user.id,
        title="Welcome to SmartHire AI",
        message=(
            "Your account is ready. Upload a PDF or DOCX resume to run an ATS audit."
            if role == "candidate"
            else "Your recruiter workspace is ready. Post an open role to begin reviewing candidates."
            if role == "recruiter"
            else "Administrator access initialized. Platform analytics and user controls are active."
        ),
        category="system",
        link_url="/dashboard",
    )
    record_audit(user.id, "user.register", "user", user.id, {"role": role})
    db.session.commit()

    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    csrf_token = ensure_csrf_token()

    return jsonify(
        {
            "user": user.to_dict(),
            "csrf_token": csrf_token,
            "redirect_url": f"/{user.role}/dashboard",
        }
    ), 201


@api_auth_bp.post("/auth/setup-admin")
def setup_admin():
    if _admin_exists():
        return jsonify({"error": "Initial administrator has already been claimed."}), 409

    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or "").strip() or "Platform Administrator"

    if not email or "@" not in email:
        return jsonify({"error": "A valid email address is required."}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters long."}), 400
    if db.session.query(User).filter(User.email == email).first():
        return jsonify({"error": "This email is already registered."}), 409

    admin = User(
        email=email,
        full_name=full_name,
        role="admin",
        headline="System Administrator",
        is_active=True,
    )
    admin.set_password(password)
    db.session.add(admin)
    db.session.flush()
    record_audit(admin.id, "admin.bootstrap", "user", admin.id, {})
    db.session.commit()

    session.clear()
    session.permanent = True
    session["user_id"] = admin.id
    csrf_token = ensure_csrf_token()

    return jsonify(
        {
            "user": admin.to_dict(),
            "csrf_token": csrf_token,
            "redirect_url": "/admin/dashboard",
        }
    ), 201


@api_auth_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = db.session.query(User).filter(User.email == email).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid email or password."}), 401
    if not user.is_active:
        return jsonify({"error": "This account has been deactivated by an administrator."}), 403

    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    csrf_token = ensure_csrf_token()
    record_audit(user.id, "user.login", "user", user.id, {"role": user.role})
    db.session.commit()

    return jsonify(
        {
            "user": user.to_dict(),
            "csrf_token": csrf_token,
            "redirect_url": f"/{user.role}/dashboard",
        }
    )


@api_auth_bp.post("/auth/logout")
def logout():
    user = get_current_user()
    if user:
        record_audit(user.id, "user.logout", "user", user.id, {})
        db.session.commit()
    session.clear()
    return jsonify({"ok": True})


@api_auth_bp.patch("/account/profile")
@login_required_api
def update_profile(user: User):
    data = request.get_json(silent=True) or {}
    if "full_name" in data:
        name = (data.get("full_name") or "").strip()
        if len(name) < 2:
            return jsonify({"error": "Full name must be at least 2 characters."}), 400
        user.full_name = name[:150]
    if "company_name" in data:
        user.company_name = ((data.get("company_name") or "").strip() or None)
    if "headline" in data:
        user.headline = ((data.get("headline") or "").strip()[:220] or None)
    if "bio" in data:
        user.bio = ((data.get("bio") or "").strip() or None)
    if "location" in data:
        user.location = ((data.get("location") or "").strip()[:140] or None)
    if "skills" in data:
        skills = data.get("skills")
        if isinstance(skills, str):
            skills = [s.strip() for s in skills.split(",") if s.strip()]
        elif isinstance(skills, list):
            skills = [str(s).strip() for s in skills if str(s).strip()]
        else:
            return jsonify({"error": "Skills must be a list or comma-separated string."}), 400
        user.skills_json = skills[:40]

    record_audit(user.id, "user.profile_update", "user", user.id, {})
    db.session.commit()
    return jsonify({"user": user.to_dict()})


@api_auth_bp.post("/account/password")
@login_required_api
def change_password(user: User):
    data = request.get_json(silent=True) or {}
    current_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""

    if not user.check_password(current_pw):
        return jsonify({"error": "Current password is incorrect."}), 400
    if len(new_pw) < 8:
        return jsonify({"error": "New password must be at least 8 characters."}), 400

    user.set_password(new_pw)
    record_audit(user.id, "user.password_change", "user", user.id, {})
    db.session.commit()
    return jsonify({"ok": True, "message": "Password updated successfully."})
