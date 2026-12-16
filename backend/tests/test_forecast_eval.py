from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.market import forecast_eval
from app.modules.market.dry_run import ensure_pune_pimpri_market
from app.modules.market.forecast_eval import (
    ArtifactHorizon,
    ForecastEvalArtifact,
    evaluate_series,
    held_out_window_start,
    predict_last_and_ses,
    today_ist,
)
from app.modules.market.models import Commodity, Grade, Market, MarketVariety, PriceObservation
from app.modules.market.service import ensure_market_defaults
from app.modules.reference.models import District, State, Unit
from tests.helpers import register_farmer


def _daily_series(start: date, prices: list[int]) -> list[tuple[date, Decimal]]:
    return [(start + timedelta(days=i), Decimal(str(p))) for i, p in enumerate(prices)]


def _seed_pune_onion(db: Session, *, end_date: date = date(2026, 12, 1)) -> tuple[int, int]:
    mkt = ensure_pune_pimpri_market(db)
    sources = ensure_market_defaults(db)
    agm = sources["agmarknet_import"]
    quintal = db.query(Unit).filter_by(code="QUINTAL").one()
    grade = db.query(Grade).filter_by(code="Unspecified").one()
    comm = Commodity(name="Onion", default_unit_id=quintal.id)
    db.add(comm)
    db.flush()
    var = MarketVariety(commodity_id=comm.id, name="Unspecified")
    db.add(var)
    db.flush()

    rng = random.Random(42)
    d = date(2024, 6, 1)
    while d <= end_date:
        db.add(
            PriceObservation(
                market_id=mkt.id,
                commodity_id=comm.id,
                variety_id=var.id,
                grade_id=grade.id,
                unit_id=quintal.id,
                reported_date=d,
                modal_price=(
                    Decimal("3500")
                    if d == date(2026, 12, 1)
                    else Decimal(str(rng.randint(1800, 2200)))
                ),
                first_source_id=agm.id,
                source_count=1,
            )
        )
        d += timedelta(days=1)
    db.commit()
    return mkt.id, comm.id


