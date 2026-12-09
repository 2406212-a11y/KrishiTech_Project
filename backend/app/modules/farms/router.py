"""Farm and plot endpoints (API_SPECIFICATION.md §6)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.farms import service
from app.modules.farms.models import Farm, Plot
from app.modules.farms.schemas import FarmCreate, FarmOut, FarmPatch, PlotCreate, PlotOut, PlotPatch
from app.modules.identity.deps import AuthContext, request_meta, require_role
from app.modules.reference.models import District, State, Unit

router = APIRouter(tags=["farms"])
farmer_only = require_role("farmer")


def _unit_codes(db: Session) -> dict[int, str]:
    return {u.id: u.code for u in db.scalars(select(Unit))}


def _plot_out(p: Plot, units: dict[int, str]) -> PlotOut:
    return PlotOut(
        id=p.id,
        farm_id=p.farm_id,
        name=p.name,
        area=p.area,
        area_unit_id=p.area_unit_id,
        area_unit_code=units.get(p.area_unit_id, ""),
        area_ha=p.area_ha,
        soil_type=p.soil_type,
        irrigation_method=p.irrigation_method,
        lat=p.lat,
        lng=p.lng,
        notes=p.notes,
        archived_at=p.archived_at,
        created_at=p.created_at,
    )


def _farm_out(
    f: Farm, db: Session, units: dict[int, str] | None = None, *, include_plots: bool = True
) -> FarmOut:
    u_map = units or _unit_codes(db)
    st = db.get(State, f.state_id)
    dt = db.get(District, f.district_id)
    plots = [_plot_out(p, u_map) for p in f.plots if p.archived_at is None] if include_plots else []
    return FarmOut(
        id=f.id,
        owner_id=f.owner_id,
        name=f.name,
        village=f.village,
        taluka=f.taluka,
        state_id=f.state_id,
        district_id=f.district_id,
        state_name=st.name if st else "",
        district_name=dt.name if dt else "",
        lat=f.lat,
        lng=f.lng,
        location_precision=f.location_precision,
        total_area=f.total_area,
        area_unit_id=f.area_unit_id,
        area_unit_code=u_map.get(f.area_unit_id) if f.area_unit_id else None,
        area_ha=f.area_ha,
        notes=f.notes,
        archived_at=f.archived_at,
        created_at=f.created_at,
        plots=plots,
    )


@router.get("/farms", response_model=list[FarmOut])
def list_farms(
    include_archived: bool = False,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> list[FarmOut]:
    units = _unit_codes(db)
    return [_farm_out(f, db, units) for f in service.list_farms(db, ctx, include_archived=include_archived)]


@router.post("/farms", response_model=FarmOut, status_code=status.HTTP_201_CREATED)
def create_farm(
    data: FarmCreate,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> FarmOut:
    farm = service.create_farm(db, ctx, data, request_meta(request))
    return _farm_out(farm, db)


@router.get("/farms/{farm_id}", response_model=FarmOut)
def get_farm(
    farm_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> FarmOut:
    return _farm_out(service.get_farm(db, ctx, farm_id), db)


@router.patch("/farms/{farm_id}", response_model=FarmOut)
def patch_farm(
    farm_id: uuid.UUID,
    data: FarmPatch,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> FarmOut:
    return _farm_out(service.update_farm(db, ctx, farm_id, data, request_meta(request)), db)


@router.post("/farms/{farm_id}/archive", response_model=FarmOut)
def archive_farm(
    farm_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> FarmOut:
    return _farm_out(service.archive_farm(db, ctx, farm_id, request_meta(request)), db)


@router.get("/farms/{farm_id}/plots", response_model=list[PlotOut])
def list_plots(
    farm_id: uuid.UUID,
    include_archived: bool = False,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> list[PlotOut]:
    units = _unit_codes(db)
    return [
        _plot_out(p, units) for p in service.list_plots(db, ctx, farm_id, include_archived=include_archived)
    ]


@router.post("/farms/{farm_id}/plots", response_model=PlotOut, status_code=status.HTTP_201_CREATED)
def create_plot(
    farm_id: uuid.UUID,
    data: PlotCreate,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> PlotOut:
    plot = service.create_plot(db, ctx, farm_id, data, request_meta(request))
    return _plot_out(plot, _unit_codes(db))


@router.get("/plots/{plot_id}", response_model=PlotOut)
def get_plot(
    plot_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> PlotOut:
    return _plot_out(service.get_plot(db, ctx, plot_id), _unit_codes(db))


@router.patch("/plots/{plot_id}", response_model=PlotOut)
def patch_plot(
    plot_id: uuid.UUID,
    data: PlotPatch,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> PlotOut:
    return _plot_out(service.update_plot(db, ctx, plot_id, data, request_meta(request)), _unit_codes(db))


@router.post("/plots/{plot_id}/archive", response_model=PlotOut)
def archive_plot(
    plot_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> PlotOut:
    return _plot_out(service.archive_plot(db, ctx, plot_id, request_meta(request)), _unit_codes(db))
