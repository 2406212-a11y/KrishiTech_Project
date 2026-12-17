"""Media upload, local/R2 storage handling, and EXIF stripping."""

from __future__ import annotations

import hashlib
import struct
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.integrations.providers import ObjectStorage, storage
from app.modules.identity.deps import AuthContext, ensure_owner
from app.modules.media.models import MediaAsset

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_DOC_TYPES = {"application/pdf", "text/csv", "application/vnd.ms-excel"}
ALLOWED_TYPES = ALLOWED_IMAGE_TYPES | ALLOWED_DOC_TYPES


def _get_storage() -> ObjectStorage:
    return storage(get_settings())


def strip_image_metadata(data: bytes, content_type: str) -> tuple[bytes, bool]:
    """Strip EXIF/GPS/comment metadata from JPEG and PNG images in pure Python."""
    ct = content_type.lower()
    if ct in ("image/jpeg", "image/jpg") and data.startswith(b"\xff\xd8"):
        out = bytearray(b"\xff\xd8")
        i = 2
        n = len(data)
        while i < n:
            if data[i] != 0xFF:
                out.extend(data[i:])
                break
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker == 0xD9:  # EOI
                out.extend(b"\xff\xd9")
                break
            if marker == 0xDA:  # SOS: copy rest of stream as-is
                out.extend(b"\xff\xda")
                out.extend(data[i:])
                break
            if marker == 0x00 or (0xD0 <= marker <= 0xD7):  # standalone
                out.extend(bytes([0xFF, marker]))
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            seg_end = i + seg_len
            # Drop APP1..APP15 (except APP0=0xE0 JFIF) and COM (0xFE)
            if (0xE1 <= marker <= 0xEF) or marker == 0xFE:
                i = seg_end
                continue
            out.extend(bytes([0xFF, marker]))
            out.extend(data[i:seg_end])
            i = seg_end
        return bytes(out), True

    if ct == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"):
        out = bytearray(data[:8])
        i = 8
        n = len(data)
        strip_chunks = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}
        while i + 8 <= n:
            length = struct.unpack(">I", data[i : i + 4])[0]
            ctype = data[i + 4 : i + 8]
            chunk_end = i + 12 + length
            if chunk_end > n:
                break
            if ctype not in strip_chunks:
                out.extend(data[i:chunk_end])
            i = chunk_end
            if ctype == b"IEND":
                break
        return bytes(out), True

    return data, False


def create_upload_url(
    db: Session, ctx: AuthContext, *, purpose: str, content_type: str, size_bytes: int
) -> tuple[MediaAsset, str, datetime, str]:
    if content_type.lower() not in ALLOWED_TYPES:
        raise AppError(422, "unsupported_media_type", "This file type is not supported.")
    s = get_settings()
    media_id = uuid.uuid4()
    ext = content_type.split("/")[-1].replace("jpeg", "jpg")
    key = f"{purpose}/{ctx.user.id}/{media_id}.{ext}"
    asset = MediaAsset(
        id=media_id,
        owner_user_id=ctx.user.id,
        purpose=purpose,
        storage_key=key,
        content_type=content_type.lower(),
        size_bytes=size_bytes,
        source_channel="web",
    )
    db.add(asset)
    db.commit()
    expires = datetime.now(UTC) + timedelta(minutes=15)
    return asset, f"/api/v1/media/{media_id}/upload", expires, s.storage_mode


def store_local_upload(db: Session, ctx: AuthContext, media_id: uuid.UUID, payload: bytes) -> MediaAsset:
    asset = db.get(MediaAsset, media_id)
    if asset is None or asset.deleted_at is not None:
        raise not_found("Media not found.")
    ensure_owner(asset.owner_user_id, ctx, admin_can_read=False)
    if not payload or len(payload) > 25 * 1024 * 1024:
        raise AppError(422, "invalid_media_size", "Uploaded file is empty or exceeds 25 MB.")
    _get_storage().put(asset.storage_key, payload, asset.content_type)
    asset.size_bytes = len(payload)
    db.commit()
    return asset


def complete_upload(db: Session, ctx: AuthContext, media_id: uuid.UUID) -> MediaAsset:
    asset = db.get(MediaAsset, media_id)
    if asset is None or asset.deleted_at is not None:
        raise not_found("Media not found.")
    ensure_owner(asset.owner_user_id, ctx, admin_can_read=False)
    st = _get_storage()
    if not st.exists(asset.storage_key):
        raise AppError(400, "upload_missing", "File has not been uploaded yet.")
    raw = st.get(asset.storage_key)
    cleaned, stripped = strip_image_metadata(raw, asset.content_type)
    if stripped and cleaned != raw:
        st.put(asset.storage_key, cleaned, asset.content_type)
    asset.size_bytes = len(cleaned)
    asset.sha256 = hashlib.sha256(cleaned).hexdigest()
    asset.exif_stripped = stripped
    db.commit()
    return asset


def get_media_asset(db: Session, ctx: AuthContext, media_id: uuid.UUID) -> MediaAsset:
    asset = db.get(MediaAsset, media_id)
    if asset is None or asset.deleted_at is not None:
        raise not_found("Media not found.")
    if not ctx.is_admin and asset.owner_user_id != ctx.user.id:
        from app.modules.procurement.photos import shared_with_buyers

        buyer = ctx.user.buyer_profile
        if buyer is None or buyer.verification_status != "verified" or not shared_with_buyers(db, asset):
            raise not_found("Media not found.")
    return asset


def soft_delete_media(db: Session, ctx: AuthContext, media_id: uuid.UUID) -> None:
    asset = db.get(MediaAsset, media_id)
    if asset is None or asset.deleted_at is not None:
        raise not_found("Media not found.")
    ensure_owner(asset.owner_user_id, ctx, admin_can_read=False)
    asset.deleted_at = datetime.now(UTC)
    db.commit()
