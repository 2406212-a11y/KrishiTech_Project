from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.reference.models import Crop, District, State, Unit
from tests.helpers import csrf, register_buyer, register_farmer


def _ref_ids(db: Session) -> tuple[int, int, int, int, int, int, int]:
    goa = db.scalar(select(State).where(State.code == "GA"))
    assert goa is not None
    dist = db.scalar(select(District).where(District.state_id == goa.id))
    assert dist is not None
    acre = db.scalar(select(Unit).where(Unit.code == "ACRE"))
    kg = db.scalar(select(Unit).where(Unit.code == "KG"))
    quintal = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    piece = db.scalar(select(Unit).where(Unit.code == "NOS"))
    paddy = db.scalar(select(Crop).where(Crop.name == "Paddy"))
    assert acre and kg and quintal and piece and paddy
    return goa.id, dist.id, acre.id, kg.id, quintal.id, piece.id, paddy.id


def _create_farm_and_plot(client: TestClient, state_id: int, dist_id: int, acre_id: int) -> tuple[str, str]:
    r_farm = client.post(
        "/api/v1/farms",
        headers=csrf(client),
        json={
            "name": "Zuari Valley Farm",
            "state_id": state_id,
            "district_id": dist_id,
            "village": "Ponda",
            "total_area": "5.0",
            "area_unit_id": acre_id,
        },
    )
    assert r_farm.status_code == 201, r_farm.text
    farm_id = r_farm.json()["id"]
    assert Decimal(r_farm.json()["area_ha"]) == Decimal("2.0234")

    r_plot = client.post(
        f"/api/v1/farms/{farm_id}/plots",
        headers=csrf(client),
        json={
            "name": "North Terrace",
            "area": "2.0",
            "area_unit_id": acre_id,
            "soil_type": "laterite",
            "irrigation_method": "drip",
        },
    )
    assert r_plot.status_code == 201, r_plot.text
    return farm_id, r_plot.json()["id"]


def test_farm_plot_ownership_and_permissions(client: TestClient, db: Session) -> None:
    state_id, dist_id, acre_id, *_ = _ref_ids(db)
    register_farmer(client, phone="9876500001")
    farm_id, plot_id = _create_farm_and_plot(client, state_id, dist_id, acre_id)

    # Another farmer cannot read or modify it
    other = TestClient(client.app, base_url="http://testserver")
    register_farmer(other, phone="9876500002")
    assert other.get(f"/api/v1/farms/{farm_id}").status_code == 404
    assert other.get(f"/api/v1/plots/{plot_id}").status_code == 404

    # Buyer gets 403 on farmer routes
    buyer = TestClient(client.app, base_url="http://testserver")
    register_buyer(buyer, email="buyer-p3@example.com")
    assert buyer.get("/api/v1/farms").status_code == 403


