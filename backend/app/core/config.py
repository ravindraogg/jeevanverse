from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "JeevanVerse — Starr Claims Copilot"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:3000"

    # Database: defaults to local SQLite when Postgres is not configured.
    database_url: str = "sqlite:///./starr_claims.db"
    db_backup_before_migrate: bool = True

    # Durable queue is the default. Local in-process execution is dev-only and
    # must be explicitly enabled outside production.
    redis_url: str = "redis://localhost:6379/0"
    use_local_queue: bool = False
    processing_max_retries: int = 3
    processing_retry_base_seconds: float = 2.0
    processing_stale_seconds: int = 900

    # Storage: local filesystem fallback when S3/MinIO is not configured.
    s3_endpoint: str = ""
    s3_bucket: str = "claims-private"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "ap-south-1"
    local_storage_dir: str = str(Path(__file__).resolve().parents[2] / "storage")

    # LLM / OCR
    llm_provider: str = "local"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    ocr_backend: str = "auto"

    # Evaluation endpoint (competition contract). The evaluator is isolated in
    # its own tenant and can be protected with EVAL_API_TOKEN when configured.
    enable_eval_endpoint: bool = True
    eval_api_token: str = ""
    eval_max_file_bytes: int = 20 * 1024 * 1024
    eval_download_timeout: float = 20.0
    eval_max_files: int = 10

    # SOAP Core. No credential defaults: values must come from environment or
    # a secret manager.
    soap_wsdl_url: str = ""
    soap_namespace: str = "http://starrhealth.example/core/v1"
    soap_username: str = ""
    soap_password: str = ""
    soap_timeout_seconds: float = 15.0
    soap_max_retries: int = 3
    soap_outbox_poll_seconds: float = 5.0

    # Auth / Security. No signing-key default: fail closed when unset/weak.
    secret_key: str = ""
    session_ttl_seconds: int = 8 * 60 * 60
    bootstrap_user_password: str = ""
    cookie_secure: bool = False

    @model_validator(mode="after")
    def _enforce_safe_production_defaults(self) -> "Settings":
        if self.app_env.lower() in {"production", "prod"}:
            if self.use_local_queue:
                raise ValueError("USE_LOCAL_QUEUE must be false in production")
            if len(self.secret_key or "") < 32:
                raise ValueError("SECRET_KEY of at least 32 characters is required in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            if not self.cors_origins.strip() or "*" in self.cors_origins:
                raise ValueError("Explicit CORS_ORIGINS are required in production")
            if not (
                self.s3_endpoint.strip()
                and self.s3_bucket.strip()
                and self.s3_access_key.strip()
                and self.s3_secret_key.strip()
            ):
                raise ValueError("S3-compatible private storage configuration is required in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
