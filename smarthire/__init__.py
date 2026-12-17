import os
from pathlib import Path
from flask import Flask, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from smarthire.config import Config
from smarthire.extensions import db, migrate
from smarthire.routes.api_ai import api_ai_bp
from smarthire.routes.api_auth import api_auth_bp
from smarthire.routes.api_jobs import api_jobs_bp
from smarthire.routes.api_recruiter_admin import api_ra_bp
from smarthire.routes.api_resumes import api_resumes_bp
from smarthire.routes.pages import pages_bp
from smarthire.services.auth_helpers import verify_csrf

BASE_DIR = Path(__file__).resolve().parent.parent


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        raise RuntimeError("DATABASE_URL environment variable is required to connect to MySQL.")

    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db, directory=str(BASE_DIR / "migrations"))

    # Import models so Alembic/Flask-Migrate detects all tables
    import smarthire.models  # noqa: F401

    app.register_blueprint(pages_bp)
    app.register_blueprint(api_auth_bp)
    app.register_blueprint(api_resumes_bp)
    app.register_blueprint(api_ai_bp)
    app.register_blueprint(api_jobs_bp)
    app.register_blueprint(api_ra_bp)

    @app.before_request
    def _configure_cookie_and_csrf():
        is_https = request.is_secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https"
        if is_https:
            app.config["SESSION_COOKIE_SAMESITE"] = "None"
            app.config["SESSION_COOKIE_SECURE"] = True
        else:
            app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
            app.config["SESSION_COOKIE_SECURE"] = False

        # Enforce CSRF token on authenticated state-changing API routes
        if (
            request.path.startswith("/api/")
            and request.method in ("POST", "PUT", "PATCH", "DELETE")
            and request.path not in ("/api/auth/login", "/api/auth/register", "/api/auth/setup-admin")
            and not app.config.get("TESTING", False)
        ):
            if not verify_csrf():
                return jsonify({"error": "Invalid or missing CSRF token. Please refresh the page."}), 403

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def _file_too_large(_err):
        return jsonify({"error": f"Upload exceeds {app.config['MAX_UPLOAD_MB']} MB limit."}), 413

    @app.errorhandler(404)
    def _not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Endpoint not found."}), 404
        from flask import render_template
        from smarthire.services.auth_helpers import ensure_csrf_token

        return render_template("errors/404.html", csrf_token=ensure_csrf_token()), 404

    return app