def test_single_multi_and_perennial_lifecycles_and_void_rules(client: TestClient, db: Session) -> None:
    state_id, dist_id, acre_id, kg_id, q_id, pc_id, paddy_id = _ref_ids(db)
    tomato = db.scalar(select(Crop).where(Crop.name == "Tomato"))
    cashew = db.scalar(select(Crop).where(Crop.name == "Cashew Nut"))
    assert tomato and cashew

    register_farmer(client, phone="9876500003")
    _, plot_id = _create_farm_and_plot(client, state_id, dist_id, acre_id)

    # Disallowed lifecycle_type -> 422
    r_bad = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": paddy_id,
            "lifecycle_type": "perennial",
            "sowing_date": str(date.today() - timedelta(days=30)),
            "cultivated_area": "1.0",
            "area_unit_id": acre_id,
        },
    )
    assert r_bad.status_code == 422 and r_bad.json()["error"]["code"] == "lifecycle_not_allowed"

    # Area exceeds plot -> 422
    r_big = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": paddy_id,
            "sowing_date": str(date.today() - timedelta(days=30)),
            "cultivated_area": "3.0",
            "area_unit_id": acre_id,
        },
    )
    assert r_big.status_code == 422 and r_big.json()["error"]["code"] == "area_exceeds_plot"

    # 1) Single-harvest cycle completes on its harvest event (with mixed mass units q + kg)
    c1 = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": paddy_id,
            "sowing_date": str(date.today() - timedelta(days=90)),
            "cultivated_area": "1.0",
            "area_unit_id": acre_id,
        },
    )
    assert c1.status_code == 201
    c1_id = c1.json()["id"]
    assert c1.json()["status"] == "active"

    # Mixing mass + count is refused
    r_mix = client.post(
        f"/api/v1/crop-cycles/{c1_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": str(date.today()),
            "lots": [
                {"quantity": "2", "unit_id": q_id, "grade": "A"},
                {"quantity": "50", "unit_id": pc_id, "grade": "B"},
            ],
        },
    )
    assert r_mix.status_code == 422 and r_mix.json()["error"]["code"] == "incompatible_units"

    # Mixed mass units (2 q + 50 kg = 250 kg = 2.5 q)
    h1 = client.post(
        f"/api/v1/crop-cycles/{c1_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": str(date.today()),
            "unit_id": q_id,
            "lots": [
                {"quantity": "2", "unit_id": q_id, "grade": "A"},
                {"quantity": "50", "unit_id": kg_id, "grade": "B"},
            ],
        },
    )
    assert h1.status_code == 201, h1.text
    ev1 = h1.json()
    assert Decimal(ev1["total_quantity_base"]) == Decimal("250.000")
    assert Decimal(ev1["total_quantity"]) == Decimal("2.500")
    assert ev1["is_final_harvest"] is True
    assert ev1["cycle_status"] == "completed"
    assert len(ev1["lots"]) == 2

    # Voiding unallocated event re-opens single-harvest cycle to active
    v1 = client.post(
        f"/api/v1/harvest-events/{ev1['id']}/void",
        headers=csrf(client),
        json={"reason": "Entered wrong weight"},
    )
    assert v1.status_code == 200 and v1.json()["cycle_status"] == "active"

    # Re-record and simulate an allocation; voiding must now be refused (409)
    h1b = client.post(
        f"/api/v1/crop-cycles/{c1_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": str(date.today()),
            "lots": [{"quantity": "100", "unit_id": kg_id, "grade": "A"}],
        },
    ).json()
    lot_id = h1b["lots"][0]["id"]
    db.execute(text("update produce_lot set reserved_quantity = 10 where id = :id"), {"id": lot_id})
    db.commit()
    v_refused = client.post(
        f"/api/v1/harvest-events/{h1b['id']}/void",
        headers=csrf(client),
        json={"reason": "Try voiding allocated lot"},
    )
    assert (
        v_refused.status_code == 409 and v_refused.json()["error"]["code"] == "harvest_event_has_allocations"
    )

    # 2) Multi-harvest cycle stays in_harvest until closed
    c2_id = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": tomato.id,
            "sowing_date": str(date.today() - timedelta(days=60)),
            "cultivated_area": "0.5",
            "area_unit_id": acre_id,
        },
    ).json()["id"]
    h2 = client.post(
        f"/api/v1/crop-cycles/{c2_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": str(date.today()),
            "lots": [{"quantity": "40", "unit_id": kg_id}],
        },
    )
    assert h2.status_code == 201 and h2.json()["cycle_status"] == "in_harvest"
    r_close = client.post(
        f"/api/v1/crop-cycles/{c2_id}/status",
        headers=csrf(client),
        json={"action": "close"},
    )
    assert r_close.status_code == 200 and r_close.json()["status"] == "completed"

    # 3) Perennial cycle records harvests in two seasons and stays in_production until retired
    c3_id = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": cashew.id,
            "sowing_date": "2022-06-15",
            "sowing_date_precision": "month",
            "current_season_label": "2025-26",
            "cultivated_area": "0.5",
            "area_unit_id": acre_id,
        },
    ).json()["id"]
    hp1 = client.post(
        f"/api/v1/crop-cycles/{c3_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": "2026-03-10",
            "season_label": "2025-26",
            "is_final_harvest": True,  # ignored/forced False for perennial
            "lots": [{"quantity": "120", "unit_id": kg_id}],
        },
    )
    assert hp1.status_code == 201
    assert hp1.json()["is_final_harvest"] is False
    assert hp1.json()["cycle_status"] == "in_production"

    r_season = client.post(
        f"/api/v1/crop-cycles/{c3_id}/status",
        headers=csrf(client),
        json={"action": "start_season", "season_label": "2026-27"},
    )
    assert r_season.status_code == 200 and r_season.json()["current_season_label"] == "2026-27"

    hp2 = client.post(
        f"/api/v1/crop-cycles/{c3_id}/harvest-events",
        headers=csrf(client),
        json={
            "harvest_date": str(date.today()),
            "season_label": "2026-27",
            "lots": [{"quantity": "150", "unit_id": kg_id}],
        },
    )
    assert hp2.status_code == 201 and hp2.json()["cycle_status"] == "in_production"

    r_retire = client.post(
        f"/api/v1/crop-cycles/{c3_id}/status",
        headers=csrf(client),
        json={"action": "retire"},
    )
    assert r_retire.status_code == 200 and r_retire.json()["status"] == "retired"


