import os
from pathlib import Path


def _load_dotenv() -> None:
    """Minimal .env loader so no extra dependency is required."""
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        db_url = os.getenv("DATABASE_URL", "").strip()
        if not db_url:
            db_url = f"sqlite:///{(BACKEND_DIR / 'medifact.db').as_posix()}"
        elif db_url.startswith("sqlite:///./"):
            # Resolve relative SQLite paths against the backend directory.
            db_url = "sqlite:///" + (BACKEND_DIR / db_url.replace("sqlite:///./", "")).as_posix()
        self.database_url: str = db_url

        storage = os.getenv("STORAGE_DIR", str(BACKEND_DIR / "storage"))
        storage_path = Path(storage)
        if not storage_path.is_absolute():
            storage_path = (BACKEND_DIR / storage_path).resolve()
        self.storage_dir: Path = storage_path

        self.secret_key: str = os.getenv("SECRET_KEY", "dev-insecure-secret-change-me")
        self.access_token_expire_minutes: int = _int("ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24 * 7)
        self.frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:3000").rstrip("/")
        origins = os.getenv("CORS_ORIGINS", self.frontend_url)
        self.cors_origins = [o.strip() for o in origins.split(",") if o.strip()]
        self.max_upload_mb: int = _int("MAX_UPLOAD_MB", 15)

        self.allow_dev_login: bool = _bool("ALLOW_DEV_LOGIN", True)
        self.admin_api_key: str = os.getenv("ADMIN_API_KEY", "dev-admin-key")
        self.rate_limit_enabled: bool = _bool("RATE_LIMIT_ENABLED", True)
        self.rate_limit_per_minute: int = _int("RATE_LIMIT_PER_MINUTE", 600)

        self.google_client_id: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
        self.google_client_secret: str = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        self.google_redirect_uri: str = os.getenv(
            "GOOGLE_REDIRECT_URI", "http://localhost:8000/api/auth/google/callback"
        )

        self.groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.groq_timeout_seconds: int = _int("GROQ_TIMEOUT_SECONDS", 30)

        self.tesseract_cmd: str = os.getenv("TESSERACT_CMD", "").strip()
        self.ocr_lang: str = os.getenv("OCR_LANG", "eng")

        self.smtp_host: str = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port: int = _int("SMTP_PORT", 587)
        self.smtp_user: str = os.getenv("SMTP_USER", "").strip()
        self.smtp_password: str = os.getenv("SMTP_PASSWORD", "")
        self.smtp_from: str = os.getenv("SMTP_FROM", "").strip()


settings = Settings()
