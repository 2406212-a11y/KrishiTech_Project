from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import AppUser, BuyerProfile
from app.modules.reference.models import Crop, District, State, Unit
from tests.helpers import csrf, register_buyer, register_farmer


def _wa_payload(wa_id: str, msg_id: str, body: str) -> dict[str, object]:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {"id": msg_id, "from": wa_id, "type": "text", "text": {"body": body}}
                            ]
                        }
                    }
                ]
            }
        ]
    }


def test_whatsapp_linking_web_sync_and_tts(client: TestClient, db: Session) -> None:
    # 1. Public webhook is disabled in mock mode; simulator requires auth
    v = client.get("/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.challenge=123456")
    assert v.status_code == 404
    assert (
        client.post(
            "/api/v1/webhooks/whatsapp", json=_wa_payload("919876544001", "wamid.1", "STATUS")
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/whatsapp/mock/webhook", json=_wa_payload("919876544001", "wamid.1", "STATUS")
        ).status_code
        == 401
    )

    # 2. Farmer registers, creates farm/plot/cycle, generates link code
    goa = db.scalar(select(State).where(State.code == "GA"))
    assert goa is not None
    dist = db.scalar(select(District).where(District.state_id == goa.id))
    acre = db.scalar(select(Unit).where(Unit.code == "ACRE"))
    kg = db.scalar(select(Unit).where(Unit.code == "KG"))
    tomato = db.scalar(select(Crop).where(Crop.name == "Tomato"))
    assert dist and acre and kg and tomato

    farmer = TestClient(client.app, base_url="http://testserver")
    register_farmer(farmer, phone="9876544001")

    # Unverified number gets no data via authenticated mock simulator
    unv = farmer.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer),
        json=_wa_payload("919876544001", "wamid.1", "STATUS"),
    )
    assert unv.status_code == 200 and unv.json()["status"] == "unverified"
    farm_id = farmer.post(
        "/api/v1/farms",
        headers=csrf(farmer),
        json={"name": "WA Farm", "state_id": goa.id, "district_id": dist.id},
    ).json()["id"]
    plot_id = farmer.post(
        f"/api/v1/farms/{farm_id}/plots",
        headers=csrf(farmer),
        json={"name": "Plot WA", "area": "1.0", "area_unit_id": acre.id},
    ).json()["id"]
    cycle_id = farmer.post(
        "/api/v1/crop-cycles",
        headers=csrf(farmer),
        json={
            "plot_id": plot_id,
            "crop_id": tomato.id,
            "sowing_date": str(date.today() - timedelta(days=25)),
            "cultivated_area": "1.0",
            "area_unit_id": acre.id,
        },
    ).json()["id"]

    code = farmer.post("/api/v1/whatsapp/link-code", headers=csrf(farmer)).json()["code"]
    lk = farmer.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer),
        json=_wa_payload("919876544001", "wamid.2", code),
    )
    assert lk.status_code == 200 and lk.json()["status"] == "linked"
    assert farmer.get("/api/v1/whatsapp/status").json()["linked"] is True

    # 4. Duplicate webhook ignored
    dup = farmer.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer),
        json=_wa_payload("919876544001", "wamid.2", code),
    )
    assert dup.status_code == 200 and dup.json()["status"] == "duplicate_ignored"

    # 5. Farmer submits progress update on WhatsApp -> visible on web
    upd = farmer.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer),
        json=_wa_payload("919876544001", "wamid.3", "UPDATE flowering Healthy buds"),
    )
    assert upd.status_code == 200 and upd.json()["status"] == "processed"
    web_updates = farmer.get(f"/api/v1/crop-cycles/{cycle_id}/updates").json()
    assert len(web_updates) == 1
    assert web_updates[0]["stage"] == "flowering"
    assert web_updates[0]["source_channel"] == "whatsapp"

    # 6. Offer on web -> WhatsApp ACCEPT OFFER -> creates order visible on web
    buyer = TestClient(client.app, base_url="http://testserver")
    register_buyer(buyer, email="wa-buyer@example.com")
    bu = db.scalar(select(AppUser).where(AppUser.email == "wa-buyer@example.com"))
    assert bu is not None
    bp = db.scalar(select(BuyerProfile).where(BuyerProfile.user_id == bu.id))
    assert bp is not None
    bp.verification_status = "verified"
    db.commit()

    f_id = farmer.get("/api/v1/auth/me").json()["id"]
    off = buyer.post(
        "/api/v1/offers",
        headers=csrf(buyer),
        json={
            "farmer_id": f_id,
            "crop_id": tomato.id,
            "crop_cycle_id": cycle_id,
            "quantity": "100",
            "unit_id": kg.id,
            "price_per_unit": "30",
            "price_unit_id": kg.id,
            "delivery_from": str(date.today() + timedelta(days=5)),
            "delivery_to": str(date.today() + timedelta(days=10)),
        },
    )
    assert off.status_code == 201

    acc = farmer.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer),
        json=_wa_payload("919876544001", "wamid.4", "ACCEPT OFFER"),
    )
    assert acc.status_code == 200 and "confirmed" in acc.json()["reply"].lower()
    orders = farmer.get("/api/v1/orders").json()
    assert len(orders) == 1 and orders[0]["status"] == "confirmed"

    # 7. TTS endpoint
    tts_res = farmer.post("/api/v1/tts", headers=csrf(farmer), json={"text": "Namaskar", "language": "kok"})
    assert tts_res.status_code == 200 and tts_res.json()["mode"] == "browser_speech_api"
