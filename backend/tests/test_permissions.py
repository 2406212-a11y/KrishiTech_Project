"""Permission matrix (ARCHITECTURE.md §5) for the routes that exist in Phase 2."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.identity.deps import AuthContext, ensure_owner, require_role, require_verified_buyer
from app.modules.platform.models import AuditLog
from tests.helpers import csrf, login, make_admin, register_buyer, register_farmer


def _probe_router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/_probe")

    @r.post("/verified-buyer")
    def verified(_: AuthContext = Depends(require_verified_buyer)) -> dict[str, bool]:
        return {"ok": True}

    @r.get("/owned/{owner_id}")
    def owned(
        owner_id: uuid.UUID, ctx: AuthContext = Depends(require_role("farmer", "buyer", "admin"))
    ) -> dict:
        ensure_owner(owner_id, ctx)
        return {"ok": True}

    return r


@pytest.fixture
def app_client() -> Iterator[TestClient]:
    from app.main import create_app

    app = create_app()
    app.include_router(_probe_router())
    with TestClient(app) as c:
        yield c


@pytest.fixture
def actors(app_client: TestClient, db: Session) -> dict[str, TestClient]:
    make_admin(db)
    app = app_client.app
    farmer, buyer, verified, admin = (TestClient(app) for _ in range(4))
    register_farmer(farmer)
    register_buyer(buyer, email="unverified@example.com")
    register_buyer(verified, email="verified@example.com")
    db.execute(
        text(
            "update buyer_profile bp set verification_status = 'verified' from app_user u "
            "where u.id = bp.user_id and u.email = 'verified@example.com'"
        )
    )
    db.commit()
    login(admin, "admin@krishitech.example")
    return {"anon": TestClient(app), "farmer": farmer, "buyer": buyer, "verified": verified, "admin": admin}


# (method, path, expected status per actor). "ok" = 2xx.
MATRIX = [
    ("GET", "/api/v1/auth/me", {"anon": 401, "farmer": "ok", "buyer": "ok", "verified": "ok", "admin": "ok"}),
    (
        "GET",
        "/api/v1/me/profile",
        {"anon": 401, "farmer": "ok", "buyer": "ok", "verified": "ok", "admin": 403},
    ),
    (
        "GET",
        "/api/v1/ref/crops",
        {"anon": 401, "farmer": "ok", "buyer": "ok", "verified": "ok", "admin": "ok"},
    ),
    (
        "GET",
        "/api/v1/ref/public/states",
        {"anon": "ok", "farmer": "ok", "buyer": "ok", "verified": "ok", "admin": "ok"},
    ),
    (
        "GET",
        "/api/v1/admin/users",
        {"anon": 401, "farmer": 403, "buyer": 403, "verified": 403, "admin": "ok"},
    ),
    (
        "GET",
        "/api/v1/admin/invites",
        {"anon": 401, "farmer": 403, "buyer": 403, "verified": 403, "admin": "ok"},
    ),
    (
        "POST",
        "/api/v1/_probe/verified-buyer",
        {"anon": 401, "farmer": 403, "buyer": 403, "verified": "ok", "admin": 403},
    ),
]


@pytest.mark.parametrize(("method", "path", "expected"), MATRIX, ids=[m[1] for m in MATRIX])
def test_permission_matrix(actors: dict[str, TestClient], method: str, path: str, expected: dict) -> None:
    for actor, want in expected.items():
        c = actors[actor]
        r = c.request(method, path, headers=csrf(c))
        if want == "ok":
            assert 200 <= r.status_code < 300, (actor, path, r.status_code, r.text)
        else:
            assert r.status_code == want, (actor, path, r.status_code, r.text)


def test_unverified_buyer_error_code(actors: dict[str, TestClient]) -> None:
    c = actors["buyer"]
    r = c.post("/api/v1/_probe/verified-buyer", headers=csrf(c))
    assert r.json()["error"]["code"] == "buyer_not_verified"


def test_ownership_helper_hides_other_users_records(actors: dict[str, TestClient]) -> None:
    farmer, buyer, admin = actors["farmer"], actors["buyer"], actors["admin"]
    farmer_id = farmer.get("/api/v1/auth/me").json()["id"]
    assert farmer.get(f"/api/v1/_probe/owned/{farmer_id}").status_code == 200
    assert buyer.get(f"/api/v1/_probe/owned/{farmer_id}").status_code == 404  # not 403: no existence leak
    assert admin.get(f"/api/v1/_probe/owned/{farmer_id}").status_code == 200  # admin can read


def test_admin_crop_lifecycle_is_configurable(actors: dict[str, TestClient], db: Session) -> None:
    admin, farmer = actors["admin"], actors["farmer"]
    banana = next(c for c in admin.get("/api/v1/ref/crops").json() if c["name"] == "Banana")
    assert banana["default_lifecycle_type"] == "perennial"

    r = farmer.patch(
        f"/api/v1/admin/crops/{banana['id']}",
        headers=csrf(farmer),
        json={"default_lifecycle_type": "annual_single_harvest"},
    )
    assert r.status_code == 403

    r = admin.patch(
        f"/api/v1/admin/crops/{banana['id']}",
        headers=csrf(admin),
        json={"default_lifecycle_type": "annual_multi_harvest"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "lifecycle_default_not_allowed"

    r = admin.patch(
        f"/api/v1/admin/crops/{banana['id']}",
        headers=csrf(admin),
        json={
            "allowed_lifecycle_types": ["perennial", "annual_single_harvest", "annual_multi_harvest"],
            "default_lifecycle_type": "annual_single_harvest",
            "lifecycle_note": "Most members grow a single plant crop without ratoon.",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["default_lifecycle_type"] == "annual_single_harvest"
    assert db.scalar(select(AuditLog.action).where(AuditLog.entity_type == "crop")) == "crop.update"
    # restore for other tests (reference tables are not cleaned between tests)
    admin.patch(
        f"/api/v1/admin/crops/{banana['id']}",
        headers=csrf(admin),
        json={
            "allowed_lifecycle_types": ["perennial", "annual_single_harvest"],
            "default_lifecycle_type": "perennial",
            "lifecycle_note": banana["lifecycle_note"],
        },
    )


def test_admin_cannot_change_own_status(actors: dict[str, TestClient]) -> None:
    admin = actors["admin"]
    me = admin.get("/api/v1/auth/me").json()["id"]
    r = admin.patch(f"/api/v1/admin/users/{me}", headers=csrf(admin), json={"status": "suspended"})
    assert r.status_code == 403


def test_admin_user_list_filters(actors: dict[str, TestClient]) -> None:
    admin = actors["admin"]
    page = admin.get("/api/v1/admin/users", params={"role": "buyer"}).json()
    assert page["total"] == 2 and {u["buyer_verification_status"] for u in page["items"]} == {
        "unsubmitted",
        "verified",
    }
    assert admin.get("/api/v1/admin/users", params={"q": "mandovi"}).json()["total"] == 2
    assert admin.get("/api/v1/admin/users", params={"role": "superuser"}).status_code == 422


def test_public_districts_only_for_active_states(app_client: TestClient, db: Session) -> None:
    goa = db.execute(text("select id from state where code = 'GA'")).scalar_one()
    kerala = db.execute(text("select id from state where code = 'KL'")).scalar_one()
    names = [d["name"] for d in app_client.get("/api/v1/ref/public/districts", params={"state": goa}).json()]
    assert names == ["North Goa", "South Goa"]
    assert app_client.get("/api/v1/ref/public/districts", params={"state": kerala}).json() == []
