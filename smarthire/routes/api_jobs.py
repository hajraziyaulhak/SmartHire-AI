from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from smarthire.extensions import db
from smarthire.models import Analysis, Application, Job, Resume, User
from smarthire.services.auth_helpers import (
    create_notification,
    login_required_api,
    record_audit,
    role_required_api,
)
from smarthire.services.gemini_service import GeminiServiceError, match_resume_to_job

api_jobs_bp = Blueprint("api_jobs", __name__, url_prefix="/api")

VALID_APP_STATUSES = {
    "submitted",
    "under_review",
    "shortlisted",
    "interview",
    "offered",
    "rejected",
    "withdrawn",
}


@api_jobs_bp.get("/jobs")
def list_jobs():
    from smarthire.services.auth_helpers import get_current_user

    user = get_current_user()
    q = (request.args.get("q") or "").strip()
    location = (request.args.get("location") or "").strip()
    emp_type = (request.args.get("employment_type") or "").strip()
    exp_level = (request.args.get("experience_level") or "").strip()
    status = (request.args.get("status") or "").strip()
    mine = request.args.get("mine") == "1"

    query = db.session.query(Job)

    if mine and user and user.role == "recruiter":
        query = query.filter(Job.recruiter_id == user.id)
    elif user and user.role == "admin" and status:
        query = query.filter(Job.status == status)
    elif user and user.role == "admin" and request.args.get("all") == "1":
        pass
    else:
        query = query.filter(Job.status == (status or "open"))

    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Job.title.ilike(like),
                Job.company_name.ilike(like),
                Job.description.ilike(like),
                Job.requirements.ilike(like),
            )
        )
    if location:
        query = query.filter(Job.location.ilike(f"%{location}%"))
    if emp_type:
        query = query.filter(Job.employment_type == emp_type)
    if exp_level:
        query = query.filter(Job.experience_level == exp_level)

    jobs = query.order_by(Job.created_at.desc()).limit(100).all()

    applied_job_ids = set()
    if user and user.role == "candidate":
        rows = (
            db.session.query(Application.job_id)
            .filter(Application.candidate_id == user.id, Application.status != "withdrawn")
            .all()
        )
        applied_job_ids = {r[0] for r in rows}

    payload = []
    for j in jobs:
        d = j.to_dict()
        d["has_applied"] = j.id in applied_job_ids
        payload.append(d)

    return jsonify({"jobs": payload})


@api_jobs_bp.post("/jobs")
@role_required_api("recruiter", "admin")
def create_job(user: User):
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    company_name = (data.get("company_name") or user.company_name or "").strip()
    location = (data.get("location") or "").strip()
    description = (data.get("description") or "").strip()
    requirements = (data.get("requirements") or "").strip()

    if not title or not company_name or not location or not description or not requirements:
        return jsonify(
            {"error": "Title, company name, location, description, and requirements are all required."}
        ), 400

    skills = data.get("required_skills") or []
    if isinstance(skills, str):
        skills = [s.strip() for s in skills.split(",") if s.strip()]
    elif isinstance(skills, list):
        skills = [str(s).strip() for s in skills if str(s).strip()]

    salary_min = data.get("salary_min")
    salary_max = data.get("salary_max")
    salary_min = int(salary_min) if salary_min not in (None, "") else None
    salary_max = int(salary_max) if salary_max not in (None, "") else None

    job = Job(
        recruiter_id=user.id,
        title=title[:200],
        company_name=company_name[:180],
        department=(data.get("department") or "").strip()[:120] or None,
        location=location[:150],
        employment_type=(data.get("employment_type") or "full_time").strip()[:40],
        experience_level=(data.get("experience_level") or "mid").strip()[:40],
        salary_min=salary_min,
        salary_max=salary_max,
        currency=(data.get("currency") or "USD").strip()[:10],
        description=description,
        requirements=requirements,
        required_skills_json=skills[:40],
        status="open",
    )
    db.session.add(job)
    db.session.flush()
    record_audit(user.id, "job.create", "job", job.id, {"title": job.title})
    db.session.commit()
    return jsonify({"job": job.to_dict()}), 201


@api_jobs_bp.get("/jobs/<int:job_id>")
def get_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found."}), 404
    return jsonify({"job": job.to_dict()})


