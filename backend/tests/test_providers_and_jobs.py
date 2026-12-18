from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations import providers as p


def test_mocks_are_labelled_simulated() -> None:
    s = Settings()
    assert p.whatsapp(s).send_text("+919876543210", "hello").is_simulated
    f = p.weather(s).forecast(15.5, 73.8, days=3)
    assert f.is_simulated and len(f.days) == 3
    assert p.llm(s).complete("sys", [{"role": "user", "content": "hi"}]).text.startswith("[Simulated")
    e = p.embeddings(s).embed(["okra", "okra", "mango"])
    assert e.is_simulated and e.vectors[0] == e.vectors[1] != e.vectors[2]


def test_datagov_off_by_default_and_real_modes_fail_loudly() -> None:
    assert p.market_prices(Settings()) is None  # external dependency: off unless configured
    mock = p.market_prices(Settings(datagov_mode="mock"))
    assert mock is not None and mock.latest("Goa").is_simulated
    with pytest.raises(p.ProviderNotConfigured, match="verify_datagov"):
        p.market_prices(Settings(datagov_mode="live", datagov_api_key=SecretStr("")))
    with pytest.raises(p.ProviderNotConfigured):
        p.whatsapp(
            Settings(whatsapp_mode="cloud", whatsapp_api_version="vX", whatsapp_access_token=SecretStr(""))
        )
    with pytest.raises(p.ProviderNotConfigured):
        p.llm(Settings(llm_mode="anthropic", anthropic_api_key=SecretStr("")))
    assert p.tts_server_enabled(Settings()) is False


def test_local_storage_confines_keys(tmp_path: Path) -> None:
    st = p.LocalStorage(str(tmp_path))
    st.put("crop/a.txt", b"x", "text/plain")
    assert st.get("crop/a.txt") == b"x" and st.exists("crop/a.txt")
    with pytest.raises(ValueError):
        st.put("../escape.txt", b"x", "text/plain")


def test_jobs_endpoint_requires_secret(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "jobs_secret", "s" * 40)
    assert client.post("/api/v1/internal/jobs/cleanup").status_code == 401
    assert (
        client.post("/api/v1/internal/jobs/cleanup", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    r = client.post("/api/v1/internal/jobs/cleanup", headers={"Authorization": "Bearer " + "s" * 40})
    assert r.status_code == 200 and r.json()["status"] == "succeeded"
    assert db.execute(text("select status from job_run")).scalar() == "succeeded"
    assert (
        client.post("/api/v1/internal/jobs/nope", headers={"Authorization": "Bearer " + "s" * 40}).status_code
        == 404
    )
    assert "/api/v1/internal/jobs/{job_name}" not in client.get("/api/v1/openapi.json").json()["paths"]


def test_jobs_endpoint_disabled_without_secret(client: TestClient) -> None:
    # Empty JOBS_SECRET (the default) must not let an empty bearer token through.
    assert (
        client.post("/api/v1/internal/jobs/cleanup", headers={"Authorization": "Bearer "}).status_code == 401
    )


def test_cleanup_expires_old_reset_tokens(client: TestClient, db: Session) -> None:
    from app.jobs.router import cleanup
    from app.modules.identity.models import PasswordResetToken
    from tests.helpers import register_farmer

    register_farmer(client)
    db.execute(
        text(
            "insert into password_reset_token (user_id, channel, token_hash, expires_at) "
            "select id, 'admin_link', '\\x01', now() - interval '1 hour' from app_user"
        )
    )
    db.commit()
    assert cleanup(db)["reset_tokens_expired"] == 1
    db.commit()
    assert db.scalar(select(PasswordResetToken.revoked_at)) is not None


def test_job_concurrency_uses_advisory_lock(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from app.core.config import get_settings
    from app.jobs import router as jobs_router

    monkeypatch.setattr(get_settings(), "jobs_secret", "s" * 40)
    entered = threading.Event()
    release = threading.Event()
    calls = 0

    def slow_job(session: Session) -> dict[str, int]:
        nonlocal calls
        calls += 1
        entered.set()
        assert release.wait(timeout=5)
        return {"ok": 1}

    monkeypatch.setitem(jobs_router.JOBS, "slow_test", slow_job)

    results: list[tuple[int, dict[str, object]]] = []

    def invoke() -> None:
        with TestClient(client.app, base_url="http://testserver") as c:
            r = c.post("/api/v1/internal/jobs/slow_test", headers={"Authorization": "Bearer " + "s" * 40})
            results.append((r.status_code, r.json()))

    t1 = threading.Thread(target=invoke)
    t1.start()
    assert entered.wait(timeout=5)

    r2 = client.post("/api/v1/internal/jobs/slow_test", headers={"Authorization": "Bearer " + "s" * 40})
    assert r2.status_code == 200, r2.text
    assert r2.json() == {"job": "slow_test", "status": "skipped_locked"}

    release.set()
    t1.join(timeout=5)
    assert calls == 1
    assert results == [(200, {"job": "slow_test", "status": "succeeded", "stats": {"ok": 1}})]


def test_failed_job_is_recorded_and_returns_500(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.jobs import router as jobs_router
    from app.jobs.models import JobRun

    monkeypatch.setattr(get_settings(), "jobs_secret", "s" * 40)

    def broken_job(session: Session) -> dict[str, int]:
        raise RuntimeError("boom")

    monkeypatch.setitem(jobs_router.JOBS, "broken_test", broken_job)
    r = client.post("/api/v1/internal/jobs/broken_test", headers={"Authorization": "Bearer " + "s" * 40})
    assert r.status_code == 500
    assert r.json()["status"] == "failed"
    assert r.json()["error"] == "RuntimeError"

    row = db.scalar(select(JobRun).where(JobRun.job_name == "broken_test"))
    assert row is not None
    assert row.status == "failed"
    assert row.error == "RuntimeError: boom"
    assert row.finished_at is not None

    # Advisory lock was released in finally, so a subsequent run can acquire it.
    monkeypatch.setitem(jobs_router.JOBS, "broken_test", lambda _s: {"recovered": 1})
    r2 = client.post("/api/v1/internal/jobs/broken_test", headers={"Authorization": "Bearer " + "s" * 40})
    assert r2.status_code == 200 and r2.json()["status"] == "succeeded"
