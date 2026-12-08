"""Audit helper: append-only records of security-relevant and admin actions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.modules.platform.models import AuditLog


@dataclass(frozen=True)
class RequestMeta:
    ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def record(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    actor_type: str = "user",
    entity_type: str | None = None,
    entity_id: object = None,
    changes: dict[str, Any] | None = None,
    meta: RequestMeta | None = None,
) -> None:
    m = meta or RequestMeta()
    db.add(
        AuditLog(
            actor_user_id=actor_id,
            actor_type=actor_type,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            changes=changes or {},
            ip=m.ip,
            user_agent=(m.user_agent or "")[:400] or None,
            request_id=m.request_id,
        )
    )
