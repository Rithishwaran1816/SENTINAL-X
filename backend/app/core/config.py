"""Centralized, fail-closed environment configuration for SENTINEL X."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

_WEAK_SECRET_MARKERS = (
    "change_me",
    "replace_with",
    "secret",
    "password",
    "default",
    "dev-",
)


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables / `.env`."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "sentinel-x"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: str = "INFO"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Authentication & Security
    auth_fail_closed: bool = True
    auth_secret: SecretStr = SecretStr("")
    auth_issuer: str = "sentinel-x"
    auth_audience: str = "sentinel-x-api"
    auth_algorithm: Literal["HS256"] = "HS256"
    session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    audit_log_hmac_key: SecretStr = SecretStr("")

    # Rate Limiting
    rate_limit_enabled: bool = True
    rate_limit_login_per_minute: int = Field(default=10, ge=1, le=1000)
    rate_limit_upload_per_minute: int = Field(default=30, ge=1, le=1000)

    # Database (runtime app role — never migrator/admin)
    database_url: SecretStr = SecretStr("")
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_echo: bool = False

    # Redis
    redis_url: SecretStr = SecretStr("")

    # SeaweedFS S3 (runtime `sentinel-app` — never `sentinel-admin`)
    object_storage_provider: str = "seaweedfs"
    object_storage_endpoint: str = "http://127.0.0.1:8333"
    object_storage_bucket: str = "sentinel-evidence-vault"
    object_storage_scratch_bucket: str = "sentinel-forensic-scratch"
    object_storage_region: str = "us-east-1"
    object_storage_access_key: SecretStr = SecretStr("")
    object_storage_secret_key: SecretStr = SecretStr("")
    object_storage_lock_enabled: bool = True
    object_storage_expected_lock_mode: Literal["COMPLIANCE", "GOVERNANCE"] = (
        "COMPLIANCE"
    )
    object_storage_expected_retention_days: int = Field(default=365, ge=1)

    # Isolated Retention Service credentials (`sentinel-retention` only)
    object_storage_retention_access_key: SecretStr = SecretStr("")
    object_storage_retention_secret_key: SecretStr = SecretStr("")

    # Evidence Upload Policy
    evidence_max_upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1)
    evidence_stream_chunk_bytes: int = Field(
        default=64 * 1024, ge=4096, le=4 * 1024 * 1024
    )
    evidence_allowed_mime_types: list[str] = Field(
        default_factory=lambda: [
            "application/octet-stream",
            "application/pdf",
            "application/json",
            "application/xml",
            "application/zip",
            "application/x-tar",
            "application/gzip",
            "application/vnd.tcpdump.pcap",
            "application/x-pcapng",
            "text/plain",
            "text/csv",
            "text/xml",
            "image/png",
            "image/jpeg",
        ]
    )

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def validate_fail_closed_security(self) -> Settings:
        """Fail closed when critical secrets or runtime boundaries are insecure."""
        secret = self.auth_secret.get_secret_value()
        db_url = self.database_url.get_secret_value()

        if self.auth_fail_closed:
            if len(secret) < 32:
                raise ValueError(
                    "AUTH_SECRET must be at least 32 characters when AUTH_FAIL_CLOSED=true."
                )
            if any(marker in secret.lower() for marker in _WEAK_SECRET_MARKERS):
                raise ValueError("AUTH_SECRET contains a placeholder or weak marker.")

        if self.is_production:
            if not self.auth_fail_closed:
                raise ValueError("AUTH_FAIL_CLOSED must be true in production.")
            if "*" in self.cors_allowed_origins:
                raise ValueError("Wildcard CORS origins are forbidden in production.")
            if not db_url:
                raise ValueError("DATABASE_URL is required in production.")
            if not self.redis_url.get_secret_value():
                raise ValueError("REDIS_URL is required in production.")
            if not self.object_storage_access_key.get_secret_value():
                raise ValueError("OBJECT_STORAGE_ACCESS_KEY is required in production.")
            if not self.object_storage_secret_key.get_secret_value():
                raise ValueError("OBJECT_STORAGE_SECRET_KEY is required in production.")
            if not self.object_storage_lock_enabled:
                raise ValueError(
                    "OBJECT_STORAGE_LOCK_ENABLED must be true in production."
                )
            if self.db_echo:
                raise ValueError("DB_ECHO must be false in production.")

        # Never allow the backend runtime to silently use admin/migrator DB URLs.
        lowered_db = db_url.lower()
        if "sentinel_x_admin" in lowered_db or "sentinel_x_migrator" in lowered_db:
            raise ValueError(
                "Runtime DATABASE_URL must use least-privilege role sentinel_x_app, "
                "never sentinel_x_migrator or sentinel_x_admin."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
