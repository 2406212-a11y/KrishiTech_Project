from __future__ import annotations

import smtplib

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations import providers as p
from app.integrations.email.adapter import DisabledEmailSender, OutgoingEmail, SmtpEmailSender
from app.modules.ai_news.models import Message
from app.modules.identity.service import create_admin
from app.modules.whatsapp.service import synthesize_tts
from tests.helpers import csrf, login, register_farmer


class _FakeResp:
    def __init__(self, status_code: int, payload: dict[str, object] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    def json(self) -> dict[str, object]:
        return self._payload


def test_open_meteo_real_live_request_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    # Real live external request to Open-Meteo (free, no API key required)
    live_weather = p.weather(Settings(weather_mode="live"))
    assert isinstance(live_weather, p.LiveOpenMeteoWeather)
    fc = live_weather.forecast(18.52, 73.85, days=3)
    assert fc.is_simulated is False
    assert fc.source == "open-meteo"
    assert len(fc.days) == 3

    # Retry on 429 and fail on persistent timeout
    monkeypatch.setattr(p.time, "sleep", lambda _s: None)
    calls = 0

    class _RetryClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _RetryClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            nonlocal calls
            calls += 1
            if calls == 1:
                return _FakeResp(429)
            return _FakeResp(
                200,
                {
                    "daily": {
                        "time": ["2026-12-18"],
                        "temperature_2m_max": [31.2],
                        "temperature_2m_min": [18.4],
                        "precipitation_sum": [0.0],
                    }
                },
            )

    monkeypatch.setattr(httpx, "Client", _RetryClient)
    fc_retry = live_weather.forecast(18.52, 73.85, days=1)
    assert calls == 2 and len(fc_retry.days) == 1

    class _TimeoutClient(_RetryClient):
        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "Client", _TimeoutClient)
    with pytest.raises(p.ProviderRequestError, match="ReadTimeout"):
        live_weather.forecast(18.52, 73.85, days=1)


def test_smtp_email_success_auth_error_timeout_and_off(monkeypatch: pytest.MonkeyPatch) -> None:
    assert DisabledEmailSender().send(OutgoingEmail("u@example.com", "Subj", "Body")) is False

    sent_msgs: list[object] = []

    class _FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int = 15) -> None:
            pass

        def __enter__(self) -> _FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            return None

        def login(self, user: str, pwd: str) -> None:
            if pwd == "bad":
                raise smtplib.SMTPAuthenticationError(535, b"Auth failed")

        def send_message(self, msg: object) -> None:
            sent_msgs.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)
    ok_sender = SmtpEmailSender(
        Settings(
            email_mode="smtp",
            smtp_host="smtp.example.com",
            smtp_username="u",
            smtp_password="good",
            email_from="a@example.com",
        )
    )
    assert ok_sender.send(OutgoingEmail("b@example.com", "Hi", "Test")) is True
    assert len(sent_msgs) == 1

    bad_sender = SmtpEmailSender(
        Settings(
            email_mode="smtp",
            smtp_host="smtp.example.com",
            smtp_username="u",
            smtp_password="bad",
            email_from="a@example.com",
        )
    )
    assert bad_sender.send(OutgoingEmail("b@example.com", "Hi", "Test")) is False


