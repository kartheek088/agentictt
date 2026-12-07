import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = str(ROOT_DIR / "backend" / "timetable.db")
DEFAULT_PLACEMENT_DB_PATH = str(ROOT_DIR / "backend" / "placement.db")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    LLM_PROVIDER: str = "auto"  # "auto", "openrouter", or "gemini"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "openrouter/auto"
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    GOOGLE_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    DATABASE_PATH: str = DEFAULT_DB_PATH
    RAILWAY_VOLUME_MOUNT_PATH: str = ""
    PLACEMENT_DATABASE_URL: str = ""
    PLACEMENT_DATABASE_PATH: str = DEFAULT_PLACEMENT_DB_PATH
    PLACEMENT_DOCUMENT_STORAGE_PATH: str = ""
    PLACEMENT_AGENT_ENABLED: bool = True
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    SOLVER_TIME_LIMIT_SECONDS: int = 15
    SOLVER_NUM_WORKERS: int = 4
    AGENT_MAX_ITERATIONS: int = 12
    AGENT_MAX_HISTORY_MESSAGES: int = 12
    APP_AUTH_TOKEN: str = ""
    TIMETABLE_AUTH_TOKEN: str = ""
    PLACEMENT_AUTH_TOKEN: str = ""
    ENVIRONMENT: str = "development"
    ALLOW_UNAUTHENTICATED_LOCAL: bool = True
    RATE_LIMIT_PER_MINUTE: int = 60
    EXPENSIVE_RATE_LIMIT_PER_MINUTE: int = 12

    @property
    def is_production(self) -> bool:
        env = (self.ENVIRONMENT or os.environ.get("ENVIRONMENT", "")).strip().lower()
        return env == "production" or bool(os.environ.get("RAILWAY_ENVIRONMENT", "").strip())

    @property
    def is_auth_configured(self) -> bool:
        return bool(
            (self.APP_AUTH_TOKEN or "").strip()
            or (self.TIMETABLE_AUTH_TOKEN or "").strip()
            or (self.PLACEMENT_AUTH_TOKEN or "").strip()
        )

    @property
    def has_openrouter_key(self) -> bool:
        k = (self.OPENROUTER_API_KEY or "").strip()
        return bool(k) and k != "your_openrouter_api_key_here"

    @property
    def has_google_key(self) -> bool:
        k = (self.GOOGLE_API_KEY or "").strip()
        return bool(k) and k != "your_google_api_key_here"

    @property
    def active_llm_provider(self) -> str:
        pref = (self.LLM_PROVIDER or "auto").strip().lower()
        if pref == "openrouter" and self.has_openrouter_key:
            return "openrouter"
        if pref == "gemini" and self.has_google_key:
            return "gemini"
        if pref == "auto":
            if self.has_openrouter_key:
                return "openrouter"
            if self.has_google_key:
                return "gemini"
        return "none"

    @property
    def is_ai_configured(self) -> bool:
        return self.active_llm_provider != "none"

    @property
    def active_model_name(self) -> str:
        if self.active_llm_provider == "openrouter":
            return self.OPENROUTER_MODEL
        if self.active_llm_provider == "gemini":
            return self.GEMINI_MODEL
        return self.OPENROUTER_MODEL if self.OPENROUTER_MODEL else self.GEMINI_MODEL

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def database_url(self) -> str:
        env_db = os.environ.get("DATABASE_PATH", "").strip()
        vol_dir = (self.RAILWAY_VOLUME_MOUNT_PATH or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "")).strip()
        if not env_db and vol_dir:
            db_path = Path(vol_dir) / "timetable.db"
        else:
            db_path = Path(self.DATABASE_PATH)
            if not db_path.is_absolute():
                db_path = ROOT_DIR / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path}"

    @property
    def placement_database_url(self) -> str:
        env_url = (self.PLACEMENT_DATABASE_URL or os.environ.get("PLACEMENT_DATABASE_URL", "")).strip()
        if env_url:
            return env_url
        env_db = os.environ.get("PLACEMENT_DATABASE_PATH", "").strip()
        vol_dir = (self.RAILWAY_VOLUME_MOUNT_PATH or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "")).strip()
        if not env_db and vol_dir:
            db_path = Path(vol_dir) / "placement.db"
        else:
            db_path = Path(self.PLACEMENT_DATABASE_PATH)
            if not db_path.is_absolute():
                db_path = ROOT_DIR / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path}"


settings = Settings()
