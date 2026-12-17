"""Validate explicit crop photo selections and current buyer access."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.crops.models import CropProgressPhoto, CropProgressUpdate
from app.modules.media.models import MediaAsset
from app.modules.procurement.models import CropAvailability


def cycle_photos(db: Session, cycle_id: uuid.UUID, owner_id: uuid.UUID) -> list[MediaAsset]:
    return list(
        db.scalars(
            select(MediaAsset)
            .join(CropProgressPhoto, CropProgressPhoto.media_asset_id == MediaAsset.id)
            .join(CropProgressUpdate, CropProgressUpdate.id == CropProgressPhoto.update_id)
            .where(
                CropProgressUpdate.crop_cycle_id == cycle_id,
                MediaAsset.owner_user_id == owner_id,
                MediaAsset.purpose == "crop_photo",
                MediaAsset.deleted_at.is_(None),
                MediaAsset.sha256.is_not(None),
                MediaAsset.content_type.in_(("image/jpeg", "image/jpg", "image/png")),
            )
            .distinct()
            .order_by(MediaAsset.created_at.desc(), MediaAsset.id)
        )
    )


def validate_selection(
    db: Session, cycle_id: uuid.UUID, owner_id: uuid.UUID, selected: list[uuid.UUID]
) -> list[str]:
    allowed = {photo.id for photo in cycle_photos(db, cycle_id, owner_id)}
    if not set(selected).issubset(allowed):
        raise AppError(422, "invalid_shared_photo", "Select completed photos from this crop cycle.")
    return list(dict.fromkeys(str(photo_id) for photo_id in selected))


def shared_with_buyers(db: Session, asset: MediaAsset) -> bool:
    listings = db.scalars(
        select(CropAvailability).where(
            CropAvailability.farmer_id == asset.owner_user_id,
            CropAvailability.status == "published",
            CropAvailability.show_photos.is_(True),
            CropAvailability.shared_photo_ids.contains([str(asset.id)]),
        )
    )
    return any(
        asset.id in {p.id for p in cycle_photos(db, listing.crop_cycle_id, listing.farmer_id)}
        for listing in listings
    )
