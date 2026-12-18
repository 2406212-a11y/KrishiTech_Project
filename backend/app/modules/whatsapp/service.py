"""WhatsApp Cloud API webhook processor, link-code verification, web sync, and TTS service."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import token_hash
from app.integrations import providers
from app.modules.crops.models import CropCycle, CropProgressUpdate
from app.modules.crops.service import today_ist
from app.modules.identity.deps import AuthContext
from app.modules.identity.models import AppUser
from app.modules.market.models import PriceObservation
from app.modules.platform.audit import RequestMeta
from app.modules.procurement.models import Offer
from app.modules.procurement.service import accept_offer
from app.modules.reference.models import STAGES
from app.modules.whatsapp.models import (
    WhatsappAccountMapping,
    WhatsappLinkCode,
    WhatsappMessage,
    WhatsappWebhookEvent,
)


def create_link_code(db: Session, ctx: AuthContext) -> tuple[str, datetime]:
    db.execute(
        update(WhatsappLinkCode)
        .where(WhatsappLinkCode.user_id == ctx.user.id, WhatsappLinkCode.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
    code = f"{secrets.randbelow(900000) + 100000}"
    expires = datetime.now(UTC) + timedelta(minutes=15)
    db.add(WhatsappLinkCode(user_id=ctx.user.id, code_hash=token_hash(code), expires_at=expires))
    db.commit()
    return code, expires


def get_whatsapp_status(db: Session, ctx: AuthContext) -> dict[str, Any]:
    mapping = db.scalar(
        select(WhatsappAccountMapping).where(
            WhatsappAccountMapping.user_id == ctx.user.id, WhatsappAccountMapping.status == "active"
        )
    )
    return {
        "linked": mapping is not None,
        "wa_id": mapping.wa_id if mapping else None,
        "phone_e164": mapping.phone_e164 if mapping else None,
        "verified_at": mapping.verified_at.isoformat() if mapping else None,
    }


def unlink_whatsapp(db: Session, ctx: AuthContext) -> None:
    db.execute(
        update(WhatsappAccountMapping)
        .where(WhatsappAccountMapping.user_id == ctx.user.id, WhatsappAccountMapping.status == "active")
        .values(status="inactive")
    )
    db.commit()


def _send_and_log(db: Session, mapping: WhatsappAccountMapping | None, wa_id: str, body: str) -> None:
    res = providers.whatsapp(get_settings()).send_text(f"+{wa_id.lstrip('+')}", body)
    db.add(
        WhatsappMessage(
            mapping_id=mapping.id if mapping else None,
            wa_id=wa_id,
            direction="outbound",
            wa_message_id=res.provider_message_id,
            body=body,
            status="sent",
            is_simulated=res.is_simulated,
        )
    )


def process_webhook_payload(
    db: Session,
    payload: dict[str, Any],
    *,
    actor_user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    # Extract messages and delivery statuses from Meta Cloud API webhook structure
    entries = payload.get("entry", [])
    messages: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    for ent in entries:
        for ch in ent.get("changes", []):
            val = ch.get("value", {})
            messages.extend(val.get("messages", []))
            statuses.extend(val.get("statuses", []))

    if not messages and statuses:
        updated = 0
        for st in statuses:
            wa_msg_id = str(st.get("id") or "").strip()
            status_val = str(st.get("status") or "").strip()
            if not wa_msg_id or not status_val:
                continue
            if actor_user_id is not None:
                target_msg = db.scalar(
                    select(WhatsappMessage).where(WhatsappMessage.wa_message_id == wa_msg_id)
                )
                owner_mapping = (
                    db.get(WhatsappAccountMapping, target_msg.mapping_id)
                    if target_msg is not None and target_msg.mapping_id is not None
                    else None
                )
                if owner_mapping is None or owner_mapping.user_id != actor_user_id:
                    raise AppError(
                        403,
                        "forbidden",
                        "Cannot update message status without verified account ownership.",
                    )
            event_key = f"status:{wa_msg_id}:{status_val}"
            if (
                db.scalar(select(WhatsappWebhookEvent.id).where(WhatsappWebhookEvent.event_key == event_key))
                is not None
            ):
                continue
            db.add(
                WhatsappWebhookEvent(event_key=event_key, event_type="status", payload=st, status="processed")
            )
            db.execute(
                update(WhatsappMessage)
                .where(WhatsappMessage.wa_message_id == wa_msg_id)
                .values(status=status_val)
            )
            updated += 1
        db.commit()
        return {"status": "statuses_processed", "updated": updated}

    if not messages:
        return {"status": "ignored_no_messages"}

    msg = messages[0]
    wa_msg_id = str(msg.get("id") or "")
    wa_id = str(msg.get("from") or "").strip()
    text_body = str((msg.get("text") or {}).get("body") or "").strip()
    event_key = wa_msg_id or hashlib.sha256(f"{wa_id}:{text_body}".encode()).hexdigest()

    mapping = db.scalar(
        select(WhatsappAccountMapping).where(
            WhatsappAccountMapping.wa_id == wa_id, WhatsappAccountMapping.status == "active"
        )
    )
    if actor_user_id is not None and mapping is not None and mapping.user_id != actor_user_id:
        raise AppError(
            403,
            "forbidden",
            "Mock simulator can only invoke commands for your own linked WhatsApp account.",
        )

    if (
        db.scalar(select(WhatsappWebhookEvent.id).where(WhatsappWebhookEvent.event_key == event_key))
        is not None
    ):
        return {"status": "duplicate_ignored", "event_key": event_key}

    ev = WhatsappWebhookEvent(event_key=event_key, event_type="message", payload=payload, status="received")
    db.add(ev)
    db.flush()

    db.add(
        WhatsappMessage(
            mapping_id=mapping.id if mapping else None,
            wa_id=wa_id,
            direction="inbound",
            wa_message_id=wa_msg_id or None,
            body=text_body,
            payload=msg,
            status="received",
        )
    )

    if mapping is None:
        # Check if message is a 6-digit link code
        code_clean = text_body.strip()
        if code_clean.isdigit() and len(code_clean) == 6:
            now = datetime.now(UTC)
            lc = db.scalar(
                select(WhatsappLinkCode).where(
                    WhatsappLinkCode.code_hash == token_hash(code_clean),
                    WhatsappLinkCode.used_at.is_(None),
                    WhatsappLinkCode.expires_at > now,
                )
            )
            if lc is not None:
                if actor_user_id is not None and lc.user_id != actor_user_id:
                    db.rollback()
                    raise AppError(
                        403,
                        "forbidden",
                        "Mock simulator can only claim link codes generated by your own account.",
                    )
                lc.used_at = now
                mapping = WhatsappAccountMapping(
                    user_id=lc.user_id,
                    wa_id=wa_id,
                    phone_e164=f"+{wa_id.lstrip('+')}",
                    consent_opted_in_at=now,
                    last_inbound_at=now,
                    status="active",
                )
                db.add(mapping)
                db.flush()
                reply = (
                    "Your WhatsApp number is now linked to KrishiTech. "
                    "Send STATUS, PRICES, or UPDATE <stage>."
                )
                _send_and_log(db, mapping, wa_id, reply)
                ev.status, ev.processed_at = "processed", now
                db.commit()
                return {"status": "linked", "reply": reply}

        reply = "Your number is not linked to KrishiTech. Generate a 6-digit link code on the web app first."
        _send_and_log(db, None, wa_id, reply)
        ev.status, ev.processed_at = "processed", datetime.now(UTC)
        db.commit()
        return {"status": "unverified", "reply": reply}

    # Verified user command routing + web sync
    mapping.last_inbound_at = datetime.now(UTC)
    user = db.get(AppUser, mapping.user_id)
    assert user is not None
    upper = text_body.upper()

    if upper.startswith("UPDATE "):
        parts = text_body.split(maxsplit=2)
        stage = parts[1].lower() if len(parts) >= 2 else ""
        notes = parts[2] if len(parts) >= 3 else "Updated via WhatsApp"
        if stage not in STAGES:
            reply = f"Unknown stage '{stage}'. Valid stages: {', '.join(STAGES)}."
        else:
            cycle = db.scalar(
                select(CropCycle)
                .where(
                    CropCycle.farmer_id == user.id,
                    CropCycle.status.in_(("active", "in_harvest", "in_production")),
                )
                .order_by(CropCycle.created_at.desc())
                .limit(1)
            )
            if cycle is None:
                reply = "No active crop cycle found on your account."
            else:
                db.add(
                    CropProgressUpdate(
                        crop_cycle_id=cycle.id,
                        author_user_id=user.id,
                        update_date=today_ist(),
                        stage=stage,
                        notes=notes,
                        source_channel="whatsapp",
                    )
                )
                cycle.reported_stage = stage
                cycle.reported_stage_at = datetime.now(UTC)
                reply = f"Recorded progress update '{stage}' on your crop cycle (synced to web)."
    elif upper == "ACCEPT OFFER":
        offer = db.scalar(
            select(Offer)
            .where(Offer.farmer_id == user.id, Offer.status.in_(("pending", "countered")))
            .order_by(Offer.created_at.desc())
            .limit(1)
        )
        if offer is None:
            reply = "No pending offer found."
        else:
            from app.modules.identity.models import UserSession

            dummy_ctx = AuthContext(
                user=user,
                session=UserSession(
                    id=uuid.uuid4(),
                    user_id=user.id,
                    token_hash=b"wa",
                    csrf_hash=b"wa",
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                ),
            )
            try:
                order = accept_offer(
                    db, dummy_ctx, offer.id, RequestMeta(ip=None, user_agent="whatsapp", request_id=None)
                )
                reply = f"Accepted offer! Order {order.order_number} confirmed (synced to web)."
            except AppError as exc:
                reply = exc.message
    elif upper == "STATUS" or upper == "CROPS":
        cycles = list(
            db.scalars(
                select(CropCycle)
                .where(CropCycle.farmer_id == user.id, CropCycle.archived_at.is_(None))
                .limit(5)
            )
        )
        if not cycles:
            reply = "You have no crop cycles recorded yet."
        else:
            reply = "Your crop cycles: " + "; ".join(
                f"{c.status} (stage: {c.reported_stage or c.estimated_stage or 'n/a'})" for c in cycles
            )
    elif upper == "PRICES":
        obs = list(
            db.scalars(select(PriceObservation).order_by(PriceObservation.reported_date.desc()).limit(3))
        )
        if not obs:
            reply = "No reported mandi prices available yet."
        else:
            reply = "Latest reported prices: " + "; ".join(
                f"INR {o.modal_price} ({o.reported_date})" for o in obs
            )
    else:
        reply = f"Hello {user.full_name}! Send STATUS, PRICES, UPDATE <stage>, or ACCEPT OFFER."

    _send_and_log(db, mapping, wa_id, reply)
    ev.status, ev.processed_at = "processed", datetime.now(UTC)
    db.commit()
    return {"status": "processed", "reply": reply}


def synthesize_tts(text: str, language: str) -> dict[str, Any]:
    s = get_settings()
    if s.tts_server_mode == "off" or language == "kok":
        return {
            "mode": "browser_speech_api",
            "language": language,
            "audio_url": None,
            "note": "Use browser Web Speech API; server Sarvam TTS is disabled or unavailable for Konkani.",
        }
    try:
        res = providers.tts(s).synthesize(text, language)
        return {
            "mode": "sarvam",
            "language": res.language_code,
            "audio_url": f"data:audio/wav;base64,{res.audio_base64}" if res.audio_base64 else None,
            "is_simulated": res.is_simulated,
            "note": "Synthesized via Sarvam TTS.",
        }
    except (providers.ProviderNotConfigured, providers.ProviderRequestError) as exc:
        return {
            "mode": "unavailable",
            "language": language,
            "audio_url": None,
            "note": str(exc),
        }
