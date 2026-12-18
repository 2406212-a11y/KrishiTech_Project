"""Application settings, read from environment variables (see .env.example at the repo root)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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
    # Comma-separated, as in .env.example (e.g. "http://localhost:3000,https://krishitech.example").
    cors_origins: str = "http://localhost:3000"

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
    r2_account_id: str = Field(default="", pattern=r"^(?:[a-fA-F0-9]{32})?$")
    r2_access_key_id: str = ""
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket: str = ""
    datagov_mode: Literal["off", "mock", "live"] = "off"
    datagov_api_key: SecretStr = SecretStr("")
    datagov_base_url: str = "https://api.data.gov.in"
    datagov_resource_id: str = "9ef84268-d588-465a-a308-a864a43d0070"
    datagov_page_size: int = Field(default=500, ge=1, le=1000)
    datagov_states: str = "Goa,Maharashtra,Karnataka"
    datagov_timeout_seconds: float = 15.0
    datagov_max_retries: int = 2
    weather_mode: Literal["mock", "live"] = "mock"
    llm_mode: Literal["mock", "anthropic", "gemini"] = "mock"
    anthropic_api_key: SecretStr = SecretStr("")
    llm_model: str = "claude-haiku-5-5"
    anthropic_version: str = "2026-10-21"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    embeddings_mode: Literal["mock", "voyage"] = "mock"
    voyage_api_key: SecretStr = SecretStr("")
    voyage_base_url: str = "https://ai.mongodb.com/v1"
    embeddings_model: str = "voyage-4-lite"
    embeddings_dim: int = 1024
    news_mode: Literal["mock", "live"] = "mock"
    gnews_api_key: SecretStr = SecretStr("")
    whatsapp_mode: Literal["mock", "cloud"] = "mock"
    whatsapp_api_version: str = "v25.0"
    whatsapp_app_secret: SecretStr = SecretStr("")
    whatsapp_verify_token: SecretStr = SecretStr("")
    whatsapp_access_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_display_number: str = ""
    whatsapp_timeout_seconds: float = 10.0
    whatsapp_max_retries: int = 2
    tts_server_mode: Literal["off", "sarvam"] = "off"
    sarvam_api_key: SecretStr = SecretStr("")
    sarvam_tts_model: str = "bulbul:v4-flash"

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        r2_settings = (
            self.r2_account_id,
            self.r2_access_key_id,
            self.r2_secret_access_key.get_secret_value(),
            self.r2_bucket,
        )
        if self.storage_mode == "r2" and not all(r2_settings):
            raise ValueError(
                "R2 storage requires R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY and R2_BUCKET"
            )
        if self.app_env == "production":
            problems = []
            if not self.session_cookie_secure:
                problems.append("SESSION_COOKIE_SECURE must be true")
            if len(self.jobs_secret) < 32:
                problems.append("JOBS_SECRET must be at least 32 characters")
            if self.email_mode == "console":
                problems.append("EMAIL_MODE=console is for development only")
            if self.email_mode == "smtp" and (not self.smtp_host or not self.email_from):
                problems.append("SMTP_HOST and EMAIL_FROM are required when EMAIL_MODE=smtp")
            if self.whatsapp_mode == "cloud" and not all(
                (
                    self.whatsapp_api_version,
                    self.whatsapp_app_secret.get_secret_value(),
                    self.whatsapp_verify_token.get_secret_value(),
                    self.whatsapp_access_token.get_secret_value(),
                    self.whatsapp_phone_number_id,
                )
            ):
                problems.append(
                    "WHATSAPP_API_VERSION, WHATSAPP_APP_SECRET, WHATSAPP_VERIFY_TOKEN, "
                    "WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID are required when WHATSAPP_MODE=cloud"
                )
            if problems:
                raise ValueError("; ".join(problems))
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def migration_url(self) -> str:
        return self.database_direct_url or self.database_url

    @property
    def is_pooled_neon(self) -> bool:
        return "-pooler." in self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
