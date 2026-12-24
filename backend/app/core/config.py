from functools import lru_cache
from pathlib import Path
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

    # Database: defaults to local SQLite when Postgres is not running
    database_url: str = "sqlite:///./starr_claims.db"

    # Queue: local in-process runner if Redis/Celery is unavailable
    redis_url: str = "redis://localhost:6379/0"
    use_local_queue: bool = True

    # Storage: local filesystem fallback when S3/MinIO is not configured
    s3_endpoint: str = ""
    s3_bucket: str = "claims-private"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "ap-south-1"
    local_storage_dir: str = str(Path(__file__).resolve().parents[2] / "storage")

    # LLM / OCR
    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    ocr_backend: str = "auto"

    # Evaluation endpoint
    enable_eval_endpoint: bool = True
    eval_max_file_bytes: int = 20 * 1024 * 1024
    eval_download_timeout: float = 20.0

    # SOAP Core
    soap_wsdl_url: str = "https://d1zpa9eaxy19y4.cloudfront.net/core"
    soap_namespace: str = "http://starrhealth.example/core/v1"
    soap_username: str = "sandbox"
    soap_password: str = "starr-sandbox"
    soap_timeout_seconds: float = 15.0

    # Auth / Security
    secret_key: str = "dev-only-change-in-production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
