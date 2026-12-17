# SmartHire AI

AI-powered recruitment platform built with **Python Flask**, **SQLAlchemy**, **MySQL 8 / MariaDB**, **Bootstrap 5**, **PyMuPDF**, **python-docx**, **ReportLab**, and **Google Gemini API**.

## Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript (ES6+), Bootstrap 5
- **Backend:** Python Flask (`smarthire/` application factory, blueprints, service layer)
- **Database & Migrations:** MySQL 8+ via PyMySQL, SQLAlchemy 2.0, Flask-Migrate / Alembic (`migrations/`)
- **Resume Parsing:** PyMuPDF (`fitz`) for `.pdf`, `python-docx` for `.docx`
- **PDF Reports:** ReportLab (`reportlab.platypus`)
- **AI Engine:** Server-side `google-genai` SDK (`gemini-4-hydrogen`)

## Roles

1. **Candidate:** Upload PDF/DOCX resumes, run Gemini ATS & skills audits, match against job descriptions, improve resume bullets, browse & apply to jobs, track applications, practice with Interview Prep, chat with the AI Career Assistant, and download ReportLab PDF reports.
2. **Recruiter:** Post & manage jobs, review applicants, inspect/download candidate resumes, run AI job-fit evaluations, update pipeline stages with private notes, search opted-in talent, and compare 2–4 candidates side-by-side with Gemini.
3. **Administrator:** View platform-wide MySQL analytics, manage user roles & active status, moderate job postings, inspect audit logs, and monitor MySQL/Gemini/storage health.

## Setup & Local Run

1. **Configure Environment:**
   ```bash
   cp .env.example .env
   ```
   Fill in `DATABASE_URL`, `GEMINI_API_KEY`, and optionally `SECRET_KEY` and `ADMIN_BOOTSTRAP_PASSCODE`.

2. **Install Python Dependencies:**
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

3. **Apply MySQL Database Migrations:**
   ```bash
   .venv/bin/flask --app app.py db upgrade
   ```

4. **Start the Server (Port 3000):**
   ```bash
   .venv/bin/python app.py
   ```
   Or with Gunicorn in production:
   ```bash
   .venv/bin/gunicorn -w 2 -b 0.0.0.0:3000 "smarthire:create_app()"
   ```

## Automated Verification

```bash
.venv/bin/pytest -v
```

## Security Highlights

- Gemini API key is strictly server-side (`GEMINI_API_KEY` env var, never exposed to browsers).
- Passwords are hashed with Werkzeug (`scrypt`/`pbkdf2`).
- Uploaded PDF/DOCX files undergo extension + magic-byte/archive validation and are stored in private per-user directories outside `static/`.
- All SQL operations use parameterized SQLAlchemy ORM queries.
- CSRF tokens are enforced on authenticated state-changing API routes, and RBAC + resource-ownership checks isolate user data across roles.
