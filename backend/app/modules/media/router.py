"""Media endpoints (API_SPECIFICATION.md §4)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import not_found
from app.integrations.providers import storage
from app.modules.identity.deps import AuthContext, get_auth
from app.modules.media import service
from app.modules.media.models import MediaAsset
from app.modules.media.schemas import MediaAssetOut, UploadUrlIn, UploadUrlOut

router = APIRouter(prefix="/media", tags=["media"])


def _to_out(a: MediaAsset) -> MediaAssetOut:
    return MediaAssetOut(
        id=a.id,
        purpose=a.purpose,
        content_type=a.content_type,
        size_bytes=a.size_bytes,
        sha256=a.sha256,
        exif_stripped=a.exif_stripped,
        source_channel=a.source_channel,
        created_at=a.created_at,
        view_url=f"/api/v1/media/{a.id}/content",
    )


@router.post("/upload-url", response_model=UploadUrlOut, status_code=status.HTTP_201_CREATED)
def request_upload_url(
    data: UploadUrlIn, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> UploadUrlOut:
    asset, url, expires, mode = service.create_upload_url(
        db, ctx, purpose=data.purpose, content_type=data.content_type, size_bytes=data.size_bytes
    )
    return UploadUrlOut(media_id=asset.id, upload_url=url, expires_at=expires, storage_mode=mode)


@router.put("/{media_id}/upload", response_model=MediaAssetOut)
async def upload_local_bytes(
    media_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> MediaAssetOut:
    payload = await request.body()
    asset = service.store_local_upload(db, ctx, media_id, payload)
    return _to_out(asset)


@router.post("/{media_id}/complete", response_model=MediaAssetOut)
def complete_upload(
    media_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> MediaAssetOut:
    return _to_out(service.complete_upload(db, ctx, media_id))


@router.get("/{media_id}", response_model=MediaAssetOut)
def get_media(
    media_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> MediaAssetOut:
    return _to_out(service.get_media_asset(db, ctx, media_id))


@router.get("/{media_id}/content")
def get_media_content(
    media_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    asset = service.get_media_asset(db, ctx, media_id)
    try:
        data = storage(get_settings()).get(asset.storage_key)
    except FileNotFoundError:
        raise not_found("Media file is no longer available.") from None
    return Response(
        content=data, media_type=asset.content_type, headers={"Cache-Control": "private, no-store"}
    )


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_media(
    media_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    service.soft_delete_media(db, ctx, media_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
