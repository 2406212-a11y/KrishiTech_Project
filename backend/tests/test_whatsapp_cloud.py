from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations import providers as p
from app.modules.whatsapp import service as wa_service
from app.modules.whatsapp.models import WhatsappMessage
from tests.helpers import csrf, register_farmer


class _FakeResp:
    def __init__(self, status_code: int, payload: dict[str, object] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict[str, object]:
        return self._payload


def test_whatsapp_cloud_unavailable_without_credentials() -> None:
    with pytest.raises(p.ProviderNotConfigured, match="WHATSAPP_ACCESS_TOKEN"):
        p.whatsapp(
            Settings(
                whatsapp_mode="cloud",
                whatsapp_api_version="v25.0",
                whatsapp_access_token=SecretStr(""),
                whatsapp_phone_number_id="",
            )
        )


def test_whatsapp_cloud_outbound_retry_and_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(p.time, "sleep", lambda _secs: None)
    calls = 0

    class _RetryClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _RetryClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            nonlocal calls
            calls += 1
            assert "/v25.0/123456789/messages" in url
            if calls == 1:
                return _FakeResp(429)
            return _FakeResp(200, {"messages": [{"id": "wamid.live.001"}]})

    monkeypatch.setattr(httpx, "Client", _RetryClient)
    sender = p.whatsapp(
        Settings(
            whatsapp_mode="cloud",
            whatsapp_api_version="v25.0",
            whatsapp_access_token=SecretStr("eaab-test-token"),
            whatsapp_phone_number_id="123456789",
            whatsapp_max_retries=2,
        )
    )
    res = sender.send_text("+919876543210", "Crop check")
    assert not res.is_simulated
    assert res.source == "whatsapp_cloud"
    assert res.provider_message_id == "wamid.live.001"
    assert calls == 2

    class _AuthFailClient(_RetryClient):
        def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> _FakeResp:
            return _FakeResp(401)

    monkeypatch.setattr(httpx, "Client", _AuthFailClient)
    with pytest.raises(p.ProviderRequestError, match="Invalid or unauthorized") as exc_info:
        sender.send_text("+919876543210", "Crop check")
    assert exc_info.value.status_code == 401


def test_whatsapp_public_webhook_rejected_in_mock_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_mode", "mock")
    called = False

    def _never(*args: object, **kwargs: object) -> dict[str, object]:
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(wa_service, "process_webhook_payload", _never)
    assert client.get("/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.challenge=123").status_code == 404
    assert client.post("/api/v1/webhooks/whatsapp", json={"entry": []}).status_code == 404
    assert called is False


def test_whatsapp_cloud_webhook_signature_challenge_and_statuses(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_mode", "cloud")
    monkeypatch.setattr(s, "whatsapp_api_version", "v25.0")
    monkeypatch.setattr(s, "whatsapp_verify_token", SecretStr("verify-secret-123"))
    monkeypatch.setattr(s, "whatsapp_app_secret", SecretStr("app-secret-xyz"))
    monkeypatch.setattr(s, "whatsapp_access_token", SecretStr("eaab-test-token"))
    monkeypatch.setattr(s, "whatsapp_phone_number_id", "123456789")

    # Challenge verification
    bad_v = client.get(
        "/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=abc"
    )
    assert bad_v.status_code == 403
    ok_v = client.get(
        "/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify-secret-123&hub.challenge=abc"
    )
    assert ok_v.status_code == 200 and ok_v.text == "abc"

    # Signature verification rejects missing or invalid X-Hub-Signature-256
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "id": "wamid.in.1",
                                    "from": "919876500001",
                                    "type": "text",
                                    "text": {"body": "STATUS"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }
    raw = json.dumps(payload).encode("utf-8")
    handler_calls = 0
    real_handler = wa_service.process_webhook_payload

    def _tracked_handler(*args: object, **kwargs: object) -> dict[str, object]:
        nonlocal handler_calls
        handler_calls += 1
        return real_handler(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(wa_service, "process_webhook_payload", _tracked_handler)
    assert client.post("/api/v1/webhooks/whatsapp", content=raw).status_code == 403
    assert (
        client.post(
            "/api/v1/webhooks/whatsapp",
            content=raw,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        ).status_code
        == 403
    )
    assert handler_calls == 0

    # Valid signature succeeds; unlinked number gets no data and replies via CloudWhatsApp
    monkeypatch.setattr(
        p,
        "whatsapp",
        lambda _s=None: type(
            "_S",
            (),
            {
                "send_text": lambda self, to, body: p.SentMessage(
                    is_simulated=False, source="whatsapp_cloud", to=to, provider_message_id="wamid.out.1"
                )
            },
        )(),
    )
    sig = "sha256=" + hmac.new(b"app-secret-xyz", raw, hashlib.sha256).hexdigest()
    ok_post = client.post(
        "/api/v1/webhooks/whatsapp",
        content=raw,
        headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
    )
    assert ok_post.status_code == 200 and ok_post.json()["status"] == "unverified"

    # Delivery status update updates outbound WhatsappMessage
    status_payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "statuses": [
                                {"id": "wamid.out.1", "status": "delivered", "timestamp": "1700000000"}
                            ]
                        }
                    }
                ]
            }
        ]
    }
    s_raw = json.dumps(status_payload).encode("utf-8")
    s_sig = "sha256=" + hmac.new(b"app-secret-xyz", s_raw, hashlib.sha256).hexdigest()
    s_res = client.post(
        "/api/v1/webhooks/whatsapp",
        content=s_raw,
        headers={"X-Hub-Signature-256": s_sig, "Content-Type": "application/json"},
    )
    assert s_res.status_code == 200 and s_res.json() == {"status": "statuses_processed", "updated": 1}
    msg = db.scalar(select(WhatsappMessage).where(WhatsappMessage.wa_message_id == "wamid.out.1"))
    assert msg is not None and msg.status == "delivered" and msg.is_simulated is False


