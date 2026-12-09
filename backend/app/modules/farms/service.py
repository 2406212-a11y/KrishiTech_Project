"""Farm and plot business logic."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.farms.models import Farm, Plot
from app.modules.farms.schemas import FarmCreate, FarmPatch, PlotCreate, PlotPatch
from app.modules.identity.deps import AuthContext, ensure_owner
from app.modules.platform.audit import RequestMeta, record
from app.modules.reference.models import District, Unit


def normalise_area_ha(db: Session, area: Decimal, unit_id: int) -> tuple[Decimal, Unit]:
    unit = db.get(Unit, unit_id)
    if unit is None or not unit.confirmed or unit.kind != "area" or unit.to_base is None:
        raise AppError(
            422,
            "invalid_area_unit",
            "Choose a confirmed area unit (hectare, acre, or guntha).",
            {"fields": [{"field": "area_unit_id", "message": "Must be a confirmed area unit."}]},
        )
    return (area * unit.to_base).quantize(Decimal("0.0001")), unit


def _check_district(db: Session, state_id: int, district_id: int) -> District:
    d = db.get(District, district_id)
    if d is None or d.state_id != state_id:
        raise AppError(
            422,
            "invalid_district",
            "Choose a valid district for the selected state.",
            {"fields": [{"field": "district_id", "message": "Unknown district for this state."}]},
        )
    return d


def list_farms(db: Session, ctx: AuthContext, *, include_archived: bool = False) -> list[Farm]:
    stmt = select(Farm).where(Farm.owner_id == ctx.user.id).order_by(Farm.created_at.desc())
    if not include_archived:
        stmt = stmt.where(Farm.archived_at.is_(None))
    return list(db.scalars(stmt))


def get_farm(db: Session, ctx: AuthContext, farm_id: uuid.UUID) -> Farm:
    farm = db.get(Farm, farm_id)
    if farm is None:
        raise not_found("Farm not found.")
    ensure_owner(farm.owner_id, ctx)
    return farm


def create_farm(db: Session, ctx: AuthContext, data: FarmCreate, meta: RequestMeta) -> Farm:
    _check_district(db, data.state_id, data.district_id)
    area_ha: Decimal | None = None
    if data.total_area is not None:
        if data.area_unit_id is None:
            raise AppError(422, "area_unit_required", "Select an area unit when entering total area.")
        area_ha, _ = normalise_area_ha(db, data.total_area, data.area_unit_id)

    farm = Farm(
        owner_id=ctx.user.id,
        name=data.name.strip(),
        village=data.village.strip() if data.village else None,
        taluka=data.taluka.strip() if data.taluka else None,
        state_id=data.state_id,
        district_id=data.district_id,
        lat=data.lat,
        lng=data.lng,
        location_precision=data.location_precision,
        total_area=data.total_area,
        area_unit_id=data.area_unit_id if data.total_area is not None else None,
        area_ha=area_ha,
        notes=data.notes,
    )
    db.add(farm)
    db.flush()
    record(
        db,
        "farm.create",
        actor_id=ctx.user.id,
        entity_type="farm",
        entity_id=farm.id,
        changes={"name": farm.name},
        meta=meta,
    )
    db.commit()
    return farm


def update_farm(
    db: Session, ctx: AuthContext, farm_id: uuid.UUID, data: FarmPatch, meta: RequestMeta
) -> Farm:
    farm = get_farm(db, ctx, farm_id)
    ensure_owner(farm.owner_id, ctx, admin_can_read=False)
    state_id = data.state_id if data.state_id is not None else farm.state_id
    district_id = data.district_id if data.district_id is not None else farm.district_id
    if data.state_id is not None or data.district_id is not None:
        _check_district(db, state_id, district_id)
        farm.state_id, farm.district_id = state_id, district_id

    for field in ("name", "village", "taluka", "lat", "lng", "location_precision", "notes"):
        val = getattr(data, field)
        if val is not None:
            setattr(farm, field, val.strip() if isinstance(val, str) else val)

    if data.total_area is not None or data.area_unit_id is not None:
        area = data.total_area if data.total_area is not None else farm.total_area
        unit_id = data.area_unit_id if data.area_unit_id is not None else farm.area_unit_id
        if area is not None:
            if unit_id is None:
                raise AppError(422, "area_unit_required", "Select an area unit when entering total area.")
            farm.area_ha, _ = normalise_area_ha(db, area, unit_id)
            farm.total_area, farm.area_unit_id = area, unit_id

    record(db, "farm.update", actor_id=ctx.user.id, entity_type="farm", entity_id=farm.id, meta=meta)
    db.commit()
    return farm


def archive_farm(db: Session, ctx: AuthContext, farm_id: uuid.UUID, meta: RequestMeta) -> Farm:
    farm = get_farm(db, ctx, farm_id)
    ensure_owner(farm.owner_id, ctx, admin_can_read=False)
    now = datetime.now(UTC)
    farm.archived_at = now
    for p in farm.plots:
        if p.archived_at is None:
            p.archived_at = now
    record(db, "farm.archive", actor_id=ctx.user.id, entity_type="farm", entity_id=farm.id, meta=meta)
    db.commit()
    return farm


def list_plots(
    db: Session, ctx: AuthContext, farm_id: uuid.UUID, *, include_archived: bool = False
) -> list[Plot]:
    farm = get_farm(db, ctx, farm_id)
    stmt = select(Plot).where(Plot.farm_id == farm.id).order_by(Plot.created_at)
    if not include_archived:
        stmt = stmt.where(Plot.archived_at.is_(None))
    return list(db.scalars(stmt))


def get_plot(db: Session, ctx: AuthContext, plot_id: uuid.UUID) -> Plot:
    plot = db.get(Plot, plot_id)
    if plot is None:
        raise not_found("Plot not found.")
    ensure_owner(plot.farm.owner_id, ctx)
    return plot


def create_plot(
    db: Session, ctx: AuthContext, farm_id: uuid.UUID, data: PlotCreate, meta: RequestMeta
) -> Plot:
    farm = get_farm(db, ctx, farm_id)
    ensure_owner(farm.owner_id, ctx, admin_can_read=False)
    if farm.archived_at is not None:
        raise AppError(409, "farm_archived", "Cannot add plots to an archived farm.")
    area_ha, _ = normalise_area_ha(db, data.area, data.area_unit_id)
    plot = Plot(
        farm_id=farm.id,
        name=data.name.strip(),
        area=data.area,
        area_unit_id=data.area_unit_id,
        area_ha=area_ha,
        soil_type=data.soil_type,
        irrigation_method=data.irrigation_method,
        lat=data.lat,
        lng=data.lng,
        notes=data.notes,
    )
    db.add(plot)
    db.flush()
    record(
        db,
        "plot.create",
        actor_id=ctx.user.id,
        entity_type="plot",
        entity_id=plot.id,
        changes={"farm_id": str(farm.id), "name": plot.name},
        meta=meta,
    )
    db.commit()
    return plot


def update_plot(
    db: Session, ctx: AuthContext, plot_id: uuid.UUID, data: PlotPatch, meta: RequestMeta
) -> Plot:
    plot = get_plot(db, ctx, plot_id)
    ensure_owner(plot.farm.owner_id, ctx, admin_can_read=False)
    for field in ("name", "soil_type", "irrigation_method", "lat", "lng", "notes"):
        val = getattr(data, field)
        if val is not None:
            setattr(plot, field, val.strip() if isinstance(val, str) else val)
    if data.area is not None or data.area_unit_id is not None:
        area = data.area if data.area is not None else plot.area
        unit_id = data.area_unit_id if data.area_unit_id is not None else plot.area_unit_id
        plot.area_ha, _ = normalise_area_ha(db, area, unit_id)
        plot.area, plot.area_unit_id = area, unit_id
    record(db, "plot.update", actor_id=ctx.user.id, entity_type="plot", entity_id=plot.id, meta=meta)
    db.commit()
    return plot


def archive_plot(db: Session, ctx: AuthContext, plot_id: uuid.UUID, meta: RequestMeta) -> Plot:
    plot = get_plot(db, ctx, plot_id)
    ensure_owner(plot.farm.owner_id, ctx, admin_can_read=False)
    plot.archived_at = datetime.now(UTC)
    record(db, "plot.archive", actor_id=ctx.user.id, entity_type="plot", entity_id=plot.id, meta=meta)
    db.commit()
    return plot
