import os
from flask import Blueprint, jsonify, request, send_file

from smarthire.extensions import db
from smarthire.models import Application, Job, Resume, User
from smarthire.services.auth_helpers import create_notification, login_required_api, record_audit
from smarthire.services.resume_parser import (
    ResumeParseError,
    resolve_private_resume_path,
    save_and_extract_resume,
)

api_resumes_bp = Blueprint("api_resumes", __name__, url_prefix="/api/resumes")


def _can_access_resume(user: User, resume: Resume) -> bool:
    if user.role == "admin":
        return True
    if resume.user_id == user.id:
        return True
    if user.role == "recruiter":
        if resume.is_searchable:
            return True
        applied = (
            db.session.query(Application.id)
            .join(Job, Application.job_id == Job.id)
            .filter(Application.resume_id == resume.id, Job.recruiter_id == user.id)
            .first()
        )
        return applied is not None
    return False


@api_resumes_bp.get("")
@login_required_api
def list_resumes(user: User):
    resumes = (
        db.session.query(Resume)
        .filter(Resume.user_id == user.id)
        .order_by(Resume.is_primary.desc(), Resume.created_at.desc())
        .all()
    )
    return jsonify({"resumes": [r.to_dict(include_text=False) for r in resumes]})


@api_resumes_bp.post("")
@login_required_api
def upload_resume(user: User):
    if "file" not in request.files:
        return jsonify({"error": "No file attached under field 'file'."}), 400

    file_storage = request.files["file"]
    title = (request.form.get("title") or "").strip()
    is_searchable = str(request.form.get("is_searchable", "true")).lower() in ("1", "true", "yes", "on")

    try:
        parsed = save_and_extract_resume(user.id, file_storage)
    except ResumeParseError as exc:
        return jsonify({"error": str(exc)}), 400

    has_existing = db.session.query(Resume.id).filter(Resume.user_id == user.id).first() is not None
    resume = Resume(
        user_id=user.id,
        title=(title or parsed["original_filename"])[:200],
        original_filename=parsed["original_filename"][:255],
        stored_path=parsed["stored_path"],
        file_type=parsed["file_type"],
        file_size_bytes=parsed["file_size_bytes"],
        extracted_text=parsed["extracted_text"],
        parsed_skills_json=[],
        is_primary=not has_existing,
        is_searchable=is_searchable,
    )
    db.session.add(resume)
    db.session.flush()

    create_notification(
        user_id=user.id,
        title="Resume Uploaded & Extracted",
        message=f"'{resume.title}' was parsed successfully ({len(resume.extracted_text)} characters extracted).",
        category="analysis",
        link_url="/candidate/analyzer",
    )
    record_audit(user.id, "resume.upload", "resume", resume.id, {"file_type": resume.file_type})
    db.session.commit()

    return jsonify({"resume": resume.to_dict(include_text=True)}), 201


@api_resumes_bp.get("/<int:resume_id>")
@login_required_api
def get_resume(user: User, resume_id: int):
    resume = db.session.get(Resume, resume_id)
    if not resume:
        return jsonify({"error": "Resume not found."}), 404
    if not _can_access_resume(user, resume):
        return jsonify({"error": "Access denied to this resume."}), 403
    return jsonify({"resume": resume.to_dict(include_text=True)})


@api_resumes_bp.get("/<int:resume_id>/download")
@login_required_api
def download_resume(user: User, resume_id: int):
    resume = db.session.get(Resume, resume_id)
    if not resume:
        return jsonify({"error": "Resume not found."}), 404
    if not _can_access_resume(user, resume):
        return jsonify({"error": "Access denied to this resume."}), 403

    resolved = resolve_private_resume_path(resume.stored_path)
    if not resolved:
        return jsonify({"error": "Stored resume file is missing on server."}), 404

    mimetype = (
        "application/pdf"
        if resume.file_type == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    response = send_file(
        resolved,
        mimetype=mimetype,
        as_attachment=True,
        download_name=resume.original_filename,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@api_resumes_bp.patch("/<int:resume_id>")
@login_required_api
def update_resume(user: User, resume_id: int):
    resume = db.session.get(Resume, resume_id)
    if not resume:
        return jsonify({"error": "Resume not found."}), 404
    if resume.user_id != user.id and user.role != "admin":
        return jsonify({"error": "You can only update your own resumes."}), 403

    data = request.get_json(silent=True) or {}
    if "title" in data:
        t = (data.get("title") or "").strip()
        if t:
            resume.title = t[:200]
    if "is_searchable" in data:
        resume.is_searchable = bool(data.get("is_searchable"))
    if data.get("is_primary") is True:
        db.session.query(Resume).filter(Resume.user_id == resume.user_id).update({"is_primary": False})
        resume.is_primary = True

    db.session.commit()
    return jsonify({"resume": resume.to_dict(include_text=False)})


@api_resumes_bp.delete("/<int:resume_id>")
@login_required_api
def delete_resume(user: User, resume_id: int):
    resume = db.session.get(Resume, resume_id)
    if not resume:
        return jsonify({"error": "Resume not found."}), 404
    if resume.user_id != user.id and user.role != "admin":
        return jsonify({"error": "You can only delete your own resumes."}), 403

    in_use = db.session.query(Application.id).filter(Application.resume_id == resume.id).first()
    if in_use:
        return jsonify(
            {"error": "This resume is attached to an active job application and cannot be deleted."}
        ), 409

    resolved = resolve_private_resume_path(resume.stored_path)
    if resolved and os.path.exists(resolved):
        try:
            os.remove(resolved)
        except OSError:
            pass

    record_audit(user.id, "resume.delete", "resume", resume.id, {})
    db.session.delete(resume)
    db.session.commit()
    return jsonify({"ok": True})
