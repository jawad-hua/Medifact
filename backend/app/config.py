import os
import tempfile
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
_ON_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_VERCEL_PRODUCTION_URL = "https://medifact-amber.vercel.app"


def _vercel_temp_dir() -> Path:
    return Path(tempfile.gettempdir())


def _default_frontend_url() -> str:
    if not _ON_VERCEL:
        return "http://localhost:3000"
    host = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
    if not host:
        return _VERCEL_PRODUCTION_URL
    if not host.startswith(("http://", "https://")):
        host = f"https://{host}"
    return host.rstrip("/")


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


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        db_url = os.getenv("DATABASE_URL", "").strip()
        if not db_url:
            if _ON_VERCEL:
                db_url = f"sqlite:///{(_vercel_temp_dir() / 'medifact.db').as_posix()}"
            else:
                db_url = f"sqlite:///{(BACKEND_DIR / 'medifact.db').as_posix()}"
        elif _ON_VERCEL and db_url.startswith("sqlite:///") and not db_url.startswith("sqlite:////"):
            filename = Path(db_url[len("sqlite:///"):].lstrip("./")).name or "medifact.db"
            db_url = f"sqlite:///{(_vercel_temp_dir() / filename).as_posix()}"
        elif db_url.startswith("sqlite:///./"):
            # Resolve relative SQLite paths against the backend directory.
            db_url = "sqlite:///" + (BACKEND_DIR / db_url.replace("sqlite:///./", "")).as_posix()
        self.database_url: str = db_url

        storage = os.getenv("STORAGE_DIR", "").strip()
        if _ON_VERCEL:
            if not storage:
                storage_path = _vercel_temp_dir() / "medifact-storage"
            else:
                candidate = Path(storage)
                storage_path = candidate if candidate.is_absolute() else _vercel_temp_dir() / (
                    candidate.name or "medifact-storage"
                )
        else:
            storage_path = Path(storage) if storage else BACKEND_DIR / "storage"
            if not storage_path.is_absolute():
                storage_path = (BACKEND_DIR / storage_path).resolve()
        self.storage_dir: Path = storage_path

        self.secret_key: str = os.getenv("SECRET_KEY", "dev-insecure-secret-change-me")
        self.access_token_expire_minutes: int = _int("ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24 * 7)
        self.idle_timeout_minutes: int = _int("IDLE_TIMEOUT_MINUTES", 30)
        self.max_failed_login_attempts: int = _int("MAX_FAILED_LOGIN_ATTEMPTS", 5)
        self.lockout_minutes: int = _int("LOCKOUT_MINUTES", 5)
        self.frontend_url: str = (
            os.getenv("FRONTEND_URL", "").strip().rstrip("/") or _default_frontend_url()
        )
        origins = os.getenv("CORS_ORIGINS", "").strip() or self.frontend_url
        self.cors_origins = [o.strip() for o in origins.split(",") if o.strip()]
        self.max_upload_mb: int = _int("MAX_UPLOAD_MB", 10)
        self.missed_dose_grace_hours: int = _int("MISSED_DOSE_GRACE_HOURS", 3)
        self.ocr_min_confidence: float = _float("OCR_MIN_CONFIDENCE", 0.55)
        self.ocr_min_text_chars: int = _int("OCR_MIN_TEXT_CHARS", 20)

        self.admin_api_key: str = os.getenv("ADMIN_API_KEY", "" if _ON_VERCEL else "dev-admin-key")
        self.rate_limit_enabled: bool = _bool("RATE_LIMIT_ENABLED", True)
        self.rate_limit_per_minute: int = _int("RATE_LIMIT_PER_MINUTE", 600)

        self.google_client_id: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
        self.google_client_secret: str = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
        redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
        if not redirect_uri:
            if _ON_VERCEL:
                redirect_uri = f"{self.frontend_url}/api/auth/google/callback"
            else:
                redirect_uri = "http://localhost:8000/api/auth/google/callback"
        self.google_redirect_uri: str = redirect_uri
        google_configured = bool(self.google_client_id and self.google_client_secret)
        self.allow_dev_login: bool = _bool(
            "ALLOW_DEV_LOGIN", (not _ON_VERCEL) or (not google_configured)
        )

        # ---- AI providers (all optional). Task models are configured separately. ----
        self.ai_mode: str = (os.getenv("AI_MODE", "auto").strip().lower() or "auto")
        # auto -> real providers in priority order, falling back to deterministic mode
        # mock -> clearly labelled MockLLM development/demo mode
        self.mock_ai_enabled: bool = self.ai_mode == "mock" or _bool("MOCK_AI_ENABLED", False)
        if self.mock_ai_enabled:
            self.ai_mode = "mock"

        self.groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
        # Backward-compatible GROQ_MODEL remains the reasoning model default.
        self.groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        self.groq_reasoning_model: str = os.getenv("GROQ_REASONING_MODEL", "").strip() or self.groq_model
        self.groq_fast_model: str = os.getenv("GROQ_FAST_MODEL", "").strip() or self.groq_model
        self.groq_vision_model: str = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
        self.groq_timeout_seconds: int = _int("GROQ_TIMEOUT_SECONDS", 30)

        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_reasoning_model: str = os.getenv("GEMINI_REASONING_MODEL", "gemini-2.0-flash")
        self.gemini_fast_model: str = os.getenv("GEMINI_FAST_MODEL", "gemini-2.0-flash")
        self.gemini_vision_model: str = os.getenv("GEMINI_VISION_MODEL", "gemini-2.0-flash")
        self.gemini_timeout_seconds: int = _int("GEMINI_TIMEOUT_SECONDS", 30)

        self.tesseract_cmd: str = os.getenv("TESSERACT_CMD", "").strip()
        self.ocr_lang: str = os.getenv("OCR_LANG", "eng")

        self.smtp_host: str = os.getenv("SMTP_HOST", "").strip()
        self.smtp_port: int = _int("SMTP_PORT", 587)
        self.smtp_user: str = os.getenv("SMTP_USER", "").strip()
        self.smtp_password: str = os.getenv("SMTP_PASSWORD", "")
        self.smtp_from: str = os.getenv("SMTP_FROM", "").strip()


settings = Settings()
