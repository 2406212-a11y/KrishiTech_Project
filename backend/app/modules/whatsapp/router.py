"""WhatsApp Business Cloud API and Text-to-Speech endpoints (API_SPECIFICATION.md §11, §14)."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.modules.identity.deps import AuthContext, get_auth
from app.modules.whatsapp import service

router = APIRouter(tags=["whatsapp-tts"])


class TtsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)
    language: str = Field(default="en", pattern="^(en|hi|mr|kok)$")


@router.get("/webhooks/whatsapp")
def verify_whatsapp_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    s = get_settings()
    if s.whatsapp_mode != "cloud":
        raise AppError(
            404, "whatsapp_webhook_disabled", "Public WhatsApp webhook is only active in cloud mode."
        )
    configured = s.whatsapp_verify_token.get_secret_value().strip()
    if not configured or hub_mode != "subscribe" or not hmac.compare_digest(hub_verify_token, configured):
        raise AppError(403, "webhook_verification_failed", "Invalid verify token.")
    return PlainTextResponse(content=hub_challenge)


@router.post("/webhooks/whatsapp")
async def receive_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: str = Header(default="", alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    s = get_settings()
    if s.whatsapp_mode != "cloud":
        raise AppError(
            404, "whatsapp_webhook_disabled", "Public WhatsApp webhook is only active in cloud mode."
        )
    raw_body = await request.body()
    app_secret = s.whatsapp_app_secret.get_secret_value().strip()
    if not app_secret:
        raise AppError(500, "whatsapp_misconfigured", "WHATSAPP_APP_SECRET is required.")
    if not x_hub_signature_256.startswith("sha256="):
        raise AppError(403, "invalid_webhook_signature", "Missing or malformed X-Hub-Signature-256.")
    expected_sig = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    supplied_sig = x_hub_signature_256.removeprefix("sha256=").strip().lower()
    if not hmac.compare_digest(supplied_sig, expected_sig):
        raise AppError(403, "invalid_webhook_signature", "Invalid webhook signature.")
    payload = json.loads(raw_body.decode("utf-8"))
    return service.process_webhook_payload(db, payload)


@router.post("/whatsapp/mock/webhook")
def simulate_mock_whatsapp_webhook(
    payload: dict[str, Any],
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    s = get_settings()
    parsed_base = urlparse(s.app_base_url.strip())
    is_local_host = parsed_base.scheme in ("http", "https") and parsed_base.hostname in (
        "localhost",
        "127.0.0.1",
    )
    if s.whatsapp_mode != "mock" or s.app_env not in ("development", "test") or not is_local_host:
        raise AppError(
            404,
            "whatsapp_mock_disabled",
            "Mock WhatsApp simulator is only active in local development/test mock mode.",
        )
    return service.process_webhook_payload(db, payload, actor_user_id=ctx.user.id)


@router.post("/whatsapp/link-code")
def generate_link_code(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    code, expires = service.create_link_code(db, ctx)
    return {"code": code, "expires_at": expires.isoformat()}


@router.get("/whatsapp/status")
def whatsapp_status(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.get_whatsapp_status(db, ctx)


@router.post("/whatsapp/unlink")
def unlink_whatsapp(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, str]:
    service.unlink_whatsapp(db, ctx)
    return {"status": "unlinked"}


@router.post("/tts")
def text_to_speech(data: TtsIn, _: AuthContext = Depends(get_auth)) -> dict[str, Any]:
    return service.synthesize_tts(data.text, data.language)
