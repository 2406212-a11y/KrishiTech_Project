"""Media upload and metadata schemas (API_SPECIFICATION.md §4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MediaPurpose = Literal[
    "crop_photo",
    "lot_photo",
    "verification_doc",
    "import_file",
    "knowledge_doc",
    "tts_audio",
    "backup",
]


class UploadUrlIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: MediaPurpose
    content_type: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(gt=0, le=25 * 1024 * 1024)


class UploadUrlOut(BaseModel):
    media_id: uuid.UUID
    upload_url: str
    expires_at: datetime
    storage_mode: str


class MediaAssetOut(BaseModel):
    id: uuid.UUID
    purpose: str
    content_type: str
    size_bytes: int
    sha256: str | None
    exif_stripped: bool
    source_channel: str
    created_at: datetime
    view_url: str
