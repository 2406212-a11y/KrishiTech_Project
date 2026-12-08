"""Reference data endpoints (API_SPECIFICATION.md §5) available from Phase 2.

Crop lifecycle classification is editable by admins here — no code change needed (assumption A10).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.modules.identity.deps import AuthContext, get_auth, request_meta, require_role
from app.modules.platform.audit import record
from app.modules.reference.models import Crop, District, State, Unit

router = APIRouter(tags=["reference"])

LifecycleType = Literal["annual_single_harvest", "annual_multi_harvest", "perennial"]


class StateOut(BaseModel):
    id: int
    name: str
    code: str
    is_active: bool


class DistrictOut(BaseModel):
    id: int
    state_id: int
    name: str
    former_names: list[str]


class UnitOut(BaseModel):
    id: int
    code: str
    name: str
    kind: str
    to_base: str | None
    display_decimals: int
    confirmed: bool


class CropOut(BaseModel):
    id: int
    name: str
    scientific_name: str | None
    category: str
    default_lifecycle_type: str
    allowed_lifecycle_types: list[str]
    lifecycle_note: str | None
    default_unit_code: str
    local_names: dict[str, str]
    is_active: bool


class CropLifecyclePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_lifecycle_type: LifecycleType | None = None
    allowed_lifecycle_types: list[LifecycleType] | None = Field(default=None, min_length=1, max_length=3)
    lifecycle_note: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _unique(self) -> CropLifecyclePatch:
        if self.allowed_lifecycle_types and len(set(self.allowed_lifecycle_types)) != len(
            self.allowed_lifecycle_types
        ):
            raise ValueError("allowed_lifecycle_types contains duplicates")
        return self


@router.get("/ref/states", response_model=list[StateOut])
def states(
    active_only: bool = False, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[StateOut]:
    stmt = select(State).order_by(State.name)
    if active_only:
        stmt = stmt.where(State.is_active.is_(True))
    return [StateOut(id=s.id, name=s.name, code=s.code, is_active=s.is_active) for s in db.scalars(stmt)]


@router.get("/ref/public/states", response_model=list[StateOut])
def public_states(db: Session = Depends(get_db)) -> list[StateOut]:
    """Active states for the public registration form."""
    rows = db.scalars(select(State).where(State.is_active.is_(True)).order_by(State.name))
    return [StateOut(id=s.id, name=s.name, code=s.code, is_active=s.is_active) for s in rows]


@router.get("/ref/public/districts", response_model=list[DistrictOut])
def public_districts(state: int = Query(...), db: Session = Depends(get_db)) -> list[DistrictOut]:
    """Districts of an active state, for the public registration form."""
    st = db.get(State, state)
    if st is None or not st.is_active:
        return []
    rows = db.scalars(select(District).where(District.state_id == state).order_by(District.name))
    return [DistrictOut(id=d.id, state_id=d.state_id, name=d.name, former_names=d.former_names) for d in rows]


@router.get("/ref/districts", response_model=list[DistrictOut])
def districts(
    state: int | None = None, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[DistrictOut]:
    stmt = select(District).order_by(District.name)
    if state is not None:
        stmt = stmt.where(District.state_id == state)
    return [
        DistrictOut(id=d.id, state_id=d.state_id, name=d.name, former_names=d.former_names)
        for d in db.scalars(stmt)
    ]


@router.get("/ref/units", response_model=list[UnitOut])
def units(
    kind: str | None = None, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[UnitOut]:
    stmt = select(Unit).order_by(Unit.kind, Unit.to_base)
    if kind:
        stmt = stmt.where(Unit.kind == kind)
    return [
        UnitOut(
            id=u.id,
            code=u.code,
            name=u.name,
            kind=u.kind,
            to_base=str(u.to_base) if u.to_base is not None else None,
            display_decimals=u.display_decimals,
            confirmed=u.confirmed,
        )
        for u in db.scalars(stmt)
    ]


def _crop_out(db: Session, c: Crop) -> CropOut:
    unit = db.get(Unit, c.default_unit_id)
    return CropOut(
        id=c.id,
        name=c.name,
        scientific_name=c.scientific_name,
        category=c.category,
        default_lifecycle_type=c.default_lifecycle_type,
        allowed_lifecycle_types=list(c.allowed_lifecycle_types),
        lifecycle_note=c.lifecycle_note,
        default_unit_code=unit.code if unit else "",
        local_names=c.local_names,
        is_active=c.is_active,
    )


@router.get("/ref/crops", response_model=list[CropOut])
def crops(_: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> list[CropOut]:
    return [
        _crop_out(db, c) for c in db.scalars(select(Crop).where(Crop.is_active.is_(True)).order_by(Crop.name))
    ]


@router.get("/ref/crops/{crop_id}", response_model=CropOut)
def crop(crop_id: int, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> CropOut:
    c = db.get(Crop, crop_id)
    if c is None:
        raise not_found("Crop not found.")
    return _crop_out(db, c)


@router.patch("/admin/crops/{crop_id}", response_model=CropOut)
def patch_crop(
    crop_id: int,
    data: CropLifecyclePatch,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> CropOut:
    """Change a crop's lifecycle classification. Applies to crop cycles created afterwards only."""
    c = db.get(Crop, crop_id)
    if c is None:
        raise not_found("Crop not found.")
    before = {
        "default_lifecycle_type": c.default_lifecycle_type,
        "allowed_lifecycle_types": list(c.allowed_lifecycle_types),
    }
    fields = data.model_dump(exclude_unset=True)
    allowed = fields.get("allowed_lifecycle_types", list(c.allowed_lifecycle_types))
    default = fields.get("default_lifecycle_type", c.default_lifecycle_type)
    if default not in allowed:
        raise AppError(
            422,
            "lifecycle_default_not_allowed",
            "The default lifecycle type must be one of the allowed types.",
        )
    for k, v in fields.items():
        setattr(c, k, v)
    record(
        db,
        "crop.update",
        actor_id=ctx.user.id,
        entity_type="crop",
        entity_id=c.id,
        changes={"before": before, "after": fields},
        meta=request_meta(request),
    )
    db.commit()
    return _crop_out(db, c)
