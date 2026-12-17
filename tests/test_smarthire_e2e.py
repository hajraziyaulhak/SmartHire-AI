import io
import os
import uuid
import docx
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from smarthire import create_app
from smarthire.extensions import db
from smarthire.models import Analysis, Application, Job, Resume, User


def _make_sample_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    y = 750
    for line in lines:
        c.drawString(60, y, line)
        y -= 18
    c.save()
    return buf.getvalue()


def _make_sample_docx_bytes(paragraphs: list[str], table_rows: list[tuple[str, str]] | None = None) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table_rows:
        tbl = d.add_table(rows=len(table_rows), cols=2)
        for idx, (col1, col2) in enumerate(table_rows):
            tbl.cell(idx, 0).text = col1
            tbl.cell(idx, 1).text = col2
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture(scope="module")
def app():
    test_app = create_app({"TESTING": True})
    return test_app


def _register_and_login(client, email: str, password: str, full_name: str, role: str, company: str | None = None):
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "role": role,
            "company_name": company,
        },
    )
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def test_health_endpoint(app):
    client = app.test_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["database"] is True
    assert data["upload_dir_ready"] is True


def test_full_e2e_workflow_and_isolation(app):
    suffix = uuid.uuid4().hex[:8]
    cand1_email = f"cand1_{suffix}@test.local"
    cand2_email = f"cand2_{suffix}@test.local"
    rec1_email = f"rec1_{suffix}@test.local"
    rec2_email = f"rec2_{suffix}@test.local"
    pw = "StrongPass123!"

    cand1_client = app.test_client()
    cand2_client = app.test_client()
    rec1_client = app.test_client()
    rec2_client = app.test_client()

    try:
        # 1. Registration & Login
        c1 = _register_and_login(cand1_client, cand1_email, pw, "Elena Vance", "candidate")
        c2 = _register_and_login(cand2_client, cand2_email, pw, "Marcus Cole", "candidate")
        r1 = _register_and_login(rec1_client, rec1_email, pw, "Rachel Kim", "recruiter", company="Nimbus Labs")
        r2 = _register_and_login(rec2_client, rec2_email, pw, "Derek Shaw", "recruiter", company="Other Co")

        # 2. Check all public and role-guarded frontend pages
        for path in ["/", "/login", "/register"]:
            assert app.test_client().get(path).status_code == 200

        for path in [
            "/candidate/dashboard",
            "/candidate/resumes",
            "/candidate/analyzer",
            "/candidate/improver",
            "/candidate/jobs",
            "/candidate/applications",
            "/candidate/interview-prep",
            "/candidate/assistant",
            "/candidate/history",
            "/notifications",
            "/account",
        ]:
            assert cand1_client.get(path).status_code == 200

        # Candidate blocked from recruiter/admin routes
        assert cand1_client.get("/recruiter/jobs").status_code == 302
        assert cand1_client.get("/admin/dashboard").status_code == 302
        assert cand1_client.get("/api/admin/analytics").status_code == 403

        for path in ["/recruiter/dashboard", "/recruiter/jobs", "/recruiter/applicants", "/recruiter/candidates"]:
            assert rec1_client.get(path).status_code == 200

        # 3. Upload invalid file rejection
        bad_upload = cand1_client.post(
            "/api/resumes",
            data={"file": (io.BytesIO(b"not a pdf"), "fake.pdf"), "title": "Fake"},
            content_type="multipart/form-data",
        )
        assert bad_upload.status_code == 400

        # 4. Real PDF upload & PyMuPDF text extraction
        pdf_bytes = _make_sample_pdf_bytes(
            [
                "ELENA VANCE - Senior Python Backend Engineer",
                "Experience: 6 years building Flask microservices, MySQL 8 schemas, SQLAlchemy, Docker, Kubernetes.",
                "Led API latency reduction by 42 percent across distributed payment pipelines at FinScale.",
                "Education: B.S. Computer Science, University of Washington.",
            ]
        )
        up_pdf = cand1_client.post(
            "/api/resumes",
            data={
                "file": (io.BytesIO(pdf_bytes), "elena_resume.pdf"),
                "title": "Elena Python Backend PDF",
                "is_searchable": "false",
            },
            content_type="multipart/form-data",
        )
        assert up_pdf.status_code == 201, up_pdf.get_json()
        pdf_resume = up_pdf.get_json()["resume"]
        assert "Flask microservices" in pdf_resume["extracted_text"]
        assert pdf_resume["file_type"] == "pdf"

        # 5. Real DOCX upload & python-docx text extraction (including table cells)
        docx_bytes = _make_sample_docx_bytes(
            [
                "MARCUS COLE - Full Stack & Data Engineer",
                "5 years experience with Python, Django, Flask, MySQL, React, AWS ECS, Terraform.",
            ],
            table_rows=[("Core Skills", "Python, SQL, REST APIs, CI/CD"), ("Certification", "AWS Solutions Architect")],
        )
        up_docx = cand2_client.post(
            "/api/resumes",
            data={
                "file": (io.BytesIO(docx_bytes), "marcus_resume.docx"),
                "title": "Marcus Full Stack DOCX",
                "is_searchable": "true",
            },
            content_type="multipart/form-data",
        )
        assert up_docx.status_code == 201, up_docx.get_json()
        docx_resume = up_docx.get_json()["resume"]
        assert "AWS Solutions Architect" in docx_resume["extracted_text"]
        assert docx_resume["file_type"] == "docx"

        # 6. Cross-user data isolation: cand2 CANNOT read or download cand1's private resume
        assert cand2_client.get(f"/api/resumes/{pdf_resume['id']}").status_code == 403
        assert cand2_client.get(f"/api/resumes/{pdf_resume['id']}/download").status_code == 403
        # Non-applicant recruiter CANNOT access cand1's non-searchable resume
        assert rec2_client.get(f"/api/resumes/{pdf_resume['id']}").status_code == 403

        # Download cand1 own resume works
        dl = cand1_client.get(f"/api/resumes/{pdf_resume['id']}/download")
        assert dl.status_code == 200
        assert dl.data.startswith(b"%PDF-")

        # 7. Recruiter creates Job Posting
        job_res = rec1_client.post(
            "/api/jobs",
            json={
                "title": "Senior Python & MySQL Backend Engineer",
                "company_name": "Nimbus Labs",
                "location": "Remote",
                "employment_type": "full_time",
                "experience_level": "senior",
                "salary_min": 140000,
                "salary_max": 180000,
                "required_skills": ["Python", "Flask", "MySQL", "SQLAlchemy", "Docker"],
                "description": "Design and scale high-throughput Flask APIs backed by MySQL 8.",
                "requirements": "5+ years Python, Flask/SQLAlchemy, MySQL query tuning, containerized deployments.",
            },
        )
        assert job_res.status_code == 201, job_res.get_json()
        job = job_res.get_json()["job"]

        # Recruiter 2 cannot edit or delete Recruiter 1's job
        assert rec2_client.patch(f"/api/jobs/{job['id']}", json={"status": "closed"}).status_code == 403
        assert rec2_client.delete(f"/api/jobs/{job['id']}").status_code == 403

        # 8. Candidate 1 & Candidate 2 apply to Recruiter 1's job
        app1 = cand1_client.post(
            f"/api/jobs/{job['id']}/apply",
            json={"resume_id": pdf_resume["id"], "cover_note": "Strong Flask and MySQL track record.", "run_ai_match": False},
        )
        assert app1.status_code == 201, app1.get_json()
        app1_id = app1.get_json()["application"]["id"]

        app2 = cand2_client.post(
            f"/api/jobs/{job['id']}/apply",
            json={"resume_id": docx_resume["id"], "cover_note": "Full stack AWS & Python engineer.", "run_ai_match": False},
        )
        assert app2.status_code == 201

        # Recruiter 1 can now access cand1's applied resume, Recruiter 2 still cannot!
        assert rec1_client.get(f"/api/resumes/{pdf_resume['id']}").status_code == 200
        assert rec2_client.get(f"/api/resumes/{pdf_resume['id']}").status_code == 403

        # Recruiter 1 updates application status -> notifies cand1
        upd_app = rec1_client.patch(
            f"/api/applications/{app1_id}",
            json={"status": "shortlisted", "recruiter_notes": "Great backend experience."},
        )
        assert upd_app.status_code == 200
        assert upd_app.get_json()["application"]["status"] == "shortlisted"

        # Cand1 sees status but NOT private recruiter_notes
        c1_apps = cand1_client.get("/api/applications").get_json()["applications"]
        assert c1_apps[0]["status"] == "shortlisted"
        assert "recruiter_notes" not in c1_apps[0]

        # Notifications work and mark-all-read clears unread count
        notifs = cand1_client.get("/api/notifications").get_json()
        assert notifs["unread_count"] >= 1
        assert cand1_client.post("/api/notifications/read-all").status_code == 200
        assert cand1_client.get("/api/notifications").get_json()["unread_count"] == 0

        # 9. Real Gemini AI Integration (only if GEMINI_API_KEY is configured)
        if app.config.get("GEMINI_API_KEY"):
            ana = cand1_client.post(
                "/api/ai/analyze-resume",
                json={"resume_id": pdf_resume["id"], "target_role": "Senior Python Backend Engineer"},
            )
            assert ana.status_code == 201, ana.get_json()
            ana_data = ana.get_json()["analysis"]
            assert 0 <= ana_data["ats_score"] <= 100
            assert isinstance(ana_data["result"]["extracted_skills"]["technical"], list)

            # ReportLab PDF generation for the saved analysis
            pdf_rep = cand1_client.get(f"/api/analyses/{ana_data['id']}/report.pdf")
            assert pdf_rep.status_code == 200
            assert pdf_rep.data.startswith(b"%PDF-")
            assert cand2_client.get(f"/api/analyses/{ana_data['id']}/report.pdf").status_code == 403

            # Job Match
            match_res = cand1_client.post(
                "/api/ai/match-job",
                json={"resume_id": pdf_resume["id"], "job_id": job["id"]},
            )
            assert match_res.status_code == 201, match_res.get_json()
            assert 0 <= match_res.get_json()["analysis"]["match_score"] <= 100

            # Resume Improver
            imp_res = cand1_client.post(
                "/api/ai/improve-resume",
                json={"resume_id": pdf_resume["id"], "target_role": "Staff Python Engineer"},
            )
            assert imp_res.status_code == 201, imp_res.get_json()
            assert imp_res.get_json()["analysis"]["result"]["rewritten_summary"]

            # Interview Prep + Answer Evaluation
            prep_res = cand1_client.post(
                "/api/ai/interview-prep",
                json={"target_role": "Senior Python Backend Engineer", "difficulty": "senior", "resume_id": pdf_resume["id"]},
            )
            assert prep_res.status_code == 201, prep_res.get_json()
            prep = prep_res.get_json()["prep"]
            first_qid = prep["questions"]["questions"][0]["id"]
            eval_res = cand1_client.post(
                f"/api/ai/interview-prep/{prep['id']}/evaluate",
                json={
                    "question_id": first_qid,
                    "answer": "In my previous role at FinScale, I profiled slow SQLAlchemy queries, added composite MySQL indexes, and introduced connection pooling to cut p95 latency by 42%.",
                },
            )
            assert eval_res.status_code == 200, eval_res.get_json()
            assert 0 <= eval_res.get_json()["feedback"]["score"] <= 100

            # Career Assistant Chat
            chat_sess = cand1_client.post("/api/ai/chat/sessions", json={"resume_id": pdf_resume["id"]}).get_json()["session"]
            msg_res = cand1_client.post(
                f"/api/ai/chat/sessions/{chat_sess['id']}/messages",
                json={"message": "What 2 measurable achievements should I highlight at the top of my resume?"},
            )
            assert msg_res.status_code == 201, msg_res.get_json()
            assert len(msg_res.get_json()["assistant_message"]["content"]) > 20

            # Recruiter Candidate Search & AI Side-by-Side Comparison
            search_res = rec1_client.get("/api/recruiter/candidates/search?q=AWS").get_json()
            assert any(c["candidate_id"] == c2["user"]["id"] for c in search_res["candidates"])

            cmp_res = rec1_client.post(
                "/api/recruiter/candidates/compare",
                json={"job_id": job["id"], "candidate_ids": [c1["user"]["id"], c2["user"]["id"]]},
            )
            assert cmp_res.status_code == 201, cmp_res.get_json()
            cmp_pdf = rec1_client.get(f"/api/analyses/{cmp_res.get_json()['analysis']['id']}/report.pdf")
            assert cmp_pdf.status_code == 200
            assert cmp_pdf.data.startswith(b"%PDF-")
    finally:
        # 10. Cleanup test users/jobs/files so database stays clean for manual exploration
        with app.app_context():
            for email in (cand1_email, cand2_email, rec1_email, rec2_email):
                u = db.session.query(User).filter(User.email == email).first()
                if u:
                    for r in u.resumes:
                        if r.stored_path and os.path.exists(r.stored_path):
                            try:
                                os.remove(r.stored_path)
                            except OSError:
                                pass
                    db.session.delete(u)
            db.session.commit()


