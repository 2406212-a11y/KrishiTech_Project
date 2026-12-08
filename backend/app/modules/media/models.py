"""Media assets (DATABASE_SCHEMA.md §3). Files live in R2 / local storage; rows hold metadata only."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, uuid_pk

MEDIA_PURPOSES = (
    "crop_photo",
    "lot_photo",
    "verification_doc",
    "import_file",
    "knowledge_doc",
    "tts_audio",
    "backup",
)
CHANNELS = ("web", "whatsapp", "system")


class MediaAsset(Base):
    __tablename__ = "media_asset"
    __table_args__ = (
        check_in("purpose", "purpose", MEDIA_PURPOSES),
        check_in("source_channel", "source_channel", CHANNELS),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), index=True
    )
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str | None] = mapped_column(Text)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    variants: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    source_channel: Mapped[str] = mapped_column(Text, nullable=False, server_default="web")
    exif_stripped: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
