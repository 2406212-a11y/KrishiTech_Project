from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.service import create_admin
from app.modules.reference.models import Crop, District, State, Unit
from tests.helpers import csrf, login, register_farmer


def test_weather_and_iot_calibration_idempotency(client: TestClient, db: Session) -> None:
    goa = db.scalar(select(State).where(State.code == "GA"))
    assert goa is not None
    dist = db.scalar(select(District).where(District.state_id == goa.id))
    acre = db.scalar(select(Unit).where(Unit.code == "ACRE"))
    paddy = db.scalar(select(Crop).where(Crop.name == "Paddy"))
    assert dist and acre and paddy

    farmer = TestClient(client.app, base_url="http://testserver")
    register_farmer(farmer, phone="9876522001")
    farm_id = farmer.post(
        "/api/v1/farms",
        headers=csrf(farmer),
        json={"name": "Weather Farm", "state_id": goa.id, "district_id": dist.id},
    ).json()["id"]
    plot_id = farmer.post(
        f"/api/v1/farms/{farm_id}/plots",
        headers=csrf(farmer),
        json={"name": "Wetland Plot", "area": "1.0", "area_unit_id": acre.id},
    ).json()["id"]
    cycle_id = farmer.post(
        "/api/v1/crop-cycles",
        headers=csrf(farmer),
        json={
            "plot_id": plot_id,
            "crop_id": paddy.id,
            "sowing_date": str(datetime.now(UTC).date() - timedelta(days=20)),
            "cultivated_area": "1.0",
            "area_unit_id": acre.id,
        },
    ).json()["id"]

    w = farmer.get(f"/api/v1/weather/plots/{plot_id}")
    assert w.status_code == 200
    assert w.json()["is_simulated"] is True
    assert len(w.json()["daily"]) == 7

    adv = farmer.get(f"/api/v1/weather/advisories?cycle={cycle_id}")
    assert adv.status_code == 200

    # Admin registers sensor & assigns to plot
    create_admin(db, email="iot-admin@example.com", full_name="IoT Admin", password="Admin-Password-2026!")
    admin = TestClient(client.app, base_url="http://testserver")
    assert login(admin, "iot-admin@example.com", "Admin-Password-2026!").status_code == 200

    reg = admin.post(
        "/api/v1/admin/sensors",
        headers=csrf(admin),
        json={"serial_number": "ESP32-GOA-001", "plot_id": plot_id, "depth_cm": 15},
    ).json()
    dev_id = reg["id"]
    tok1 = reg["device_token"]

    ts1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC).isoformat()
    # Ingest before calibration -> calibrated_value must remain None
    ing1 = client.post(
        "/api/v1/iot/readings",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"readings": [{"metric": "soil_moisture_raw", "raw_value": "2000", "recorded_at": ts1}]},
    )
    assert ing1.status_code == 200 and ing1.json() == {"accepted": 1, "duplicates": 0, "rejected": 0}

    # Duplicate batch is idempotent
    ing_dup = client.post(
        "/api/v1/iot/readings",
        headers={"Authorization": f"Bearer {tok1}"},
        json={"readings": [{"metric": "soil_moisture_raw", "raw_value": "2000", "recorded_at": ts1}]},
    )
    assert ing_dup.status_code == 200 and ing_dup.json() == {"accepted": 0, "duplicates": 1, "rejected": 0}

    readings_before = farmer.get(f"/api/v1/sensors/{dev_id}/readings").json()
    assert len(readings_before) == 1
    assert readings_before[0]["is_calibrated"] is False
    assert readings_before[0]["calibrated_value"] is None

    # Rotate token -> old token rejected, new token works
    tok2 = admin.post(f"/api/v1/admin/sensors/{dev_id}/token", headers=csrf(admin)).json()["device_token"]
    assert (
        client.post(
            "/api/v1/iot/readings",
            headers={"Authorization": f"Bearer {tok1}"},
            json={"readings": [{"metric": "soil_moisture_raw", "raw_value": "1900", "recorded_at": ts1}]},
        ).status_code
        == 401
    )

    # Add calibration and ingest new reading -> calibrated_value computed
    admin.post(
        f"/api/v1/admin/sensors/{dev_id}/calibrations",
        headers=csrf(admin),
        json={
            "metric": "soil_moisture_raw",
            "method": "gravimetric_two_point",
            "coefficients": {"a": -0.05, "b": 140.0},
        },
    )
    ts2 = datetime(2026, 12, 1, 10, 15, tzinfo=UTC).isoformat()
    ing2 = client.post(
        "/api/v1/iot/readings",
        headers={"Authorization": f"Bearer {tok2}"},
        json={"readings": [{"metric": "soil_moisture_raw", "raw_value": "1800", "recorded_at": ts2}]},
    )
    assert ing2.status_code == 200 and ing2.json()["accepted"] == 1

    readings_after = farmer.get(f"/api/v1/sensors/{dev_id}/readings").json()
    cal_row = next(r for r in readings_after if r["is_calibrated"])
    assert Decimal(cal_row["calibrated_value"]) == Decimal("50.000")

    # Simulate readings -> labelled is_simulated=True
    sim = admin.post(f"/api/v1/admin/sensors/{dev_id}/simulate", headers=csrf(admin), json={"count": 3})
    assert sim.status_code == 200 and sim.json()["accepted"] == 3
    all_r = farmer.get(f"/api/v1/sensors/{dev_id}/readings").json()
    assert sum(1 for r in all_r if r["is_simulated"]) == 3
