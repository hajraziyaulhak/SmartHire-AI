from flask import Blueprint, jsonify, request
from sqlalchemy import func, or_

from smarthire.extensions import db
from smarthire.models import Analysis, Application, AuditLog, Job, Notification, Resume, User
from smarthire.services.auth_helpers import (
    create_notification,
    login_required_api,
    record_audit,
    role_required_api,
)
from smarthire.services.gemini_service import GeminiServiceError, compare_candidates

api_ra_bp = Blueprint("api_ra", __name__, url_prefix="/api")


@api_ra_bp.get("/recruiter/candidates/search")
@role_required_api("recruiter", "admin")
def search_candidates(user: User):
    q = (request.args.get("q") or "").strip()
    location = (request.args.get("location") or "").strip()

    query = (
        db.session.query(Resume, User)
        .join(User, Resume.user_id == User.id)
        .filter(User.role == "candidate", User.is_active.is_(True), Resume.is_searchable.is_(True))
    )

    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                User.full_name.ilike(like),
                User.headline.ilike(like),
                Resume.title.ilike(like),
                Resume.extracted_text.ilike(like),
            )
        )
    if location:
        query = query.filter(User.location.ilike(f"%{location}%"))

    rows = query.order_by(Resume.is_primary.desc(), Resume.created_at.desc()).limit(60).all()

    seen_candidates = set()
    results = []
    for resume, cand in rows:
        if cand.id in seen_candidates:
            continue
        seen_candidates.add(cand.id)
        results.append(
            {
                "candidate_id": cand.id,
                "full_name": cand.full_name,
                "headline": cand.headline,
                "location": cand.location,
                "resume_id": resume.id,
                "resume_title": resume.title,
                "experience_years": resume.experience_years,
                "skills": resume.parsed_skills_json or cand.skills_json or [],
                "snippet": (resume.extracted_text or "")[:280],
            }
        )

    return jsonify({"candidates": results})


@api_ra_bp.post("/recruiter/candidates/compare")
@role_required_api("recruiter", "admin")
def recruiter_compare_candidates(user: User):
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    candidate_ids = data.get("candidate_ids") or []

    if not job_id:
        return jsonify({"error": "Select a target job posting to compare candidates against."}), 400
    if not isinstance(candidate_ids, list) or len(candidate_ids) < 2 or len(candidate_ids) > 4:
        return jsonify({"error": "Select between 2 and 4 candidates to compare."}), 400

    job = db.session.get(Job, int(job_id))
    if not job:
        return jsonify({"error": "Job not found."}), 404
    if user.role == "recruiter" and job.recruiter_id != user.id:
        return jsonify({"error": "Access denied to compare candidates for another recruiter's job."}), 403

    payload = []
    for cid in candidate_ids:
        cand = db.session.get(User, int(cid))
        if not cand or cand.role != "candidate":
            continue
        # Prefer the resume used in application to this job, else searchable primary resume
        app_row = (
            db.session.query(Application)
            .filter(Application.job_id == job.id, Application.candidate_id == cand.id)
            .first()
        )
        resume = app_row.resume if app_row else (
            db.session.query(Resume)
            .filter(Resume.user_id == cand.id, Resume.is_searchable.is_(True))
            .order_by(Resume.is_primary.desc(), Resume.created_at.desc())
            .first()
        )
        if not resume:
            return jsonify({"error": f"No accessible resume found for candidate #{cand.id}."}), 403
        payload.append(
            {
                "candidate_id": cand.id,
                "candidate_name": cand.full_name,
                "resume_id": resume.id,
                "resume_text": resume.extracted_text,
            }
        )

    if len(payload) < 2:
        return jsonify({"error": "At least 2 valid candidates with accessible resumes are required."}), 400

    try:
        result, model_name = compare_candidates(job.title, job.description, job.requirements, payload)
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    analysis = Analysis(
        user_id=user.id,
        resume_id=payload[0]["resume_id"],
        job_id=job.id,
        analysis_type="candidate_comparison",
        target_job_title=f"Candidate Comparison — {job.title}"[:200],
        job_description_snapshot=job.description[:10000],
        result_json=result,
        model_name=model_name,
    )
    db.session.add(analysis)
    db.session.flush()
    record_audit(user.id, "recruiter.compare_candidates", "analysis", analysis.id, {"job_id": job.id})
    db.session.commit()

    return jsonify({"analysis": analysis.to_dict()}), 201


