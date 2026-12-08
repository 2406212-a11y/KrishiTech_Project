from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

PASSWORD = "Mango-Harvest-2027"


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("kt_csrf") or ""}


def register_farmer(client: TestClient, phone: str = "9876543210", **extra: Any) -> dict[str, Any]:
    body = {"full_name": "Niraj Naik", "phone": phone, "password": PASSWORD, **extra}
    r = client.post("/api/v1/auth/register/farmer", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def register_buyer(client: TestClient, email: str = "buyer@mandovi.example", **extra: Any) -> dict[str, Any]:
    body = {
        "full_name": "Ana D'Souza",
        "email": email,
        "password": PASSWORD,
        "business_name": "Mandovi Fresh Foods",
        "business_type": "retailer",
        **extra,
    }
    r = client.post("/api/v1/auth/register/buyer", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def make_admin(db: Session, email: str = "admin@krishitech.example") -> None:
    from app.modules.identity.service import create_admin

    create_admin(db, email=email, full_name="Admin One", password=PASSWORD)


def login(client: TestClient, identifier: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