def test_mock_simulator_disabled_in_hosted_env_and_scoped_to_own_account(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_mode", "mock")

    farmer1 = TestClient(client.app, base_url="http://testserver")
    register_farmer(farmer1, phone="9876500301")
    farmer2 = TestClient(client.app, base_url="http://testserver")
    register_farmer(farmer2, phone="9876500302")

    # Disabled in hosted environments (production or non-local app_base_url)
    monkeypatch.setattr(s, "app_env", "production")
    assert (
        farmer1.post("/api/v1/whatsapp/mock/webhook", headers=csrf(farmer1), json={"entry": []}).status_code
        == 404
    )
    monkeypatch.setattr(s, "app_env", "test")
    for evil_url in ("https://krishitech.example", "http://localhost.evil.com", "http://127.0.0.1.evil.com"):
        monkeypatch.setattr(s, "app_base_url", evil_url)
        assert (
            farmer1.post(
                "/api/v1/whatsapp/mock/webhook", headers=csrf(farmer1), json={"entry": []}
            ).status_code
            == 404
        )
    monkeypatch.setattr(s, "app_base_url", "http://localhost:3000")

    # Link farmer1 locally
    code = farmer1.post("/api/v1/whatsapp/link-code", headers=csrf(farmer1)).json()["code"]

    def _msg_payload(wa_id: str, mid: str, body: str) -> dict[str, object]:
        return {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {"id": mid, "from": wa_id, "type": "text", "text": {"body": body}}
                                ]
                            }
                        }
                    ]
                }
            ]
        }

    # farmer2 cannot claim farmer1's link code via mock simulator
    hijack_link = farmer2.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer2),
        json=_msg_payload("919876500301", "wamid.hijack.link", code),
    )
    assert hijack_link.status_code == 403

    # farmer1 claims their own link code
    ok_link = farmer1.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer1),
        json=_msg_payload("919876500301", "wamid.own.link", code),
    )
    assert ok_link.status_code == 200 and ok_link.json()["status"] == "linked"

    # farmer2 cannot invoke commands against farmer1's linked WhatsApp account
    hijack_cmd = farmer2.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer2),
        json=_msg_payload("919876500301", "wamid.hijack.cmd", "STATUS"),
    )
    assert hijack_cmd.status_code == 403

    # farmer1 can invoke commands on their own linked account
    ok_cmd = farmer1.post(
        "/api/v1/whatsapp/mock/webhook",
        headers=csrf(farmer1),
        json=_msg_payload("919876500301", "wamid.own.cmd", "STATUS"),
    )
    assert ok_cmd.status_code == 200 and ok_cmd.json()["status"] == "processed"

    def _status_payload(mid: str, st: str = "read") -> dict[str, object]:
        return {"entry": [{"changes": [{"value": {"statuses": [{"id": mid, "status": st}]}}]}]}

    # Unverified message or unknown message ID cannot have status updated in mock simulator
    assert (
        farmer1.post(
            "/api/v1/whatsapp/mock/webhook",
            headers=csrf(farmer1),
            json=_status_payload("wamid.does.not.exist"),
        ).status_code
        == 403
    )
    assert (
        farmer2.post(
            "/api/v1/whatsapp/mock/webhook",
            headers=csrf(farmer2),
            json=_msg_payload("919876500399", "wamid.unlinked.in", "STATUS"),
        ).status_code
        == 200
    )
    assert (
        farmer2.post(
            "/api/v1/whatsapp/mock/webhook",
            headers=csrf(farmer2),
            json=_status_payload("wamid.unlinked.in"),
        ).status_code
        == 403
    )
    # farmer2 cannot update delivery status for farmer1's message, whereas farmer1 can
    assert (
        farmer2.post(
            "/api/v1/whatsapp/mock/webhook",
            headers=csrf(farmer2),
            json=_status_payload("wamid.own.cmd"),
        ).status_code
        == 403
    )
    assert (
        farmer1.post(
            "/api/v1/whatsapp/mock/webhook",
            headers=csrf(farmer1),
            json=_status_payload("wamid.own.cmd"),
        ).status_code
        == 200
    )