def test_media_exif_strip_progress_tasks_and_dashboard(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    state_id, dist_id, acre_id, _, _, _, paddy_id = _ref_ids(db)
    register_farmer(client, phone="9876500004")
    _, plot_id = _create_farm_and_plot(client, state_id, dist_id, acre_id)

    # Upload a minimal JPEG containing an APP1 (EXIF) segment and verify EXIF is stripped on complete
    jpeg_with_exif = b"\xff\xd8\xff\xe1\x00\x0aExif\x00\x00\x00\x00\xff\xda\x00\x02\xff\xd9"
    u_req = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={"purpose": "crop_photo", "content_type": "image/jpeg", "size_bytes": len(jpeg_with_exif)},
    )
    assert u_req.status_code == 201
    media_id = u_req.json()["media_id"]
    assert (
        client.put(
            f"/api/v1/media/{media_id}/upload", headers=csrf(client), content=jpeg_with_exif
        ).status_code
        == 200
    )
    comp = client.post(f"/api/v1/media/{media_id}/complete", headers=csrf(client))
    assert comp.status_code == 200 and comp.json()["exif_stripped"] is True
    content = client.get(f"/api/v1/media/{media_id}/content").content
    assert b"Exif" not in content

    cycle_id = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": paddy_id,
            "sowing_date": str(date.today() - timedelta(days=20)),
            "cultivated_area": "1.0",
            "area_unit_id": acre_id,
        },
    ).json()["id"]

    upd = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={
            "stage": "vegetative",
            "notes": "Healthy tillering",
            "observations": [{"key": "height", "value": 25, "unit": "cm"}],
            "photo_media_ids": [media_id],
        },
    )
    assert upd.status_code == 201

    # Overdue task check
    t_over = client.post(
        "/api/v1/tasks",
        headers=csrf(client),
        json={
            "crop_cycle_id": cycle_id,
            "title": "Apply first top dressing",
            "due_date": str(date.today() - timedelta(days=2)),
        },
    )
    assert t_over.status_code == 201 and t_over.json()["is_overdue"] is True

    dash = client.get("/api/v1/dashboard/farmer")
    assert dash.status_code == 200
    assert dash.json()["active_cycles_count"] == 1
    assert dash.json()["overdue_tasks_count"] == 1


