"""In-app notification endpoints (API_SPECIFICATION.md §13)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.identity.deps import AuthContext, get_auth
from app.modules.notifications import service

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    body: str
    data: dict[str, Any]
    entity_type: str | None
    entity_id: str | None
    priority: str
    read_at: datetime | None
    created_at: datetime


class NotificationListOut(BaseModel):
    unread_count: int
    items: list[NotificationOut]


@router.get("", response_model=NotificationListOut)
def list_notifications(
    ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> NotificationListOut:
    unread, rows = service.list_notifications(db, ctx)
    return NotificationListOut(
        unread_count=unread,
        items=[
            NotificationOut(
                id=n.id,
                type=n.type,
                title=n.title,
                body=n.body,
                data=n.data,
                entity_type=n.entity_type,
                entity_id=n.entity_id,
                priority=n.priority,
                read_at=n.read_at,
                created_at=n.created_at,
            )
            for n in rows
        ],
    )


@router.post("/{notif_id}/read", response_model=NotificationOut)
def mark_read(
    notif_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> NotificationOut:
    n = service.mark_read(db, ctx, notif_id)
    return NotificationOut(
        id=n.id,
        type=n.type,
        title=n.title,
        body=n.body,
        data=n.data,
        entity_type=n.entity_type,
        entity_id=n.entity_id,
        priority=n.priority,
        read_at=n.read_at,
        created_at=n.created_at,
    )


@router.post("/read-all")
def mark_all_read(ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, int]:
    return {"marked_read": service.mark_all_read(db, ctx)}
