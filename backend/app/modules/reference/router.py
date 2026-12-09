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
from app.modules.reference.models import (
    Crop,
    CropCalendar,
    CropCalendarActivity,
    CropCalendarStage,
    CropVariety,
    District,
    State,
    Unit,
)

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


class VarietyOut(BaseModel):
    id: int
    crop_id: int
    name: str
    duration_min_days: int | None
    duration_max_days: int | None
    duration_source: str | None


class CalendarStageIn(BaseModel):
    stage: str
    start_day: int = Field(ge=0)
    end_day: int = Field(ge=0)


class CalendarActivityIn(BaseModel):
    stage: str
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    day_offset: int = Field(ge=0)
    recurrence_days: int | None = Field(default=None, gt=0)


class CalendarCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crop_id: int
    variety_id: int | None = None
    state_id: int | None = None
    season: Literal["kharif", "rabi", "summer", "perennial", "any"] = "any"
    anchor: Literal["days_after_sowing", "annual_season"] = "days_after_sowing"
    season_start_month: int | None = Field(default=None, ge=1, le=12)
    season_start_day: int | None = Field(default=None, ge=1, le=31)
    name: str = Field(min_length=1, max_length=200)
    source_title: str = Field(min_length=1, max_length=300)
    source_url: str | None = None
    stages: list[CalendarStageIn] = Field(default_factory=list)
    activities: list[CalendarActivityIn] = Field(default_factory=list)


class CalendarOut(BaseModel):
    id: int
    crop_id: int
    variety_id: int | None
    state_id: int | None
    season: str
    anchor: str
    name: str
    source_title: str
    source_url: str | None
    version: int
    is_active: bool


@router.get("/ref/crops/{crop_id}/varieties", response_model=list[VarietyOut])
def crop_varieties(
    crop_id: int, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[VarietyOut]:
    rows = db.scalars(
        select(CropVariety)
        .where(CropVariety.crop_id == crop_id, CropVariety.is_active.is_(True))
        .order_by(CropVariety.name)
    )
    return [
        VarietyOut(
            id=v.id,
            crop_id=v.crop_id,
            name=v.name,
            duration_min_days=v.duration_min_days,
            duration_max_days=v.duration_max_days,
            duration_source=v.duration_source,
        )
        for v in rows
    ]


@router.get("/ref/crops/{crop_id}/calendars", response_model=list[CalendarOut])
def crop_calendars(
    crop_id: int, _: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[CalendarOut]:
    rows = db.scalars(
        select(CropCalendar)
        .where(CropCalendar.crop_id == crop_id, CropCalendar.is_active.is_(True))
        .order_by(CropCalendar.version.desc())
    )
    return [
        CalendarOut(
            id=c.id,
            crop_id=c.crop_id,
            variety_id=c.variety_id,
            state_id=c.state_id,
            season=c.season,
            anchor=c.anchor,
            name=c.name,
            source_title=c.source_title,
            source_url=c.source_url,
            version=c.version,
            is_active=c.is_active,
        )
        for c in rows
    ]


@router.post("/admin/calendars", response_model=CalendarOut, status_code=201)
def create_calendar(
    data: CalendarCreate,
    request: Request,
    ctx: AuthContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> CalendarOut:
    if db.get(Crop, data.crop_id) is None:
        raise not_found("Crop not found.")
    cal = CropCalendar(
        crop_id=data.crop_id,
        variety_id=data.variety_id,
        state_id=data.state_id,
        season=data.season,
        anchor=data.anchor,
        season_start_month=data.season_start_month if data.anchor == "annual_season" else None,
        season_start_day=data.season_start_day if data.anchor == "annual_season" else None,
        name=data.name,
        source_title=data.source_title,
        source_url=data.source_url,
    )
    db.add(cal)
    db.flush()
    for st in data.stages:
        db.add(
            CropCalendarStage(calendar_id=cal.id, stage=st.stage, start_day=st.start_day, end_day=st.end_day)
        )
    for act in data.activities:
        db.add(
            CropCalendarActivity(
                calendar_id=cal.id,
                stage=act.stage,
                title=act.title,
                description=act.description,
                day_offset=act.day_offset,
                recurrence_days=act.recurrence_days,
            )
        )
    record(
        db,
        "calendar.create",
        actor_id=ctx.user.id,
        entity_type="crop_calendar",
        entity_id=cal.id,
        meta=request_meta(request),
    )
    db.commit()
    return CalendarOut(
        id=cal.id,
        crop_id=cal.crop_id,
        variety_id=cal.variety_id,
        state_id=cal.state_id,
        season=cal.season,
        anchor=cal.anchor,
        name=cal.name,
        source_title=cal.source_title,
        source_url=cal.source_url,
        version=cal.version,
        is_active=cal.is_active,
    )