def test_onion_harvest_window_suggestion_and_estimate_isolation(client: TestClient, db: Session) -> None:
    from app.modules.identity.models import AppUser, BuyerProfile

    mh = db.scalar(select(State).where(State.code == "MH"))
    assert mh is not None
    akola = db.scalar(select(District).where(District.state_id == mh.id, District.name == "Akola"))
    other_dist = db.scalar(select(District).where(District.state_id == mh.id, District.name != "Akola"))
    onion = db.scalar(select(Crop).where(Crop.name == "Onion"))
    acre = db.scalar(select(Unit).where(Unit.code == "ACRE"))
    kg = db.scalar(select(Unit).where(Unit.code == "KG"))
    assert akola and other_dist and onion and acre and kg

    register_farmer(client, phone="9876500091")
    _, akola_plot = _create_farm_and_plot(client, mh.id, akola.id, acre.id)
    _, other_plot = _create_farm_and_plot(client, mh.id, other_dist.id, acre.id)

    # Create onion cycle in Akola kharif with sowing_date=2026-07-01 but no transplanting_date
    cycle = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": akola_plot,
            "crop_id": onion.id,
            "variety_text": "Bhima Shubhra",
            "season": "kharif",
            "sowing_date": "2026-07-01",
            "cultivated_area": "1.0",
            "area_unit_id": acre.id,
        },
    ).json()
    cycle_id = cycle["id"]

    # Absent transplanting date -> no suggestion (sowing_date never substitutes)
    detail = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
    assert detail["harvest_suggestion"]["available"] is False

    # Future transplanting date -> 422
    future = client.patch(
        f"/api/v1/crop-cycles/{cycle_id}",
        headers=csrf(client),
        json={"transplanting_date": str(date.today() + timedelta(days=2))},
    )
    assert future.status_code == 422

    # Valid transplanting date 2026-07-01 -> 2026-10-19 to 2026-10-24 with ICAR source
    ok_patch = client.patch(
        f"/api/v1/crop-cycles/{cycle_id}",
        headers=csrf(client),
        json={"transplanting_date": "2026-07-01"},
    )
    assert ok_patch.status_code == 200
    detail = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
    sug = detail["harvest_suggestion"]
    assert sug["available"] is True
    assert sug["window_start"] == "2026-10-19"
    assert sug["window_end"] == "2026-10-24"
    assert sug["transplanting_date"] == "2026-07-01"
    assert sug["source_url"] == "https://www.icar.gov.in/en/node/2135"
    assert detail["current_estimate"] is None  # suggestion does not auto-save

    # Different farmer cannot view or edit suggestion inputs or estimate
    other_farmer = TestClient(client.app, base_url="http://testserver")
    register_farmer(other_farmer, phone="9876500092")
    assert other_farmer.get(f"/api/v1/crop-cycles/{cycle_id}").status_code == 404
    assert (
        other_farmer.patch(
            f"/api/v1/crop-cycles/{cycle_id}",
            headers=csrf(other_farmer),
            json={"variety_text": "Other"},
        ).status_code
        == 404
    )
    assert (
        other_farmer.post(
            f"/api/v1/crop-cycles/{cycle_id}/harvest-estimates",
            headers=csrf(other_farmer),
            json={"window_start": "2026-10-20", "window_end": "2026-10-25"},
        ).status_code
        == 404
    )

    # Farmer saves edited estimate, publishes availability, and accepts an order
    est = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/harvest-estimates",
        headers=csrf(client),
        json={"window_start": "2026-10-20", "window_end": "2026-10-26", "used_suggestion": True},
    )
    assert est.status_code == 201
    avail = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/availability",
        headers=csrf(client),
        json={
            "expected_from": "2026-10-20",
            "expected_to": "2026-10-26",
            "quantity_estimate": "500",
            "quantity_unit_id": kg.id,
            "publish": True,
        },
    )
    assert avail.status_code == 201
    avail_id = avail.json()["id"]

    buyer = TestClient(client.app, base_url="http://testserver")
    register_buyer(buyer, email="onion-buyer@example.com")
    u = db.scalar(select(AppUser).where(AppUser.email == "onion-buyer@example.com"))
    assert u is not None
    bp = db.scalar(select(BuyerProfile).where(BuyerProfile.user_id == u.id))
    assert bp is not None
    bp.verification_status = "verified"
    db.commit()

    offer_id = buyer.post(
        "/api/v1/offers",
        headers=csrf(buyer),
        json={
            "availability_id": avail_id,
            "crop_id": onion.id,
            "quantity": "300",
            "unit_id": kg.id,
            "price_per_unit": "22",
            "price_unit_id": kg.id,
            "delivery_from": "2026-10-21",
            "delivery_to": "2026-10-26",
        },
    ).json()["id"]
    order_id = client.post(f"/api/v1/offers/{offer_id}/accept", headers=csrf(client)).json()["id"]

    # Changing transplanting_date refreshes suggestion but leaves saved estimate, availability,
    # and order untouched.
    assert (
        client.patch(
            f"/api/v1/crop-cycles/{cycle_id}",
            headers=csrf(client),
            json={"transplanting_date": "2026-07-05"},
        ).status_code
        == 200
    )
    reloaded = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
    assert reloaded["harvest_suggestion"]["window_start"] == "2026-10-23"
    assert reloaded["current_estimate"]["window_start"] == "2026-10-20"
    assert reloaded["current_estimate"]["window_end"] == "2026-10-26"
    mine_avail = next(a for a in client.get("/api/v1/availability/mine").json() if a["id"] == avail_id)
    assert mine_avail["expected_from"] == "2026-10-20"
    assert mine_avail["expected_to"] == "2026-10-26"
    order = client.get(f"/api/v1/orders/{order_id}").json()
    assert order["delivery_from"] == "2026-10-21"
    assert order["delivery_to"] == "2026-10-26"

    # Unknown variety, wrong season, and wrong district produce no suggestion and allow manual estimate
    for patch in (
        {"variety_text": "Bhima Super"},
        {"variety_text": "Bhima Shubhra", "season": "rabi"},
    ):
        client.patch(f"/api/v1/crop-cycles/{cycle_id}", headers=csrf(client), json=patch)
        res = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
        assert res["harvest_suggestion"]["available"] is False

    wrong_dist_cycle = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": other_plot,
            "crop_id": onion.id,
            "variety_text": "Bhima Shubhra",
            "season": "kharif",
            "sowing_date": "2026-06-15",
            "transplanting_date": "2026-07-01",
            "cultivated_area": "1.0",
            "area_unit_id": acre.id,
        },
    ).json()["id"]
    res_other = client.get(f"/api/v1/crop-cycles/{wrong_dist_cycle}").json()
    assert res_other["harvest_suggestion"]["available"] is False
    manual = client.post(
        f"/api/v1/crop-cycles/{wrong_dist_cycle}/harvest-estimates",
        headers=csrf(client),
        json={"window_start": "2026-11-01", "window_end": "2026-11-07"},
    )
    assert manual.status_code == 201


