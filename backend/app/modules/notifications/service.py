"""In-app notification service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.identity.deps import AuthContext, ensure_owner
from app.modules.notifications.models import Notification, NotificationDelivery


def notify(
    db: Session,
    *,
    user_id: uuid.UUID,
    type: str,
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | str | None = None,
    priority: str = "normal",
) -> Notification:
    notif = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        data=data or {},
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        priority=priority,
    )
    db.add(notif)
    db.flush()
    db.add(NotificationDelivery(notification_id=notif.id, channel="in_app", status="sent"))
    return notif


def list_notifications(db: Session, ctx: AuthContext, *, limit: int = 50) -> tuple[int, list[Notification]]:
    unread = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == ctx.user.id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == ctx.user.id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    )
    return int(unread), rows


def mark_read(db: Session, ctx: AuthContext, notif_id: uuid.UUID) -> Notification:
    n = db.get(Notification, notif_id)
    if n is None:
        raise not_found("Notification not found.")
    ensure_owner(n.user_id, ctx, admin_can_read=False)
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
        db.commit()
    return n


def mark_all_read(db: Session, ctx: AuthContext) -> int:
    res = db.execute(
        update(Notification)
        .where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.commit()
    return int(getattr(res, "rowcount", 0) or 0)