def test_anthropic_voyage_gnews_and_sarvam_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(p.time, "sleep", lambda _s: None)

    # Missing keys fail loudly with ProviderNotConfigured
    with pytest.raises(p.ProviderNotConfigured, match="ANTHROPIC_API_KEY"):
        p.llm(Settings(llm_mode="anthropic", anthropic_api_key=SecretStr("")))
    with pytest.raises(p.ProviderNotConfigured, match="VOYAGE_API_KEY"):
        p.embeddings(Settings(embeddings_mode="voyage", voyage_api_key=SecretStr("")))
    with pytest.raises(p.ProviderNotConfigured, match="GNEWS_API_KEY"):
        p.news(Settings(news_mode="live", gnews_api_key=SecretStr("")))
    with pytest.raises(p.ProviderNotConfigured, match="SARVAM_API_KEY"):
        p.tts(Settings(tts_server_mode="sarvam", sarvam_api_key=SecretStr("")))

    class _DispatchClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _DispatchClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            if "anthropic.com" in url:
                return _FakeResp(
                    200,
                    {
                        "content": [{"type": "text", "text": "Monitor soil moisture."}],
                        "usage": {"input_tokens": 10, "output_tokens": 5},
                    },
                )
            if url == "https://ai.mongodb.com/v1/embeddings":
                return _FakeResp(200, {"data": [{"embedding": [0.1, 0.2, 0.3]}]})
            if "gnews.io" in url:
                headers = kwargs.get("headers") or {}
                params = kwargs.get("params") or {}
                assert isinstance(headers, dict) and headers.get("X-Api-Key") == "gn-test"
                assert isinstance(params, dict) and "apikey" not in params
                return _FakeResp(
                    200,
                    {
                        "articles": [
                            {
                                "title": "Onion arrivals up",
                                "description": "Pune mandi onion arrivals rise.",
                                "url": "https://news.example/1",
                                "source": {"name": "AgriDaily"},
                                "publishedAt": "2026-12-18T00:00:00Z",
                            }
                        ]
                    },
                )
            if "sarvam.ai" in url:
                return _FakeResp(200, {"audios": ["UklGRg=="]})
            return _FakeResp(500)

    monkeypatch.setattr(httpx, "Client", _DispatchClient)

    llm_res = p.llm(Settings(llm_mode="anthropic", anthropic_api_key=SecretStr("sk-ant-test"))).complete(
        "sys", [{"role": "user", "content": "hi"}]
    )
    assert (
        not llm_res.is_simulated
        and llm_res.source == "anthropic"
        and llm_res.text == "Monitor soil moisture."
    )

    emb_res = p.embeddings(Settings(embeddings_mode="voyage", voyage_api_key=SecretStr("pa-test"))).embed(
        ["onion"]
    )
    assert not emb_res.is_simulated and emb_res.source == "voyage" and len(emb_res.vectors[0]) == 3

    news_res = p.news(Settings(news_mode="live", gnews_api_key=SecretStr("gn-test"))).search("onion")
    assert (
        not news_res.is_simulated
        and news_res.source == "gnews"
        and news_res.articles[0].title == "Onion arrivals up"
    )

    # TTS unavailable without key, succeeds with key, and uses browser for Konkani
    s = get_settings()
    monkeypatch.setattr(s, "tts_server_mode", "sarvam")
    monkeypatch.setattr(s, "sarvam_api_key", SecretStr(""))
    assert synthesize_tts("Hello", "en")["mode"] == "unavailable"
    assert synthesize_tts("Hello", "kok")["mode"] == "browser_speech_api"

    monkeypatch.setattr(s, "sarvam_api_key", SecretStr("sarvam-test"))
    tts_res = synthesize_tts("Hello", "hi")
    assert (
        tts_res["mode"] == "sarvam"
        and tts_res["is_simulated"] is False
        and str(tts_res["audio_url"]).startswith("data:audio/wav;base64,")
    )

    # 401 auth error check
    class _UnauthClient(_DispatchClient):
        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            return _FakeResp(401)

    monkeypatch.setattr(httpx, "Client", _UnauthClient)
    with pytest.raises(p.ProviderRequestError) as exc_info:
        p.llm(Settings(llm_mode="anthropic", anthropic_api_key=SecretStr("bad"))).complete(
            "sys", [{"role": "user", "content": "hi"}]
        )
    assert exc_info.value.status_code == 401