def test_estimate_preserves_quantities_and_catalogue_variety_lifecycle(
    client: TestClient, db: Session
) -> None:
    from app.modules.reference.models import CropVariety

    mh = db.scalar(select(State).where(State.code == "MH"))
    assert mh is not None
    akola = db.scalar(select(District).where(District.state_id == mh.id, District.name == "Akola"))
    onion = db.scalar(select(Crop).where(Crop.name == "Onion"))
    acre = db.scalar(select(Unit).where(Unit.code == "ACRE"))
    kg = db.scalar(select(Unit).where(Unit.code == "KG"))
    assert akola and onion and acre and kg

    cat_variety = CropVariety(
        crop_id=onion.id,
        name="Bhima Shubhra",
        duration_min_days=110,
        duration_max_days=115,
        duration_source="https://www.icar.gov.in/en/node/2135",
    )
    db.add(cat_variety)
    db.commit()
    db.refresh(cat_variety)

    register_farmer(client, phone="9876500093")
    _, akola_plot = _create_farm_and_plot(client, mh.id, akola.id, acre.id)

    cycle = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": akola_plot,
            "crop_id": onion.id,
            "variety_id": cat_variety.id,
            "season": "kharif",
            "sowing_date": "2026-06-10",
            "cultivated_area": "1.0",
            "area_unit_id": acre.id,
        },
    ).json()
    cycle_id = cycle["id"]
    assert cycle["variety_name"] == "Bhima Shubhra"

    # Save an estimate with quantity range and unit
    est1 = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/harvest-estimates",
        headers=csrf(client),
        json={
            "window_start": "2026-10-15",
            "window_end": "2026-10-25",
            "quantity_low": "400",
            "quantity_high": "550",
            "unit_id": kg.id,
        },
    )
    assert est1.status_code == 201

    # Update only harvest-window dates -> quantity range and unit are preserved
    est2 = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/harvest-estimates",
        headers=csrf(client),
        json={
            "window_start": "2026-10-19",
            "window_end": "2026-10-24",
            "used_suggestion": True,
        },
    )
    assert est2.status_code == 201
    saved = est2.json()
    assert Decimal(saved["quantity_low"]) == Decimal("400")
    assert Decimal(saved["quantity_high"]) == Decimal("550")
    assert saved["unit_id"] == kg.id

    # Save unrelated transplanting_date -> preserves existing catalogue variety and enables suggestion
    patched = client.patch(
        f"/api/v1/crop-cycles/{cycle_id}",
        headers=csrf(client),
        json={"transplanting_date": "2026-07-01"},
    )
    assert patched.status_code == 200
    assert patched.json()["variety_id"] == cat_variety.id
    assert patched.json()["variety_name"] == "Bhima Shubhra"
    detail = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
    assert detail["harvest_suggestion"]["available"] is True
    assert detail["harvest_suggestion"]["window_start"] == "2026-10-19"

    # Explicit variety change overrides catalogue variety and updates the next suggestion
    changed = client.patch(
        f"/api/v1/crop-cycles/{cycle_id}",
        headers=csrf(client),
        json={"variety_text": "Bhima Super"},
    )
    assert changed.status_code == 200
    assert changed.json()["variety_id"] is None
    assert changed.json()["variety_name"] == "Bhima Super"
    detail2 = client.get(f"/api/v1/crop-cycles/{cycle_id}").json()
    assert detail2["harvest_suggestion"]["available"] is False