@api_ra_bp.get("/notifications")
@login_required_api
def list_notifications(user: User):
    unread_only = request.args.get("unread") == "1"
    query = db.session.query(Notification).filter(Notification.user_id == user.id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    items = query.order_by(Notification.created_at.desc()).limit(60).all()
    unread_count = (
        db.session.query(func.count(Notification.id))
        .filter(Notification.user_id == user.id, Notification.is_read.is_(False))
        .scalar()
        or 0
    )
    return jsonify({"notifications": [n.to_dict() for n in items], "unread_count": unread_count})


@api_ra_bp.post("/notifications/<int:notif_id>/read")
@login_required_api
def mark_notification_read(user: User, notif_id: int):
    notif = db.session.get(Notification, notif_id)
    if not notif or notif.user_id != user.id:
        return jsonify({"error": "Notification not found."}), 404
    notif.is_read = True
    db.session.commit()
    return jsonify({"notification": notif.to_dict()})


@api_ra_bp.post("/notifications/read-all")
@login_required_api
def mark_all_notifications_read(user: User):
    db.session.query(Notification).filter(
        Notification.user_id == user.id, Notification.is_read.is_(False)
    ).update({"is_read": True})
    db.session.commit()
    return jsonify({"ok": True})


@api_ra_bp.get("/admin/analytics")
@role_required_api("admin")
def admin_analytics(user: User):
    role_rows = db.session.query(User.role, func.count(User.id)).group_by(User.role).all()
    role_counts = {r: c for r, c in role_rows}

    app_rows = db.session.query(Application.status, func.count(Application.id)).group_by(Application.status).all()
    app_counts = {s: c for s, c in app_rows}

    job_rows = db.session.query(Job.status, func.count(Job.id)).group_by(Job.status).all()
    job_counts = {s: c for s, c in job_rows}

    avg_ats = db.session.query(func.avg(Analysis.ats_score)).filter(Analysis.ats_score.isnot(None)).scalar()
    avg_match = db.session.query(func.avg(Analysis.match_score)).filter(Analysis.match_score.isnot(None)).scalar()

    totals = {
        "users": db.session.query(func.count(User.id)).scalar() or 0,
        "resumes": db.session.query(func.count(Resume.id)).scalar() or 0,
        "jobs": db.session.query(func.count(Job.id)).scalar() or 0,
        "applications": db.session.query(func.count(Application.id)).scalar() or 0,
        "analyses": db.session.query(func.count(Analysis.id)).scalar() or 0,
        "avg_ats_score": round(float(avg_ats), 1) if avg_ats is not None else None,
        "avg_match_score": round(float(avg_match), 1) if avg_match is not None else None,
    }

    recent_audits = (
        db.session.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()
    )

    return jsonify(
        {
            "totals": totals,
            "users_by_role": role_counts,
            "applications_by_status": app_counts,
            "jobs_by_status": job_counts,
            "recent_audit_logs": [a.to_dict() for a in recent_audits],
        }
    )


@api_ra_bp.get("/admin/users")
@role_required_api("admin")
def admin_list_users(user: User):
    role = (request.args.get("role") or "").strip()
    q = (request.args.get("q") or "").strip()
    query = db.session.query(User)
    if role:
        query = query.filter(User.role == role)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(User.full_name.ilike(like), User.email.ilike(like), User.company_name.ilike(like)))
    users = query.order_by(User.created_at.desc()).limit(200).all()
    return jsonify({"users": [u.to_dict() for u in users]})


@api_ra_bp.patch("/admin/users/<int:target_id>")
@role_required_api("admin")
def admin_update_user(user: User, target_id: int):
    target = db.session.get(User, target_id)
    if not target:
        return jsonify({"error": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    if "is_active" in data:
        new_active = bool(data["is_active"])
        if target.id == user.id and not new_active:
            return jsonify({"error": "You cannot deactivate your own administrator account."}), 400
        target.is_active = new_active

    if "role" in data:
        new_role = str(data["role"]).strip().lower()
        if new_role not in {"candidate", "recruiter", "admin"}:
            return jsonify({"error": "Invalid role."}), 400
        if target.id == user.id and new_role != "admin":
            return jsonify({"error": "You cannot demote your own administrator role."}), 400
        target.role = new_role

    create_notification(
        user_id=target.id,
        title="Account Permissions Updated",
        message=f"An administrator updated your account status (role: {target.role}, active: {target.is_active}).",
        category="system",
    )
    record_audit(
        user.id,
        "admin.user_update",
        "user",
        target.id,
        {"role": target.role, "is_active": target.is_active},
    )
    db.session.commit()
    return jsonify({"user": target.to_dict()})


@api_ra_bp.get("/admin/audit-logs")
@role_required_api("admin")
def admin_audit_logs(user: User):
    logs = db.session.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100).all()
    return jsonify({"audit_logs": [l.to_dict() for l in logs]})


@api_ra_bp.get("/admin/analyses")
@role_required_api("admin")
def admin_analyses(user: User):
    items = db.session.query(Analysis).order_by(Analysis.created_at.desc()).limit(100).all()
    return jsonify({"analyses": [a.to_dict() for a in items]})
