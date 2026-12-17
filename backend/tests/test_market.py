from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine
from app.modules.identity.service import create_admin
from app.modules.market.models import PriceObservation, PriceProvenance, PriceQuarantineRecord
from tests.helpers import csrf, login, make_admin


def _upload_csv(client: TestClient, csv_text: str) -> str:
    data = csv_text.encode("utf-8")
    up = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={"purpose": "import_file", "content_type": "text/csv", "size_bytes": len(data)},
    ).json()
    client.put(f"/api/v1/media/{up['media_id']}/upload", headers=csrf(client), content=data)
    client.post(f"/api/v1/media/{up['media_id']}/complete", headers=csrf(client))
    return str(up["media_id"])


def test_import_quarantine_dedupe_release_and_rules(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    create_admin(db, email="mkt-a1@example.com", full_name="Admin One", password="Admin-Password-2026!")
    create_admin(db, email="mkt-a2@example.com", full_name="Admin Two", password="Admin-Password-2026!")

    a1 = TestClient(client.app, base_url="http://testserver")
    assert login(a1, "mkt-a1@example.com", "Admin-Password-2026!").status_code == 200

    csv1 = (
        "state,district,market,commodity,arrival_date,min_price,max_price,modal_price,unit\n"
        "Goa,North Goa,Mapusa APMC,Tomato,2026-11-01,1800,2400,2100,QUINTAL\n"
        "Goa,North Goa,Mapusa APMC,Tomato,2026-11-02,0,0,0,QUINTAL\n"
        "Goa,North Goa,Mapusa APMC,Tomato,2026-11-03,2000,2200,2500,QUINTAL\n"
    )
    m1 = _upload_csv(a1, csv1)
    j1 = a1.post(
        "/api/v1/admin/imports",
        headers=csrf(a1),
        json={"media_id": m1, "source_code": "agmarknet_import"},
    ).json()
    prof = a1.post(f"/api/v1/admin/imports/{j1['id']}/profile", headers=csrf(a1)).json()
    assert prof["profile"]["all_prices_zero_rows"] == 1

    c1 = a1.post(f"/api/v1/admin/imports/{j1['id']}/commit", headers=csrf(a1)).json()
    assert c1["rows_new"] == 2
    assert c1["rows_quarantined"] == 1
    assert c1["rows_flagged"] == 1  # modal 2500 > max 2200 (kept, flagged=1)
    assert c1["rows_rejected_by_rule"] == 0

    # Quarantined all-zero row is held in pending_review, never deleted
    q_rows = a1.get("/api/v1/admin/quarantine?status=pending_review").json()
    assert len(q_rows) == 1 and "all_prices_zero" in q_rows[0]["reason_codes"]

    # Releasing a quarantined row creates an observation with flag 16
    rel = a1.post(
        f"/api/v1/admin/quarantine/{q_rows[0]['id']}/release",
        headers=csrf(a1),
        json={"note": "Verified zero placeholder"},
    ).json()
    assert rel["status"] == "released"
    obs_rel = db.get(PriceObservation, rel["released_observation_id"])
    assert obs_rel is not None and (obs_rel.quality_flags & 16) == 16

    # Re-importing same observation from another source adds provenance only, no duplicate obs
    csv2 = (
        "state,district,market,commodity,arrival_date,min_price,max_price,modal_price,unit\n"
        "Goa,North Goa,Mapusa APMC,Tomato,2026-11-01,1800,2400,2100,QUINTAL\n"
    )
    m2 = _upload_csv(a1, csv2)
    j2 = a1.post(
        "/api/v1/admin/imports",
        headers=csrf(a1),
        json={"media_id": m2, "source_code": "manual_daily_upload"},
    ).json()
    c2 = a1.post(f"/api/v1/admin/imports/{j2['id']}/commit", headers=csrf(a1)).json()
    assert c2["rows_new"] == 0 and c2["rows_provenance_only"] == 1
    assert db.scalar(select(func.count(PriceObservation.id))) == 3
    assert db.scalar(select(func.count(PriceProvenance.id))) >= 3

    # Propose & approve an import rule (must be approved by a different admin)
    rule = a1.post(
        "/api/v1/admin/import-rules",
        headers=csrf(a1),
        json={
            "source_code": "krishlal_raw",
            "rule_code": "krishlal_all_zero_reject",
            "description": "Reject all-zero placeholders from krishlal_raw",
            "condition": {"all_prices_zero": True},
            "action": "reject",
        },
    ).json()
    assert a1.post(f"/api/v1/admin/import-rules/{rule['id']}/approve", headers=csrf(a1)).status_code == 403

    a2 = TestClient(client.app, base_url="http://testserver")
    assert login(a2, "mkt-a2@example.com", "Admin-Password-2026!").status_code == 200
    assert a2.post(f"/api/v1/admin/import-rules/{rule['id']}/approve", headers=csrf(a2)).status_code == 200

    csv3 = (
        "state,district,market,commodity,arrival_date,min_price,max_price,modal_price,unit\n"
        "Goa,North Goa,Mapusa APMC,Tomato,2026-11-05,0,0,0,QUINTAL\n"
    )
    m3 = _upload_csv(a1, csv3)
    j3 = a1.post(
        "/api/v1/admin/imports",
        headers=csrf(a1),
        json={"media_id": m3, "source_code": "krishlal_raw"},
    ).json()
    c3 = a1.post(f"/api/v1/admin/imports/{j3['id']}/commit", headers=csrf(a1)).json()
    assert c3["rows_rejected_by_rule"] == 1
    assert db.scalar(select(func.count(PriceQuarantineRecord.id))) == 2  # preserved, never deleted


def test_price_series_history_and_inclusive_dates(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    make_admin(db, "series@example.com")
    assert login(client, "series@example.com").status_code == 200
    for source, days in [("agmarknet_import", [4, 1, 2]), ("manual_daily_upload", [3])]:
        lines = ["state,district,market,commodity,arrival_date,min_price,max_price,modal_price,unit"]
        for day in days:
            lines.append(f"Maharashtra,Pune,Pune(Pimpri),Onion,2026-10-0{day},1000,2000,{day+1500},QUINTAL")
        job = client.post(
            "/api/v1/admin/imports",
            headers=csrf(client),
            json={"media_id": _upload_csv(client, "\n".join(lines)), "source_code": source},
        ).json()
        result = client.post(f"/api/v1/admin/imports/{job['id']}/commit", headers=csrf(client))
        assert result.json()["rows_new"] == len(days)

    obs = db.scalars(select(PriceObservation)).first()
    assert obs is not None
    params = {"market": obs.market_id, "commodity": obs.commodity_id}
    path = "/api/v1/prices/series"
    statements: list[str] = []

    def record_sql(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(get_engine(), "before_cursor_execute", record_sql)
    try:
        full = client.get(path, params=params)
    finally:
        event.remove(get_engine(), "before_cursor_execute", record_sql)
    assert full.status_code == 200
    # Two auth queries, one series query, six shared references and two distinct sources.
    assert len(statements) <= 11
    rows = full.json()
    historical = "AGMARKNET Historical Import"
    assert [
        (r["reported_date"], Decimal(r["modal_price"]), r["source_name"], r["source_count"]) for r in rows
    ] == [
        ("2026-10-01", 1501, historical, 1),
        ("2026-10-02", 1502, historical, 1),
        ("2026-10-03", 1503, "Manual Daily Price Upload", 1),
        ("2026-10-04", 1504, historical, 1),
    ]
    filtered = client.get(path, params={**params, "from": "2026-10-02", "to": "2026-10-03"})
    assert filtered.status_code == 200
    assert filtered.json() == rows[1:3]


def test_datagov_sync_and_forecast_gate(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    create_admin(db, email="mkt-f1@example.com", full_name="Admin F1", password="Admin-Password-2026!")
    a1 = TestClient(client.app, base_url="http://testserver")
    assert login(a1, "mkt-f1@example.com", "Admin-Password-2026!").status_code == 200

    # Default DATAGOV_MODE=off records not_configured
    s_off = a1.post("/api/v1/admin/sync/datagov", headers=csrf(a1)).json()
    assert s_off["status"] == "not_configured"

    # Mock mode ingests simulated observation
    monkeypatch.setattr(get_settings(), "datagov_mode", "mock")
    s_mock = a1.post("/api/v1/admin/sync/datagov", headers=csrf(a1)).json()
    assert s_mock["status"] == "succeeded" and s_mock["rows_new"] == 1

    latest = a1.get("/api/v1/prices/latest").json()
    assert len(latest) == 1 and latest[0]["is_simulated"] is True

    # Import 16 days of steady/smooth prices to train and pass the forecast gate
    lines = ["state,district,market,commodity,arrival_date,min_price,max_price,modal_price,unit"]
    start = date(2026, 10, 1)
    for i in range(16):
        d = start + timedelta(days=i)
        p = Decimal("2000") + Decimal(i * 10)
        lines.append(f"Goa,North Goa,Mapusa APMC,Okra,{d},{p-100},{p+100},{p},QUINTAL")
    m_fc = _upload_csv(a1, "\n".join(lines))
    j_fc = a1.post("/api/v1/admin/imports", headers=csrf(a1), json={"media_id": m_fc}).json()
    a1.post(f"/api/v1/admin/imports/{j_fc['id']}/commit", headers=csrf(a1))

    obs_okra = next(x for x in a1.get("/api/v1/prices/latest").json() if x["commodity_name"] == "Okra")
    tr = a1.post(
        "/api/v1/admin/forecasts/train",
        headers=csrf(a1),
        json={"commodity_id": obs_okra["commodity_id"], "market_id": obs_okra["market_id"]},
    ).json()
    assert "passed_gate" in tr
