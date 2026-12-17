
import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _load_or_create_secret_key() -> str:
    env_key = os.environ.get("SECRET_KEY", "").strip()

    if env_key:
        return env_key

    instance_dir = BASE_DIR / "instance"
    instance_dir.mkdir(parents=True, exist_ok=True)

    key_file = instance_dir / ".secret_key"

    if key_file.exists():
        existing = key_file.read_text(encoding="utf-8").strip()

        if existing:
            return existing

    generated = secrets.token_hex(32)

    key_file.write_text(generated, encoding="utf-8")

    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass

    return generated


class Config:
    SECRET_KEY = _load_or_create_secret_key()

    # MySQL Database
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Resume Upload Configuration
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024

    UPLOAD_FOLDER = str(
        (
            BASE_DIR
            / os.environ.get(
                "UPLOAD_FOLDER",
                "instance/uploads"
            )
        ).resolve()
    )

    # Local AI Configuration - Ollama + Qwen
    OLLAMA_BASE_URL = os.environ.get(
        "OLLAMA_BASE_URL",
        "http://127.0.0.1:11434"
    ).strip().rstrip("/")

    OLLAMA_MODEL = os.environ.get(
        "OLLAMA_MODEL",
        "qwen2.5:1.5b"
    ).strip() or "qwen2.5:1.5b"

    # Admin Configuration
    ADMIN_BOOTSTRAP_PASSCODE = os.environ.get(
        "ADMIN_BOOTSTRAP_PASSCODE",
        ""
    ).strip()

    # Application URL
    APP_URL = os.environ.get(
        "APP_URL",
        "http://localhost:3000"
    ).strip()

    # Session Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_NAME = "smarthire_session"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 7