def test_admin_bootstrap_and_permissions(app):
    suffix = uuid.uuid4().hex[:8]
    admin_email = f"admin_{suffix}@test.local"
    cand_email = f"admcand_{suffix}@test.local"
    pw = "AdminPass123!"

    with app.app_context():
        existing_admin = db.session.query(User).filter(User.role == "admin").first()
        admin_existed = existing_admin is not None

    admin_client = app.test_client()
    cand_client = app.test_client()

    try:
        c = _register_and_login(cand_client, cand_email, pw, "Regular Candidate", "candidate")

        if not admin_existed:
            res = admin_client.post(
                "/api/auth/setup-admin",
                json={"email": admin_email, "password": pw, "full_name": "Root Admin"},
            )
            assert res.status_code == 201, res.get_json()
            # Second bootstrap must be blocked
            res2 = app.test_client().post(
                "/api/auth/setup-admin",
                json={"email": f"evil_{suffix}@test.local", "password": pw, "full_name": "Evil"},
            )
            assert res2.status_code == 409
        else:
            # Create temporary admin directly in DB for test isolation
            with app.app_context():
                adm = User(email=admin_email, full_name="Temp Admin", role="admin", is_active=True)
                adm.set_password(pw)
                db.session.add(adm)
                db.session.commit()
            assert admin_client.post("/api/auth/login", json={"email": admin_email, "password": pw}).status_code == 200

        for path in ["/admin/dashboard", "/admin/users", "/admin/jobs", "/admin/audit"]:
            assert admin_client.get(path).status_code == 200

        analytics = admin_client.get("/api/admin/analytics")
        assert analytics.status_code == 200
        assert analytics.get_json()["totals"]["users"] >= 2

        users_res = admin_client.get("/api/admin/users?q=Regular")
        assert users_res.status_code == 200
        assert any(u["email"] == cand_email for u in users_res.get_json()["users"])

        # Admin can deactivate candidate, and candidate is then blocked
        deact = admin_client.patch(f"/api/admin/users/{c['user']['id']}", json={"is_active": False})
        assert deact.status_code == 200
        assert cand_client.get("/api/resumes").status_code == 401

        # Admin cannot deactivate themselves
        me = admin_client.get("/api/auth/me").get_json()["user"]
        self_deact = admin_client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False})
        assert self_deact.status_code == 400
    finally:
        with app.app_context():
            for email in (admin_email, cand_email):
                u = db.session.query(User).filter(User.email == email).first()
                if u:
                    db.session.delete(u)
            db.session.commit()

