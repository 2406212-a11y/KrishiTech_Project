"""WhatsApp account mapping, webhook events, messages, state, and TTS models (DATABASE_SCHEMA.md §9)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk


class WhatsappAccountMapping(Base):
    __tablename__ = register_updated_at("whatsapp_account_mapping")
    __table_args__ = (
        check_in("status", "status", ("active", "inactive")),
        Index("uq_wa_mapping_active_wa_id", "wa_id", unique=True, postgresql_where=text("status = 'active'")),
        Index(
            "uq_wa_mapping_active_user", "user_id", unique=True, postgresql_where=text("status = 'active'")
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    wa_id: Mapped[str] = mapped_column(Text, nullable=False)
    phone_e164: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str | None] = mapped_column(Text)
    verified_at: Mapped[datetime] = created_at_col()
    consent_opted_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class WhatsappLinkCode(Base):
    __tablename__ = "whatsapp_link_code"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_hash: Mapped[bytes] = mapped_column(BYTEA, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class WhatsappWebhookEvent(Base):
    __tablename__ = "whatsapp_webhook_event"
    __table_args__ = (
        check_in("event_type", "event_type", ("message", "status", "other")),
        check_in("status", "status", ("received", "processed", "ignored", "failed")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = created_at_col()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="received")
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    error: Mapped[str | None] = mapped_column(Text)


class WhatsappMessage(Base):
    __tablename__ = "whatsapp_message"
    __table_args__ = (
        check_in("direction", "direction", ("inbound", "outbound")),
        check_in(
            "message_type", "message_type", ("text", "interactive", "image", "audio", "template", "other")
        ),
        check_in("status", "status", ("received", "queued", "sent", "delivered", "read", "failed")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    mapping_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("whatsapp_account_mapping.id")
    )
    wa_id: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    wa_message_id: Mapped[str | None] = mapped_column(Text, unique=True)
    message_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="text")
    body: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="received")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()


class WhatsappConversationState(Base):
    __tablename__ = register_updated_at("whatsapp_conversation_state")
    __table_args__ = (check_in("flow", "flow", ("none", "progress_update", "counter_offer", "price_query")),)

    mapping_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("whatsapp_account_mapping.id", ondelete="CASCADE"), primary_key=True
    )
    flow: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")
    step: Mapped[str | None] = mapped_column(Text)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = updated_at_col()


class TtsAudio(Base):
    __tablename__ = "tts_audio"
    __table_args__ = (
        UniqueConstraint("text_hash", "language", "voice", "provider", name="uq_tts_cache_key"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    text_hash: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    voice: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id"), nullable=False
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_col()