def test_no_future_data_leakage_and_replay_cutoff(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    obs_short = _daily_series(date(2025, 1, 1), [1000, 1100, 1200, 1300])
    obs_with_future = obs_short + _daily_series(date(2025, 1, 5), [9000, 9500, 9900])
    assert predict_last_and_ses(obs_short, date(2025, 1, 4), 0.3) == predict_last_and_ses(
        obs_with_future, date(2025, 1, 4), 0.3
    )

    mkt_id, comm_id = _seed_pune_onion(db, end_date=date(2026, 12, 5))
    register_farmer(client, phone="9876500199")

    # 1. Replay on 2025-12-01 (before 2026-12-01 evaluation cutoff) -> unavailable, 0 prices
    monkeypatch.setattr(forecast_eval, "today_ist", lambda: date(2025, 12, 1))
    replay = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={mkt_id}")
    assert replay.status_code == 200
    assert replay.json()["available"] is False
    assert replay.json()["horizons"] == []

    # 2. On 2026-12-01, post-origin observations (2026-12-02..2026-12-05) do not affect estimate
    monkeypatch.setattr(forecast_eval, "today_ist", lambda: date(2026, 12, 1))
    at_dec1 = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={mkt_id}").json()
    assert at_dec1["available"] is True
    assert at_dec1["latest_reported_date"] == "2026-12-01"
    assert at_dec1["latest_reported_price"] == "3500.00"
    assert len(at_dec1["horizons"]) == 7

    # 3. Horizon failing publication gate returns no price
    gated_art = ForecastEvalArtifact(
        evaluation_cutoff=date(2026, 12, 1),
        horizons={
            h: ArtifactHorizon(
                horizon_days=h,
                alpha=0.4,
                held_out_scored=351,
                baseline_mae=Decimal("260.00"),
                model_mae=Decimal("220.00"),
                publish=(h != 3),
            )
            for h in range(1, 8)
        },
    )
    gated = forecast_eval.build_pune_onion_forecast_card(
        db,
        market_id=mkt_id,
        commodity_id=comm_id,
        forecast_date=date(2026, 12, 1),
        artifact=gated_art,
    )
    assert [row["horizon_days"] for row in gated["horizons"]] == [1, 2, 4, 5, 6, 7]

    # 4. Unsupported market/commodity returns clear unavailable message
    mh = db.query(State).filter_by(code="MH").one()
    other_dist = db.query(District).filter(District.state_id == mh.id, District.name != "Pune").first()
    assert other_dist is not None
    other_mkt = Market(state_id=mh.id, district_id=other_dist.id, name="Lasalgaon")
    db.add(other_mkt)
    db.commit()
    unsup = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={other_mkt.id}")
    assert unsup.json()["available"] is False
    assert unsup.json()["reason"] == "Forecast unavailable for this market and commodity"


def test_freshness_boundary_dec_8_vs_dec_9(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    mkt_id, comm_id = _seed_pune_onion(db, end_date=date(2026, 12, 1))
    register_farmer(client, phone="9876500200")

    # Exactly 7 days after 2026-12-01 (2026-12-08) -> 7 eligible forecasts, targets +1..+7
    monkeypatch.setattr(forecast_eval, "today_ist", lambda: date(2026, 12, 8))
    dec8 = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={mkt_id}").json()
    assert dec8["available"] is True
    assert len(dec8["horizons"]) == 7
    assert [h["target_date"] for h in dec8["horizons"]] == [
        (date(2026, 12, 8) + timedelta(days=i)).isoformat() for i in range(1, 8)
    ]

    # 8 days after 2026-12-01 (2026-12-09) -> 0 forecasts, unavailable
    monkeypatch.setattr(forecast_eval, "today_ist", lambda: date(2026, 12, 9))
    dec9 = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={mkt_id}").json()
    assert dec9["available"] is False
    assert dec9["horizons"] == []
    assert "more than seven days old" in dec9["reason"]


def test_held_out_split_and_unrounded_mae_gate() -> None:
    assert held_out_window_start(date(2026, 12, 1)) == date(2025, 12, 2)
    old_obs = _daily_series(date(2024, 1, 1), [2000] * 400)
    assert evaluate_series(old_obs).as_of_date == today_ist()


def test_simulated_observations_excluded_from_loader_and_forecast_card(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    mkt_id, comm_id = _seed_pune_onion(db, end_date=date(2026, 12, 1))
    agm = ensure_market_defaults(db)["agmarknet_import"]
    quintal = db.query(Unit).filter_by(code="QUINTAL").one()
    grade = db.query(Grade).filter_by(code="Unspecified").one()
    var = db.query(MarketVariety).filter_by(commodity_id=comm_id, name="Unspecified").one()

    # Add a newer simulated quote on 2026-12-08 (which would make 2026-12-09 look fresh if included)
    db.add(
        PriceObservation(
            market_id=mkt_id,
            commodity_id=comm_id,
            variety_id=var.id,
            grade_id=grade.id,
            unit_id=quintal.id,
            reported_date=date(2026, 12, 8),
            modal_price=Decimal("9999.00"),
            first_source_id=agm.id,
            source_count=1,
            is_simulated=True,
        )
    )
    db.commit()

    # Offline loader excludes simulated row
    loaded = forecast_eval.load_pune_onion_observations(db)
    assert loaded[-1] == (date(2026, 12, 1), Decimal("3500.00"))
    assert all(d != date(2026, 12, 8) for d, _ in loaded)

    # Forecast API on 2026-12-09 keeps real 2026-12-01 quote as latest report and stays unavailable
    register_farmer(client, phone="9876500201")
    monkeypatch.setattr(forecast_eval, "today_ist", lambda: date(2026, 12, 9))
    resp = client.get(f"/api/v1/prices/forecast-card?commodity={comm_id}&market={mkt_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert body["latest_reported_date"] == "2026-12-01"
    assert body["latest_reported_price"] == "3500.00"
    assert body["horizons"] == []
    assert "more than seven days old" in body["reason"]
