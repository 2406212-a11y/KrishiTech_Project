from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations import providers as p
from app.modules.market.models import DataSyncRun, PriceObservation, PriceQuarantineRecord
from app.modules.market.service import sync_datagov
from app.modules.reference.models import State


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, object] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict[str, object]:
        return self._payload


def test_datagov_live_unavailable_without_key() -> None:
    assert p.market_prices(Settings(datagov_mode="off")) is None
    with pytest.raises(p.ProviderNotConfigured, match="verify_datagov"):
        p.market_prices(Settings(datagov_mode="live", datagov_api_key=SecretStr("")))


def test_datagov_live_pagination_retries_and_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(p.time, "sleep", lambda _secs: None)
    calls: list[dict[str, object]] = []

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _FakeClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, params: dict[str, object]) -> _FakeResponse:
            calls.append(dict(params))
            if len(calls) == 1:
                return _FakeResponse(429)
            if params["offset"] == 0:
                return _FakeResponse(
                    200,
                    {
                        "total": 2,
                        "records": [
                            {
                                "state": "Maharashtra",
                                "district": "Pune",
                                "market": "Pune(Pimpri)",
                                "commodity": "Onion",
                                "arrival_date": "15/12/2026",
                                "min_price": "2800",
                                "max_price": "3400",
                                "modal_price": "3100",
                            }
                        ],
                    },
                )
            return _FakeResponse(
                200,
                {
                    "total": 2,
                    "records": [
                        {
                            "state": "Maharashtra",
                            "district": "Pune",
                            "market": "Pune(Pimpri)",
                            "commodity": "Onion",
                            "arrival_date": "16/12/2026",
                            "min_price": "2900",
                            "max_price": "3500",
                            "modal_price": "3200",
                        }
                    ],
                },
            )

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    client = p.market_prices(
        Settings(datagov_mode="live", datagov_api_key=SecretStr("secret-key"), datagov_max_retries=2)
    )
    assert isinstance(client, p.LiveDataGov)

    page1 = client.latest(
        "Maharashtra", district="Pune", market="Pune(Pimpri)", commodity="Onion", offset=0, limit=1
    )
    assert not page1.is_simulated
    assert page1.source == "datagov_api"
    assert page1.total == 2 and len(page1.records) == 1
    assert len(calls) == 2  # retried 429 once

    page2 = client.latest(
        "Maharashtra", district="Pune", market="Pune(Pimpri)", commodity="Onion", offset=1, limit=1
    )
    assert len(page2.records) == 1

    # 401/403 must fail immediately without retrying
    auth_calls = 0

    class _AuthFailClient(_FakeClient):
        def get(self, url: str, params: dict[str, object]) -> _FakeResponse:
            nonlocal auth_calls
            auth_calls += 1
            return _FakeResponse(403)

    monkeypatch.setattr(httpx, "Client", _AuthFailClient)
    with pytest.raises(p.ProviderRequestError, match="Invalid or unauthorized") as exc_info:
        client.latest("Maharashtra")
    assert exc_info.value.status_code == 403
    assert auth_calls == 1


def test_datagov_sync_idempotency_quarantine_and_job(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "datagov_mode", "live")
    monkeypatch.setattr(s, "datagov_api_key", SecretStr("secret-key"))
    monkeypatch.setattr(s, "datagov_page_size", 10)
    monkeypatch.setattr(s, "jobs_secret", "s" * 40)

    mh = db.scalar(select(State).where(State.code == "MH"))
    assert mh is not None

    records_v1 = (
        {
            "state": "Maharashtra",
            "district": "Pune",
            "market": "Pune(Pimpri)",
            "commodity": "Onion",
            "arrival_date": "16/12/2026",
            "min_price": "3000",
            "max_price": "3600",
            "modal_price": "3300",
        },
        {
            "state": "Maharashtra",
            "district": "Pune",
            "market": "Pune(Pimpri)",
            "commodity": "Onion",
            "arrival_date": "17/12/2026",
            "min_price": "100",
            "max_price": "200",
            "modal_price": "0",  # invalid non-positive modal price -> quarantine
        },
    )

    class _StubSource:
        def latest(self, state: str, **kwargs: object) -> p.PriceRecords:
            return p.PriceRecords(is_simulated=False, source="datagov_api", records=records_v1, total=2)

    monkeypatch.setattr(p, "market_prices", lambda _s=None: _StubSource())

    run1 = sync_datagov(db, state_id=mh.id, district="Pune", market="Pune(Pimpri)", commodity="Onion")
    assert run1.status == "succeeded"
    assert run1.rows_new == 1
    assert run1.rows_quarantined == 1
    assert str(run1.latest_reported_date) == "2026-12-16"

    obs = db.scalar(select(PriceObservation))
    assert obs is not None and obs.is_simulated is False

    # Conflicting same-date price should be quarantined without overwriting verified observation
    records_conflict = (
        {
            "state": "Maharashtra",
            "district": "Pune",
            "market": "Pune(Pimpri)",
            "commodity": "Onion",
            "arrival_date": "16/12/2026",
            "min_price": "3000",
            "max_price": "3600",
            "modal_price": "3999",
        },
    )
    monkeypatch.setattr(
        p,
        "market_prices",
        lambda _s=None: type(
            "_C",
            (),
            {
                "latest": lambda self, *a, **kw: p.PriceRecords(
                    is_simulated=False, source="datagov_api", records=records_conflict, total=1
                )
            },
        )(),
    )
    run2 = sync_datagov(db, state_id=mh.id, district="Pune", market="Pune(Pimpri)", commodity="Onion")
    assert run2.status == "succeeded" and run2.rows_new == 0 and run2.rows_quarantined == 1
    db.refresh(obs)
    assert str(obs.modal_price) == "3300.00"

    q_reasons = [r.reason_codes for r in db.scalars(select(PriceQuarantineRecord)).all()]
    assert ["conflicting_same_date_price"] in q_reasons

    # Scheduled mandi_sync job endpoint works and is idempotent on identical data
    monkeypatch.setattr(p, "market_prices", lambda _s=None: _StubSource())
    res = client.post("/api/v1/internal/jobs/mandi_sync", headers={"Authorization": "Bearer " + "s" * 40})
    assert res.status_code == 200
    assert res.json()["status"] == "succeeded"
    assert res.json()["stats"]["rows_provenance_only"] == 1
    assert db.scalar(select(DataSyncRun).order_by(DataSyncRun.started_at.desc())) is not None
