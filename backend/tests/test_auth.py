"""Authentication tests (Phase 2 exit tests: register farmer and buyer, login/logout, resets)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.identity.models import AppUser, PasswordResetToken, UserSession
from app.modules.platform.models import AuditLog
from tests.helpers import PASSWORD, csrf, login, make_admin, register_buyer, register_farmer


def test_register_farmer_creates_session_and_profile(client: TestClient, db: Session) -> None:
    me = register_farmer(client, phone="98765 43210", district_id=None, village="Assonora")
    assert me["role"] == "farmer"
    assert me["phone"] == "+919876543210"
    assert me["farmer"]["village"] == "Assonora"
    assert client.cookies.get("kt_session") and client.cookies.get("kt_csrf")
    assert client.get("/api/v1/auth/me").json()["id"] == me["id"]
    assert db.scalar(select(AuditLog.action).where(AuditLog.entity_id == me["id"])) == "user.register"


def test_session_cookie_flags(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/register/farmer",
        json={"full_name": "Niraj Naik", "phone": "9876543211", "password": PASSWORD},
    )
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("kt_session="))
    csrf_cookie = next(c for c in cookies if c.startswith("kt_csrf="))
    assert "HttpOnly" in session and "samesite=lax" in session.lower() and "Path=/" in session
    assert "HttpOnly" not in csrf_cookie


def test_session_token_is_stored_hashed(client: TestClient, db: Session) -> None:
    register_farmer(client)
    token = client.cookies.get("kt_session")
    stored = db.scalar(select(UserSession.token_hash))
    assert token and stored and token.encode() not in stored and len(stored) == 32


def test_register_buyer_starts_unverified(client: TestClient) -> None:
    me = register_buyer(client, gstin="30aabcm1234a1z5")
    assert me["role"] == "buyer"
    assert me["buyer"]["verification_status"] == "unsubmitted"
    assert me["buyer"]["can_contact_farmers"] is False
    assert me["buyer"]["gstin"] == "30AABCM1234A1Z5"


def test_public_registration_rejects_role_field(client: TestClient, db: Session) -> None:
    body = {"full_name": "Sneaky", "phone": "9876500000", "password": PASSWORD, "role": "admin"}
    r = client.post("/api/v1/auth/register/farmer", json=body)
    assert r.status_code == 422
    body = {
        "full_name": "Sneaky",
        "email": "s@example.com",
        "password": PASSWORD,
        "business_name": "X Co",
        "role": "admin",
    }
    assert client.post("/api/v1/auth/register/buyer", json=body).status_code == 422
    assert db.scalar(select(AppUser.id).where(AppUser.role == "admin")) is None


def test_no_public_route_creates_admins(client: TestClient) -> None:
    from app.main import create_app

    paths = {getattr(r, "path", "") for r in create_app().routes}
    assert not any("register/admin" in p for p in paths)
    assert client.post("/api/v1/auth/register/admin", json={}).status_code in (404, 405)


def test_duplicate_phone_and_email(client: TestClient) -> None:
    register_farmer(client)
    client.cookies.clear()
    r = client.post(
        "/api/v1/auth/register/farmer",
        json={"full_name": "Other", "phone": "+91 98765 43210", "password": PASSWORD},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "phone_taken"
    register_buyer(client, email="b@example.com")
    client.cookies.clear()
    r = client.post(
        "/api/v1/auth/register/buyer",
        json={"full_name": "Other", "email": "B@Example.com", "password": PASSWORD, "business_name": "Y Co"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


def test_password_policy(client: TestClient) -> None:
    for pw, needle in [("short", "at least 8"), ("password123", "too common"), ("9876543210abc", "phone")]:
        r = client.post(
            "/api/v1/auth/register/farmer", json={"full_name": "Niraj", "phone": "9876543210", "password": pw}
        )
        assert r.status_code == 422, pw
        assert needle in r.json()["error"]["message"].lower(), r.json()


def test_invalid_phone_and_district(client: TestClient, db: Session) -> None:
    r = client.post(
        "/api/v1/auth/register/farmer", json={"full_name": "N", "phone": "12", "password": PASSWORD}
    )
    assert r.status_code == 422
    goa = db.execute(text("select id from state where code='GA'")).scalar_one()
    belagavi = db.execute(text("select id from district where name='Belagavi'")).scalar_one()
    r = client.post(
        "/api/v1/auth/register/farmer",
        json={
            "full_name": "Niraj Naik",
            "phone": "9876543210",
            "password": PASSWORD,
            "state_id": goa,
            "district_id": belagavi,
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_district"


def test_district_sets_state(client: TestClient, db: Session) -> None:
    north_goa = db.execute(text("select id, state_id from district where name='North Goa'")).one()
    me = register_farmer(client, district_id=north_goa.id)
    assert me["farmer"]["state_id"] == north_goa.state_id


def test_login_with_phone_or_email_and_logout(client: TestClient) -> None:
    register_farmer(client, email="niraj@example.com")
    client.cookies.clear()
    assert login(client, "+91 98765 43210").status_code == 200
    assert login(client, "NIRAJ@example.com").status_code == 200
    r = client.post("/api/v1/auth/logout", headers=csrf(client))
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_wrong_password_is_generic(client: TestClient) -> None:
    register_farmer(client)
    client.cookies.clear()
    a = login(client, "9876543210", "Wrong-Password-1")
    b = login(client, "9000000000", "Wrong-Password-1")
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


def test_login_rate_limit(client: TestClient) -> None:
    register_farmer(client)
    client.cookies.clear()
    for _ in range(5):
        assert login(client, "9876543210", "Wrong-Password-1").status_code == 401
    r = login(client, "9876543210")  # even the right password is blocked while limited
    assert r.status_code == 429


def test_csrf_required_for_state_changes(client: TestClient) -> None:
    register_farmer(client)
    assert client.post("/api/v1/auth/logout").status_code == 403
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "forged"}).status_code == 403
    assert client.post("/api/v1/auth/logout", headers=csrf(client)).status_code == 204


def test_cross_origin_requests_rejected(client: TestClient) -> None:
    register_farmer(client)
    r = client.post("/api/v1/auth/logout", headers={**csrf(client), "Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
    client.cookies.clear()
    r = client.post(
        "/api/v1/auth/login",
        json={"identifier": "9876543210", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    r = client.post(
        "/api/v1/auth/login",
        json={"identifier": "9876543210", "password": PASSWORD},
        headers={"Origin": "http://localhost:3000"},
    )
    assert r.status_code == 200


def test_expired_and_revoked_sessions(client: TestClient, db: Session) -> None:
    register_farmer(client)
    db.execute(text("update user_session set expires_at = now() - interval '1 minute'"))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login(client, "9876543210").status_code == 200
    db.execute(text("update user_session set revoked_at = now()"))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_sliding_renewal(client: TestClient, db: Session) -> None:
    register_farmer(client)
    db.execute(text("update user_session set expires_at = now() + interval '1 day'"))
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 200
    expires = db.scalar(select(UserSession.expires_at))
    assert expires and expires > datetime.now(UTC) + timedelta(days=6)


def test_change_password_revokes_other_sessions(client: TestClient, db: Session) -> None:
    register_farmer(client)
    other = TestClient(client.app)
    assert login(other, "9876543210").status_code == 200
    r = client.post(
        "/api/v1/auth/password",
        headers=csrf(client),
        json={"current_password": "nope-nope-nope", "new_password": "Cashew-Season-2027"},
    )
    assert r.status_code == 400
    r = client.post(
        "/api/v1/auth/password",
        headers=csrf(client),
        json={"current_password": PASSWORD, "new_password": "Cashew-Season-2027"},
    )
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 200  # current session kept
    assert other.get("/api/v1/auth/me").status_code == 401  # other session revoked
    assert login(other, "9876543210", "Cashew-Season-2027").status_code == 200


def test_sessions_list_and_revoke(client: TestClient) -> None:
    register_farmer(client)
    other = TestClient(client.app)
    login(other, "9876543210")
    sessions = client.get("/api/v1/auth/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    other_id = next(s["id"] for s in sessions if not s["current"])
    assert client.delete(f"/api/v1/auth/sessions/{other_id}", headers=csrf(client)).status_code == 204
    assert other.get("/api/v1/auth/me").status_code == 401


def test_forgot_password_is_generic(client: TestClient, db: Session) -> None:
    register_farmer(client)
    a = client.post("/api/v1/auth/password/forgot", json={"identifier": "9876543210"})
    b = client.post("/api/v1/auth/password/forgot", json={"identifier": "nobody@example.com"})
    assert a.status_code == b.status_code == 202
    assert a.json() == b.json() == {"status": "if_account_exists_instructions_sent"}
    # The farmer has no verified email and no WhatsApp link yet, so nothing is issued.
    assert db.scalar(select(PasswordResetToken.id)) is None


def test_email_reset_flow(client: TestClient, db: Session) -> None:
    from app.integrations.email.adapter import ConsoleEmailSender

    ConsoleEmailSender.outbox.clear()
    register_buyer(client, email="ana@example.com")
    db.execute(text("update app_user set email_verified_at = now() where email = 'ana@example.com'"))
    db.commit()
    other = TestClient(client.app)
    login(other, "ana@example.com")

    assert (
        client.post("/api/v1/auth/password/forgot", json={"identifier": "ana@example.com"}).status_code == 202
    )
    assert len(ConsoleEmailSender.outbox) == 1
    token = re.search(r"token=([\w-]+)", ConsoleEmailSender.outbox[0].text).group(1)  # type: ignore[union-attr]
    stored = db.scalar(select(PasswordResetToken.token_hash))
    assert stored and token.encode() not in stored

    assert client.post("/api/v1/auth/password/reset/verify", json={"token": token}).json()["valid"] is True
    r = client.post("/api/v1/auth/password/reset", json={"token": token, "new_password": "password"})
    assert r.status_code == 422  # policy re-checked
    r = client.post("/api/v1/auth/password/reset", json={"token": token, "new_password": "Konkan-Coast-2027"})
    assert r.status_code == 204
    assert other.get("/api/v1/auth/me").status_code == 401  # all sessions revoked
    assert (
        client.post(
            "/api/v1/auth/password/reset", json={"token": token, "new_password": "Another-Pass-2027"}
        ).status_code
        == 400
    )  # single use
    assert login(client, "ana@example.com", "Konkan-Coast-2027").status_code == 200
    notice = db.execute(text("select title from notification where type = 'account_security'")).scalar()
    assert notice == "Your password was reset"


def test_new_reset_request_revokes_older_token(client: TestClient, db: Session) -> None:
    from app.integrations.email.adapter import ConsoleEmailSender

    ConsoleEmailSender.outbox.clear()
    register_buyer(client, email="ana@example.com")
    db.execute(text("update app_user set email_verified_at = now()"))
    db.commit()
    client.post("/api/v1/auth/password/forgot", json={"identifier": "ana@example.com"})
    client.post("/api/v1/auth/password/forgot", json={"identifier": "ana@example.com"})
    first = re.search(r"token=([\w-]+)", ConsoleEmailSender.outbox[0].text).group(1)  # type: ignore[union-attr]
    assert client.post("/api/v1/auth/password/reset/verify", json={"token": first}).status_code == 400


def test_expired_reset_token(client: TestClient, db: Session) -> None:
    from app.integrations.email.adapter import ConsoleEmailSender

    ConsoleEmailSender.outbox.clear()
    register_buyer(client, email="ana@example.com")
    db.execute(text("update app_user set email_verified_at = now()"))
    db.commit()
    client.post("/api/v1/auth/password/forgot", json={"identifier": "ana@example.com"})
    db.execute(text("update password_reset_token set expires_at = now() - interval '1 second'"))
    db.commit()
    token = re.search(r"token=([\w-]+)", ConsoleEmailSender.outbox[0].text).group(1)  # type: ignore[union-attr]
    r = client.post("/api/v1/auth/password/reset/verify", json={"token": token})
    assert r.status_code == 400 and r.json()["error"]["code"] == "reset_token_invalid"


def test_forgot_rate_limit_stays_generic(client: TestClient, db: Session) -> None:
    from app.integrations.email.adapter import ConsoleEmailSender

    ConsoleEmailSender.outbox.clear()
    register_buyer(client, email="ana@example.com")
    db.execute(text("update app_user set email_verified_at = now()"))
    db.commit()
    for _ in range(5):
        r = client.post("/api/v1/auth/password/forgot", json={"identifier": "ana@example.com"})
        assert r.status_code == 202
    assert len(ConsoleEmailSender.outbox) == 3  # 3 per identifier per hour


def test_admin_cli_path_and_invite_acceptance(client: TestClient, db: Session) -> None:
    make_admin(db)
    assert login(client, "admin@krishitech.example").json()["role"] == "admin"
    r = client.post(
        "/api/v1/admin/invites", headers=csrf(client), json={"email": "second@krishitech.example"}
    )
    assert r.status_code == 201
    token = r.json()["invite_url"].rsplit("/", 1)[1]
    assert client.get("/api/v1/admin/invites").json()[0]["invite_url"] is None  # shown once only

    newbie = TestClient(client.app)
    r = newbie.post(
        f"/api/v1/auth/invites/{token}/accept", json={"full_name": "Admin Two", "password": PASSWORD}
    )
    assert r.status_code == 201 and r.json()["role"] == "admin"
    r = TestClient(client.app).post(
        f"/api/v1/auth/invites/{token}/accept", json={"full_name": "Admin Three", "password": PASSWORD}
    )
    assert r.status_code == 400  # single use


def test_admin_reset_link(client: TestClient, db: Session) -> None:
    make_admin(db)
    farmer_client = TestClient(client.app)
    farmer_id = register_farmer(farmer_client)["id"]
    login(client, "admin@krishitech.example")
    r = client.post(f"/api/v1/admin/users/{farmer_id}/password-reset-link", headers=csrf(client))
    assert r.status_code == 200
    token = r.json()["reset_url"].split("token=")[1]
    channel = db.scalar(select(PasswordResetToken.channel))
    assert channel == "admin_link"
    r = TestClient(client.app).post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "Paddy-Field-2027"}
    )
    assert r.status_code == 204
    assert farmer_client.get("/api/v1/auth/me").status_code == 401
    assert login(TestClient(client.app), "9876543210", "Paddy-Field-2027").status_code == 200


def test_suspended_user_cannot_sign_in(client: TestClient, db: Session) -> None:
    make_admin(db)
    farmer_client = TestClient(client.app)
    farmer_id = register_farmer(farmer_client)["id"]
    login(client, "admin@krishitech.example")
    r = client.patch(
        f"/api/v1/admin/users/{farmer_id}",
        headers=csrf(client),
        json={"status": "suspended", "reason": "test"},
    )
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert farmer_client.get("/api/v1/auth/me").status_code == 401
    r = login(TestClient(client.app), "9876543210")
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_inactive"


def test_profile_update_is_role_specific(client: TestClient, db: Session) -> None:
    register_farmer(client)
    r = client.patch("/api/v1/me/profile", headers=csrf(client), json={"business_name": "Not allowed"})
    assert r.status_code == 422
    r = client.patch(
        "/api/v1/me/profile", headers=csrf(client), json={"taluka": "Bardez", "farming_experience_years": 12}
    )
    assert r.status_code == 200 and r.json()["farmer"]["taluka"] == "Bardez"
    r = client.patch("/api/v1/me/preferences", headers=csrf(client), json={"preferred_language": "kok"})
    assert r.json()["preferred_language"] == "kok"
