"""In-app notifications and per-channel deliveries (DATABASE_SCHEMA.md §3)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

NOTIFICATION_TYPES = (
    "offer_received",
    "offer_update",
    "order_update",
    "task_due",
    "price_alert",
    "verification_result",
    "sensor_offline",
    "weather_alert",
    "harvest_recorded",
    "account_security",
    "system",
)
DELIVERY_STATUSES = ("pending", "sent", "delivered", "read", "failed", "skipped")


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        check_in("type", "type", NOTIFICATION_TYPES),
        check_in("priority", "priority", ("low", "normal", "high")),
        Index("ix_notification_user_created", "user_id", text("created_at DESC")),
        Index("ix_notification_unread_user", "user_id", postgresql_where=text("read_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    entity_type: Mapped[str | None] = mapped_column(Text)
    entity_id: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(Text, nullable=False, server_default="normal")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class NotificationDelivery(Base):
    __tablename__ = register_updated_at("notification_delivery")
    __table_args__ = (
        check_in("channel", "channel", ("in_app", "whatsapp")),
        check_in("status", "status", DELIVERY_STATUSES),
        Index("ix_notification_delivery_status_retry", "status", "next_retry_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    notification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notification.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    skip_reason: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    provider_message_id: Mapped[str | None] = mapped_column(Text)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
