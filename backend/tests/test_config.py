import pytest

from app.core.config import Settings


def test_cors_origins_comma_separated_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://krishitech.example/")
    assert Settings().cors_origin_list == ["http://localhost:3000", "https://krishitech.example"]


def test_production_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EMAIL_MODE", "console")
    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE"):
        Settings()


def test_pooled_neon_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/db?sslmode=require"
    )
    monkeypatch.setenv(
        "DATABASE_DIRECT_URL", "postgresql+psycopg://u:p@ep-x.ap-southeast-1.aws.neon.tech/db?sslmode=require"
    )
    s = Settings()
    assert s.is_pooled_neon and "-pooler." not in s.migration_url
