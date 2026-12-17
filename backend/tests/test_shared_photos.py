from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.identity.models import BuyerProfile
from tests.helpers import csrf, register_buyer, register_farmer
from tests.test_farms_and_crops import _create_farm_and_plot, _ref_ids


def test_explicit_photo_selection_and_revocation(
    client: TestClient, db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    state, district, acre, kg, _, _, crop = _ref_ids(db)
    register_farmer(client, phone="9876500081")
    _, plot = _create_farm_and_plot(client, state, district, acre)
    cycle = client.post(
        "/api/v1/crop-cycles",
        headers=csrf(client),
        json={
            "plot_id": plot,
            "crop_id": crop,
            "sowing_date": str(date.today()),
            "cultivated_area": "1",
            "area_unit_id": acre,
        },
    ).json()["id"]
    photos = []
    for _ in range(2):
        media = client.post(
            "/api/v1/media/upload-url",
            headers=csrf(client),
            json={
                "purpose": "crop_photo",
                "content_type": "image/png",
                "size_bytes": 8,
            },
        ).json()["media_id"]
        client.put(f"/api/v1/media/{media}/upload", headers=csrf(client), content=b"\x89PNG\r\n\x1a\n")
        assert client.post(f"/api/v1/media/{media}/complete", headers=csrf(client)).status_code == 200
        assert (
            client.post(
                f"/api/v1/crop-cycles/{cycle}/updates",
                headers=csrf(client),
                json={
                    "stage": "vegetative",
                    "notes": "Private farmer note",
                    "photo_media_ids": [media],
                },
            ).status_code
            == 201
        )
        photos.append(media)
    assert len(client.get(f"/api/v1/crop-cycles/{cycle}/shareable-photos").json()) == 2
    response = client.post(
        f"/api/v1/crop-cycles/{cycle}/availability",
        headers=csrf(client),
        json={
            "expected_from": str(date.today()),
            "expected_to": str(date.today()),
            "quantity_estimate": 100,
            "quantity_unit_id": kg,
            "publish": True,
            "show_photos": True,
            "shared_photo_ids": [photos[0]],
        },
    )
    assert response.status_code == 201, response.text
    listing = response.json()["id"]
    endpoint = f"/api/v1/availability/{listing}"
    content = f"/api/v1/media/{photos[0]}/content"
    buyer = TestClient(client.app, base_url="http://testserver")
    register_buyer(buyer, email="photos@example.com")
    assert buyer.get(endpoint + "/photos").status_code == 403
    assert buyer.get(content).status_code == 404
    profile = db.scalar(select(BuyerProfile))
    assert profile is not None
    profile.verification_status = "verified"
    db.commit()
    gallery = buyer.get(endpoint + "/photos")
    assert gallery.status_code == 200
    assert [p["id"] for p in gallery.json()] == photos[:1]
    assert set(gallery.json()[0]) == {"id", "uploaded_at"}
    assert buyer.get(content).status_code == 200
    assert buyer.get(content).headers["cache-control"] == "private, no-store"
    assert buyer.get(f"/api/v1/media/{photos[1]}/content").status_code == 404
    assert buyer.get(f"/api/v1/crop-cycles/{cycle}/shareable-photos").status_code == 403
    assert client.patch(endpoint, headers=csrf(client), json={"show_photos": False}).status_code == 200
    assert buyer.get(endpoint + "/photos").json() == []
    assert buyer.get(content).status_code == 404
    assert client.get(content).status_code == 200
    assert (
        client.patch(
            endpoint, headers=csrf(client), json={"show_photos": True, "status": "paused"}
        ).status_code
        == 200
    )
    assert buyer.get(content).status_code == 404
    assert buyer.get(endpoint + "/photos").status_code == 404
    # A completed but unattached upload cannot be shared as evidence for this crop.
    unattached = client.post(
        "/api/v1/media/upload-url",
        headers=csrf(client),
        json={
            "purpose": "crop_photo",
            "content_type": "image/png",
            "size_bytes": 8,
        },
    ).json()["media_id"]
    client.put(f"/api/v1/media/{unattached}/upload", headers=csrf(client), content=b"\x89PNG\r\n\x1a\n")
    client.post(f"/api/v1/media/{unattached}/complete", headers=csrf(client))
    assert (
        client.patch(endpoint, headers=csrf(client), json={"shared_photo_ids": [unattached]}).status_code
        == 422
    )