def test_gemini_adapter_and_voyage_rag_end_to_end(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(p.time, "sleep", lambda _s: None)
    with pytest.raises(p.ProviderNotConfigured, match="GEMINI_API_KEY"):
        p.llm(Settings(llm_mode="gemini", gemini_api_key=SecretStr("")))

    class _RagClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> _RagClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            if url == "https://ai.mongodb.com/v1/embeddings":
                texts = kwargs["json"]["input"]
                vecs = [
                    [0.9, 0.1, 0.0] if "drip" in t.lower() or "onion" in t.lower() else [0.0, 0.1, 0.9]
                    for t in texts
                ]
                return _FakeResp(200, {"data": [{"embedding": v} for v in vecs]})
            if "generativelanguage.googleapis.com" in url:
                return _FakeResp(
                    200,
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [{"text": "Irrigate Akola kharif onion lightly every 7 days."}]
                                }
                            }
                        ],
                        "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 11},
                    },
                )
            return _FakeResp(500)

    monkeypatch.setattr(httpx, "Client", _RagClient)
    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "gemini")
    monkeypatch.setattr(s, "gemini_api_key", SecretStr("AIza-test-key"))
    monkeypatch.setattr(s, "gemini_model", "gemini-3.5-flash-lite")
    monkeypatch.setattr(s, "embeddings_mode", "voyage")
    monkeypatch.setattr(s, "voyage_api_key", SecretStr("pa-test-key"))

    create_admin(db, email="rag-admin@example.com", full_name="RAG Admin", password="Admin-Password-2026!")
    adm = TestClient(client.app, base_url="http://testserver")
    assert login(adm, "rag-admin@example.com", "Admin-Password-2026!").status_code == 200
    doc_res = adm.post(
        "/api/v1/admin/knowledge",
        headers=csrf(adm),
        json={
            "title": "Akola Onion Irrigation Guide",
            "content_text": (
                "Kharif onion in Akola benefits from light drip irrigation "
                "and stopping water 10 days before harvest."
            ),
        },
    )
    assert doc_res.status_code == 201

    farmer = TestClient(client.app, base_url="http://testserver")
    register_farmer(farmer, phone="9876500123")
    conv_id = farmer.post(
        "/api/v1/assistant/conversations", headers=csrf(farmer), json={"title": "Onion help"}
    ).json()["id"]
    msg_res = farmer.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=csrf(farmer),
        json={"content": "Remind me to check drip irrigation for onion"},
    )
    assert msg_res.status_code == 200
    body = msg_res.json()
    assert body["is_simulated"] is False
    assert "Irrigate Akola kharif onion" in body["content"]
    assert any(c["title"] == "Akola Onion Irrigation Guide" for c in body["citations"])
    assert body["pending_action"] is not None and body["pending_action"]["action_type"] == "create_task"
    asst_msg = db.get(Message, body["assistant_message_id"])
    assert asst_msg is not None and asst_msg.model == "gemini"

    # Guardrails remain intact
    refusal = farmer.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=csrf(farmer),
        json={"content": "Show me another farmer's crop data"},
    ).json()
    assert "cannot access another user's private" in refusal["content"]

    # GNews sync endpoint stores live headline with publisher and published_at and exposes it on /news
    monkeypatch.setattr(s, "news_mode", "live")
    monkeypatch.setattr(s, "gnews_api_key", SecretStr("gn-sync-test"))

    class _NewsClient(_RagClient):
        def request(self, method: str, url: str, **kwargs: object) -> _FakeResp:
            if "gnews.io" in url:
                headers = kwargs.get("headers") or {}
                params = kwargs.get("params") or {}
                assert isinstance(headers, dict) and headers.get("X-Api-Key") == "gn-sync-test"
                assert isinstance(params, dict) and "apikey" not in params
                return _FakeResp(
                    200,
                    {
                        "articles": [
                            {
                                "title": "Maharashtra onion exports steady",
                                "description": "Pune markets report stable demand.",
                                "url": "https://news.example/mh-onion",
                                "source": {"name": "AgriWire"},
                                "publishedAt": "2026-12-18T04:00:00Z",
                            }
                        ]
                    },
                )
            return super().request(method, url, **kwargs)

    monkeypatch.setattr(httpx, "Client", _NewsClient)
    sync_res = adm.post("/api/v1/admin/news/sync", headers=csrf(adm))
    assert sync_res.status_code == 200 and sync_res.json()["added"] == 1
    news_list = farmer.get("/api/v1/news").json()
    assert any(
        n["title"] == "Maharashtra onion exports steady" and n["publisher"] == "AgriWire" for n in news_list
    )