def test_progress_update_rejects_other_farmer_wrong_purpose_and_unfinished_photo(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    state_id, dist_id, acre_id, _, _, _, paddy_id = _ref_ids(db)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    )

    # Farmer B uploads and completes a crop_photo
    register_farmer(client, phone="9876500091")
    other_req = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={"purpose": "crop_photo", "content_type": "image/png", "size_bytes": len(png_bytes)},
    )
    assert other_req.status_code == 201
    other_media_id = other_req.json()["media_id"]
    up_other = client.put(
        f"/api/v1/media/{other_media_id}/upload", headers=csrf(client), content=png_bytes
    )
    assert up_other.status_code == 200
    assert client.post(f"/api/v1/media/{other_media_id}/complete", headers=csrf(client)).status_code == 200
    client.post("/api/v1/auth/logout", headers=csrf(client))

    # Farmer A sets up a crop cycle
    register_farmer(client, phone="9876500092")
    _, plot_id = _create_farm_and_plot(client, state_id, dist_id, acre_id)
    cycle_id = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot_id,
            "crop_id": paddy_id,
            "sowing_date": str(date.today() - timedelta(days=15)),
            "cultivated_area": "1.0",
            "area_unit_id": acre_id,
        },
    ).json()["id"]

    # Farmer A uploads a verification_doc (wrong purpose) and an unfinished crop_photo
    doc_id = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={"purpose": "verification_doc", "content_type": "image/png", "size_bytes": len(png_bytes)},
    ).json()["media_id"]
    assert (
        client.put(f"/api/v1/media/{doc_id}/upload", headers=csrf(client), content=png_bytes).status_code
        == 200
    )
    assert client.post(f"/api/v1/media/{doc_id}/complete", headers=csrf(client)).status_code == 200

    unfinished_id = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={"purpose": "crop_photo", "content_type": "image/png", "size_bytes": len(png_bytes)},
    ).json()["media_id"]
    up_unfinished = client.put(
        f"/api/v1/media/{unfinished_id}/upload", headers=csrf(client), content=png_bytes
    )
    assert up_unfinished.status_code == 200

    # Rejects another farmer's photo
    r_other = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={"stage": "vegetative", "notes": "Other farmer photo", "photo_media_ids": [other_media_id]},
    )
    assert r_other.status_code == 422
    assert r_other.json()["error"]["code"] == "invalid_media"

    # Rejects wrong media purpose
    r_purpose = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={"stage": "vegetative", "notes": "Wrong purpose", "photo_media_ids": [doc_id]},
    )
    assert r_purpose.status_code == 422
    assert r_purpose.json()["error"]["code"] == "invalid_media_purpose"

    # Rejects unfinished upload
    r_unfinished = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={"stage": "vegetative", "notes": "Not completed", "photo_media_ids": [unfinished_id]},
    )
    assert r_unfinished.status_code == 422
    assert r_unfinished.json()["error"]["code"] == "incomplete_media_upload"

    # Text-only update works
    r_text = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={"stage": "vegetative", "notes": "Text only check"},
    )
    assert r_text.status_code == 201
    assert r_text.json()["photo_media_ids"] == []

    # Completing the photo allows saving it with the update
    assert client.post(f"/api/v1/media/{unfinished_id}/complete", headers=csrf(client)).status_code == 200
    r_photo = client.post(
        f"/api/v1/crop-cycles/{cycle_id}/updates",
        headers=csrf(client),
        json={"stage": "flowering", "notes": "First flowers", "photo_media_ids": [unfinished_id]},
    )
    assert r_photo.status_code == 201
    assert r_photo.json()["photo_media_ids"] == [unfinished_id]
