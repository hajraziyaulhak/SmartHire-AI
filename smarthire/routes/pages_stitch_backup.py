from flask import Blueprint, redirect, render_template, url_for

from smarthire.extensions import db
from smarthire.models import User
from smarthire.services.auth_helpers import ensure_csrf_token, get_current_user, login_required_page

pages_bp = Blueprint("pages", __name__)


def _render(template: str, user: User | None = None, **ctx):
    return render_template(
        template,
        current_user=user,
        csrf_token=ensure_csrf_token(),
        **ctx,
    )


@pages_bp.get("/")
def landing_page():
    user = get_current_user()
    return _render("index.html", user=user)


@pages_bp.get("/login")
def login_page():
    user = get_current_user()
    if user:
        return redirect(url_for("pages.dashboard_redirect"))
    admin_exists = db.session.query(User.id).filter(User.role == "admin").first() is not None
    return _render("stitch/login.html", user=None, admin_setup_required=not admin_exists)


@pages_bp.get("/register")
def register_page():
    user = get_current_user()
    if user:
        return redirect(url_for("pages.dashboard_redirect"))
    admin_exists = db.session.query(User.id).filter(User.role == "admin").first() is not None
    from flask import current_app

    return _render(
        "stitch/registration.html",
        user=None,
        admin_setup_required=not admin_exists,
        bootstrap_passcode_enabled=bool(current_app.config.get("ADMIN_BOOTSTRAP_PASSCODE")),
    )


@pages_bp.get("/dashboard")
@login_required_page()
def dashboard_redirect(user: User):
    return redirect(f"/{user.role}/dashboard")


# --- Candidate Pages ---
@pages_bp.get("/candidate/dashboard")
@login_required_page(("candidate",))
def candidate_dashboard(user: User):
    return _render("stitch/main_dashboard.html", user=user)

@pages_bp.get("/candidate/resumes")
@login_required_page(("candidate",))
def candidate_resumes(user: User):
    return _render("stitch/resume_upload.html", user=user, active_nav="resumes", page_title="My Resumes")


@pages_bp.get("/candidate/analyzer")
@login_required_page(("candidate",))
def candidate_analyzer(user: User):
    return _render("stitch/ai_resume_analysis.html", user=user, active_nav="analyzer", page_title="ATS & Job Match Analyzer")


@pages_bp.get("/candidate/improver")
@login_required_page(("candidate",))
def candidate_improver(user: User):
    return _render("stitch/resume_improvement.html", user=user, active_nav="improver", page_title="AI Resume Improver")


@pages_bp.get("/candidate/jobs")
@login_required_page(("candidate",))
def candidate_jobs(user: User):
    return _render("candidate/jobs.html", user=user, active_nav="jobs", page_title="Job Board")


@pages_bp.get("/candidate/applications")
@login_required_page(("candidate",))
def candidate_applications(user: User):
    return _render("candidate/applications.html", user=user, active_nav="applications", page_title="My Applications")


@pages_bp.get("/candidate/interview-prep")
@login_required_page(("candidate",))
def candidate_interview_prep(user: User):
    return _render("stitch/interview_preparation.html", user=user, active_nav="interview", page_title="Interview Prep Studio")


@pages_bp.get("/candidate/assistant")
@login_required_page(("candidate",))
def candidate_assistant(user: User):
    return _render("stitch/ai_career_assistant.html", user=user, active_nav="assistant", page_title="AI Career Assistant")


@pages_bp.get("/candidate/history")
@login_required_page(("candidate",))
def candidate_history(user: User):
    return _render("stitch/history_reports.html", user=user, active_nav="history", page_title="Analysis History & Reports")


# --- Recruiter Pages ---
@pages_bp.get("/recruiter/dashboard")
@login_required_page(("recruiter",))
def recruiter_dashboard(user: User):
    return _render("recruiter/dashboard.html", user=user, active_nav="dashboard", page_title="Recruiter Dashboard")


@pages_bp.get("/recruiter/jobs")
@login_required_page(("recruiter",))
def recruiter_jobs(user: User):
    return _render("recruiter/jobs.html", user=user, active_nav="jobs", page_title="Manage Job Postings")


@pages_bp.get("/recruiter/applicants")
@login_required_page(("recruiter",))
def recruiter_applicants(user: User):
    return _render("recruiter/applicants.html", user=user, active_nav="applicants", page_title="Applicant Pipeline")


@pages_bp.get("/recruiter/candidates")
@login_required_page(("recruiter",))
def recruiter_candidates(user: User):
    return _render("stitch/candidate_comparison.html", user=user, active_nav="candidates", page_title="Candidate Search & Comparison")


# --- Admin Pages ---
@pages_bp.get("/admin/dashboard")
@login_required_page(("admin",))
def admin_dashboard(user: User):
    return _render("admin/dashboard.html", user=user, active_nav="dashboard", page_title="Platform Analytics")


@pages_bp.get("/admin/users")
@login_required_page(("admin",))
def admin_users(user: User):
    return _render("admin/users.html", user=user, active_nav="users", page_title="User Management")


@pages_bp.get("/admin/jobs")
@login_required_page(("admin",))
def admin_jobs(user: User):
    return _render("admin/jobs.html", user=user, active_nav="jobs", page_title="Job Moderation")


@pages_bp.get("/admin/audit")
@login_required_page(("admin",))
def admin_audit(user: User):
    return _render("admin/audit.html", user=user, active_nav="audit", page_title="Audit Logs & System Health")


# --- Shared Authenticated Pages ---
@pages_bp.get("/notifications")
@login_required_page()
def notifications_page(user: User):
    return _render("shared/notifications.html", user=user, active_nav="notifications", page_title="Notifications")


@pages_bp.get("/account")
@login_required_page()
def account_page(user: User):
    return _render("stitch/user_profile_settings.html", user=user, active_nav="account", page_title="Account & Security")
@pages_bp.get("/stitch-preview/dashboard")
def stitch_dashboard_preview():
    return render_template("stitch/main_dashboard.html")

@pages_bp.get("/stitch-preview/<page_name>")
def stitch_page_preview(page_name):
    allowed_pages = {
        "main_dashboard",
        "login",
        "registration",
        "resume_upload",
        "ai_resume_analysis",
        "job_description_matching",
        "resume_improvement",
        "interview_preparation",
        "ai_career_assistant",
        "candidate_comparison",
        "history_reports",
        "user_profile_settings",
        "forgot_password",
        "password_reset",
    }

    if page_name not in allowed_pages:
        return "Page not found", 404

    return render_template(f"stitch/{page_name}.html")


