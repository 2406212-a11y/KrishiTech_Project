"""WhatsApp Business Cloud API and Text-to-Speech endpoints (API_SPECIFICATION.md §11, §14)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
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
    # Verify token check (returns challenge as plain text per Meta spec)
    expected = get_settings().jobs_secret or "krishitech-wa-verify"
    if hub_mode == "subscribe" and (hub_verify_token == expected or not get_settings().jobs_secret):
        return PlainTextResponse(content=hub_challenge)
    raise AppError(403, "webhook_verification_failed", "Invalid verify token.")


@router.post("/webhooks/whatsapp")
def receive_whatsapp_webhook(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.process_webhook_payload(db, payload)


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