@api_jobs_bp.patch("/jobs/<int:job_id>")
@role_required_api("recruiter", "admin")
def update_job(user: User, job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found."}), 404
    if job.recruiter_id != user.id and user.role != "admin":
        return jsonify({"error": "You can only modify your own job postings."}), 403

    data = request.get_json(silent=True) or {}
    for field in ("title", "company_name", "department", "location", "employment_type", "experience_level", "currency"):
        if field in data and data[field] is not None:
            setattr(job, field, str(data[field]).strip())
    if "description" in data and data["description"]:
        job.description = str(data["description"]).strip()
    if "requirements" in data and data["requirements"]:
        job.requirements = str(data["requirements"]).strip()
    if "status" in data and data["status"] in {"open", "paused", "closed"}:
        job.status = data["status"]
    if "salary_min" in data:
        job.salary_min = int(data["salary_min"]) if data["salary_min"] not in (None, "") else None
    if "salary_max" in data:
        job.salary_max = int(data["salary_max"]) if data["salary_max"] not in (None, "") else None
    if "required_skills" in data:
        skills = data["required_skills"]
        if isinstance(skills, str):
            skills = [s.strip() for s in skills.split(",") if s.strip()]
        elif isinstance(skills, list):
            skills = [str(s).strip() for s in skills if str(s).strip()]
        job.required_skills_json = skills[:40]

    record_audit(user.id, "job.update", "job", job.id, {"status": job.status})
    db.session.commit()
    return jsonify({"job": job.to_dict()})


@api_jobs_bp.delete("/jobs/<int:job_id>")
@role_required_api("recruiter", "admin")
def delete_job(user: User, job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found."}), 404
    if job.recruiter_id != user.id and user.role != "admin":
        return jsonify({"error": "You can only delete your own job postings."}), 403
    record_audit(user.id, "job.delete", "job", job.id, {"title": job.title})
    db.session.delete(job)
    db.session.commit()
    return jsonify({"ok": True})


@api_jobs_bp.post("/jobs/<int:job_id>/apply")
@role_required_api("candidate")
def apply_to_job(user: User, job_id: int):
    job = db.session.get(Job, job_id)
    if not job or job.status != "open":
        return jsonify({"error": "This job is not open for applications."}), 404

    data = request.get_json(silent=True) or {}
    resume_id = data.get("resume_id")
    cover_note = (data.get("cover_note") or "").strip() or None
    run_ai_match = bool(data.get("run_ai_match", False))

    if not resume_id:
        return jsonify({"error": "Please select a resume before applying."}), 400

    resume = db.session.get(Resume, int(resume_id))
    if not resume or resume.user_id != user.id:
        return jsonify({"error": "Selected resume does not belong to your account."}), 403

    existing = (
        db.session.query(Application)
        .filter(Application.job_id == job.id, Application.candidate_id == user.id)
        .first()
    )
    if existing and existing.status != "withdrawn":
        return jsonify({"error": "You have already applied to this position."}), 409

    # Reuse latest job match analysis if already computed, or run Gemini match if requested
    latest_match = (
        db.session.query(Analysis)
        .filter(
            Analysis.user_id == user.id,
            Analysis.resume_id == resume.id,
            Analysis.job_id == job.id,
            Analysis.analysis_type == "job_match",
        )
        .order_by(Analysis.created_at.desc())
        .first()
    )

    match_score = latest_match.match_score if latest_match else None
    analysis_id = latest_match.id if latest_match else None

    if run_ai_match and not latest_match:
        try:
            result, model_name = match_resume_to_job(
                resume.extracted_text, job.title, job.description, job.requirements
            )
            analysis = Analysis(
                user_id=user.id,
                resume_id=resume.id,
                job_id=job.id,
                analysis_type="job_match",
                target_job_title=job.title[:200],
                job_description_snapshot=job.description[:10000],
                ats_score=result.get("ats_score"),
                match_score=result.get("match_score"),
                keyword_score=result.get("keyword_score"),
                experience_score=result.get("experience_score"),
                result_json=result,
                model_name=model_name,
            )
            db.session.add(analysis)
            db.session.flush()
            match_score = analysis.match_score
            analysis_id = analysis.id
        except GeminiServiceError as exc:
            return jsonify({"error": str(exc)}), exc.status_code

    if existing and existing.status == "withdrawn":
        existing.resume_id = resume.id
        existing.cover_note = cover_note
        existing.match_score = match_score
        existing.analysis_id = analysis_id
        existing.status = "submitted"
        application = existing
    else:
        application = Application(
            job_id=job.id,
            candidate_id=user.id,
            resume_id=resume.id,
            analysis_id=analysis_id,
            cover_note=cover_note,
            match_score=match_score,
            status="submitted",
        )
        db.session.add(application)

    db.session.flush()
    create_notification(
        user_id=job.recruiter_id,
        title="New Candidate Application",
        message=f"{user.full_name} applied for '{job.title}'.",
        category="application",
        link_url="/recruiter/applicants",
    )
    create_notification(
        user_id=user.id,
        title="Application Submitted",
        message=f"Your application for '{job.title}' at {job.company_name} has been received.",
        category="application",
        link_url="/candidate/applications",
    )
    record_audit(user.id, "application.create", "application", application.id, {"job_id": job.id})
    db.session.commit()

    return jsonify({"application": application.to_dict(include_recruiter_notes=False)}), 201


@api_jobs_bp.get("/applications")
@login_required_api
def list_applications(user: User):
    status = (request.args.get("status") or "").strip()
    job_id = request.args.get("job_id")

    query = db.session.query(Application)
    include_notes = False

    if user.role == "candidate":
        query = query.filter(Application.candidate_id == user.id)
    elif user.role == "recruiter":
        include_notes = True
        query = query.join(Job, Application.job_id == Job.id).filter(Job.recruiter_id == user.id)
    elif user.role == "admin":
        include_notes = True

    if job_id:
        query = query.filter(Application.job_id == int(job_id))
    if status:
        query = query.filter(Application.status == status)

    apps = query.order_by(Application.updated_at.desc()).limit(200).all()
    return jsonify({"applications": [a.to_dict(include_recruiter_notes=include_notes) for a in apps]})


@api_jobs_bp.patch("/applications/<int:app_id>")
@role_required_api("recruiter", "admin")
def update_application_status(user: User, app_id: int):
    application = db.session.get(Application, app_id)
    if not application:
        return jsonify({"error": "Application not found."}), 404
    if user.role == "recruiter" and application.job.recruiter_id != user.id:
        return jsonify({"error": "Access denied to this application."}), 403

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status:
        if new_status not in VALID_APP_STATUSES:
            return jsonify({"error": "Invalid application status."}), 400
        application.status = new_status
    if "recruiter_notes" in data:
        application.recruiter_notes = (data.get("recruiter_notes") or "").strip() or None

    create_notification(
        user_id=application.candidate_id,
        title="Application Status Updated",
        message=f"Your application for '{application.job.title}' is now '{application.status.replace('_', ' ')}'.",
        category="application",
        link_url="/candidate/applications",
    )
    record_audit(user.id, "application.update", "application", application.id, {"status": application.status})
    db.session.commit()
    return jsonify({"application": application.to_dict(include_recruiter_notes=True)})


@api_jobs_bp.post("/applications/<int:app_id>/evaluate")
@role_required_api("recruiter", "admin")
def evaluate_application(user: User, app_id: int):
    application = db.session.get(Application, app_id)
    if not application:
        return jsonify({"error": "Application not found."}), 404
    if user.role == "recruiter" and application.job.recruiter_id != user.id:
        return jsonify({"error": "Access denied."}), 403

    try:
        result, model_name = match_resume_to_job(
            application.resume.extracted_text,
            application.job.title,
            application.job.description,
            application.job.requirements,
        )
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    analysis = Analysis(
        user_id=user.id,
        resume_id=application.resume_id,
        job_id=application.job_id,
        analysis_type="job_match",
        target_job_title=f"{application.candidate.full_name} — {application.job.title}"[:200],
        job_description_snapshot=application.job.description[:10000],
        ats_score=result.get("ats_score"),
        match_score=result.get("match_score"),
        keyword_score=result.get("keyword_score"),
        experience_score=result.get("experience_score"),
        result_json=result,
        model_name=model_name,
    )
    db.session.add(analysis)
    db.session.flush()
    application.match_score = analysis.match_score
    application.analysis_id = analysis.id
    db.session.commit()

    return jsonify(
        {
            "application": application.to_dict(include_recruiter_notes=True),
            "analysis": analysis.to_dict(),
        }
    )


@api_jobs_bp.delete("/applications/<int:app_id>")
@role_required_api("candidate")
def withdraw_application(user: User, app_id: int):
    application = db.session.get(Application, app_id)
    if not application or application.candidate_id != user.id:
        return jsonify({"error": "Application not found."}), 404
    application.status = "withdrawn"
    db.session.commit()
    return jsonify({"application": application.to_dict(include_recruiter_notes=False)})
