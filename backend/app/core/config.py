"""Application settings, read from environment variables (see .env.example at the repo root)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # general
    app_env: Literal["development", "test", "production"] = "development"
    app_timezone: str = "Asia/Kolkata"
    app_base_url: str = "http://localhost:3000"
    log_level: str = "INFO"

    # database: pooled URL for the app, direct URL for migrations (Neon)
    database_url: str = "postgresql+psycopg://kt:kt_local_only@localhost:5432/kt_dev"
    database_direct_url: str | None = None
    db_pool_size: int = 5
    db_max_overflow: int = 5

    # security
    session_cookie_name: str = "kt_session"
    csrf_cookie_name: str = "kt_csrf"
    session_ttl_days: int = 7
    session_cookie_secure: bool = False
    jobs_secret: str = ""
    admin_invite_ttl_hours: int = 48
    password_reset_email_ttl_minutes: int = 30
    password_reset_whatsapp_ttl_minutes: int = 10
    password_reset_admin_link_ttl_hours: int = 24
    trust_proxy_headers: bool = False  # true behind Render / the Next.js proxy
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # rate limits (single instance, in-memory; see assumption A9)
    login_fail_limit_identifier: int = 5
    login_fail_limit_ip: int = 20
    login_window_minutes: int = 15
    register_limit_ip_per_hour: int = 10
    reset_limit_identifier_per_hour: int = 3
    reset_limit_ip_per_hour: int = 10

    # email
    email_mode: Literal["console", "smtp", "off"] = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    email_from: str = ""

    # provider modes (Phase 2 ships mock adapters only)
    storage_mode: Literal["local", "r2"] = "local"
    storage_local_dir: str = "./var/storage"
    datagov_mode: Literal["off", "mock", "live"] = "off"
    weather_mode: Literal["mock", "live"] = "mock"
    llm_mode: Literal["mock", "anthropic"] = "mock"
    embeddings_mode: Literal["mock", "voyage"] = "mock"
    news_mode: Literal["mock", "live"] = "mock"
    whatsapp_mode: Literal["mock", "cloud"] = "mock"
    whatsapp_api_version: str = ""
    tts_server_mode: Literal["off", "sarvam"] = "off"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.app_env == "production":
            problems = []
            if not self.session_cookie_secure:
                problems.append("SESSION_COOKIE_SECURE must be true")
            if len(self.jobs_secret) < 32:
                problems.append("JOBS_SECRET must be at least 32 characters")
            if self.email_mode == "console":
                problems.append("EMAIL_MODE=console is for development only")
            if self.whatsapp_mode == "cloud" and not self.whatsapp_api_version:
                problems.append("WHATSAPP_API_VERSION is required when WHATSAPP_MODE=cloud")
            if problems:
                raise ValueError("; ".join(problems))
        return self

    @property
    def migration_url(self) -> str:
        return self.database_direct_url or self.database_url

    @property
    def is_pooled_neon(self) -> bool:
        return "-pooler." in self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
