"""Crop lifecycle, tasks, harvest events, produce lots, and farmer dashboard (API_SPECIFICATION.md §7)."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import not_found
from app.modules.crops import service
from app.modules.crops.models import (
    CropCycle,
    CropProgressUpdate,
    CropTask,
    HarvestEstimate,
    HarvestEvent,
    ProduceLot,
)
from app.modules.crops.schemas import (
    CropCycleCreate,
    CropCycleDetailOut,
    CropCycleOut,
    CropCyclePatch,
    CropTaskCreate,
    CropTaskOut,
    CropTaskPatch,
    CycleStatusTransitionIn,
    FarmerDashboardOut,
    HarvestEstimateIn,
    HarvestEstimateOut,
    HarvestEventIn,
    HarvestEventOut,
    ProduceLotOut,
    ProgressUpdateIn,
    ProgressUpdateOut,
    VoidHarvestIn,
)
from app.modules.farms.models import Farm, Plot
from app.modules.identity.deps import AuthContext, ensure_owner, request_meta, require_role
from app.modules.reference.models import Crop, District, State, Unit

router = APIRouter(tags=["crops"])
farmer_only = require_role("farmer")


def _cycle_out(c: CropCycle, db: Session) -> CropCycleOut:
    farm = db.get(Farm, c.farm_id)
    state = db.get(State, farm.state_id) if farm else None
    district = db.get(District, farm.district_id) if farm else None
    plot = db.get(Plot, c.plot_id)
    crop = db.get(Crop, c.crop_id)
    unit = db.get(Unit, c.area_unit_id)
    return CropCycleOut(
        id=c.id,
        farmer_id=c.farmer_id,
        farm_id=c.farm_id,
        farm_name=farm.name if farm else "",
        state_name=state.name if state else "",
        district_name=district.name if district else "",
        plot_id=c.plot_id,
        plot_name=plot.name if plot else "",
        crop_id=c.crop_id,
        crop_name=crop.name if crop else "",
        variety_id=c.variety_id,
        variety_text=c.variety_text,
        variety_name=service.effective_variety_name(db, c),
        lifecycle_type=c.lifecycle_type,
        lifecycle_note=c.lifecycle_note,
        season=c.season,
        sowing_date=c.sowing_date,
        sowing_date_precision=c.sowing_date_precision,
        transplanting_date=c.transplanting_date,
        plant_count=c.plant_count,
        current_season_label=c.current_season_label,
        establishment_method=c.establishment_method,
        cultivated_area=c.cultivated_area,
        area_unit_id=c.area_unit_id,
        area_unit_code=unit.code if unit else "",
        area_ha=c.area_ha,
        cultivation_method=c.cultivation_method,
        expected_duration_days=c.expected_duration_days,
        duration_source=c.duration_source,
        calendar_id=c.calendar_id,
        reported_stage=c.reported_stage,
        reported_stage_at=c.reported_stage_at,
        estimated_stage=c.estimated_stage,
        estimated_stage_basis=c.estimated_stage_basis,
        expected_production_qty=c.expected_production_qty,
        expected_production_unit_id=c.expected_production_unit_id,
        harvested_quantity_base=c.harvested_quantity_base,
        harvested_base_kind=c.harvested_base_kind,
        status=c.status,
        completed_at=c.completed_at,
        retired_at=c.retired_at,
        notes=c.notes,
        created_at=c.created_at,
    )


def _update_out(u: CropProgressUpdate) -> ProgressUpdateOut:
    return ProgressUpdateOut(
        id=u.id,
        crop_cycle_id=u.crop_cycle_id,
        update_date=u.update_date,
        season_label=u.season_label,
        stage=u.stage,
        notes=u.notes,
        observations=u.observations,
        source_channel=u.source_channel,
        corrects_update_id=u.corrects_update_id,
        photo_media_ids=[p.media_asset_id for p in u.photos],
        created_at=u.created_at,
    )


def _estimate_out(e: HarvestEstimate) -> HarvestEstimateOut:
    return HarvestEstimateOut(
        id=e.id,
        crop_cycle_id=e.crop_cycle_id,
        season_label=e.season_label,
        method=e.method,
        window_start=e.window_start,
        window_end=e.window_end,
        quantity_low=e.quantity_low,
        quantity_high=e.quantity_high,
        unit_id=e.unit_id,
        basis=e.basis,
        is_current=e.is_current,
        created_at=e.created_at,
    )


def _task_out(t: CropTask, today: date | None = None) -> CropTaskOut:
    ref_day = today or service.today_ist()
    return CropTaskOut(
        id=t.id,
        crop_cycle_id=t.crop_cycle_id,
        title=t.title,
        description=t.description,
        task_type=t.task_type,
        due_date=t.due_date,
        due_time=t.due_time,
        status=t.status,
        is_overdue=(t.status == "pending" and t.due_date < ref_day),
        completed_at=t.completed_at,
        origin=t.origin,
        remind_in_app=t.remind_in_app,
        remind_whatsapp=t.remind_whatsapp,
        snoozed_until=t.snoozed_until,
        created_at=t.created_at,
    )


def _lot_out(lot: ProduceLot, crops: dict[int, str], units: dict[int, str]) -> ProduceLotOut:
    return ProduceLotOut(
        id=lot.id,
        lot_code=lot.lot_code,
        harvest_event_id=lot.harvest_event_id,
        crop_cycle_id=lot.crop_cycle_id,
        crop_id=lot.crop_id,
        crop_name=crops.get(lot.crop_id, ""),
        variety_text=lot.variety_text,
        season_label=lot.season_label,
        harvest_date=lot.harvest_date,
        actual_quantity=lot.actual_quantity,
        unit_id=lot.unit_id,
        unit_code=units.get(lot.unit_id, ""),
        quantity_base=lot.quantity_base,
        base_kind=lot.base_kind,
        grade=lot.grade,
        quality_notes=lot.quality_notes,
        storage_location=lot.storage_location,
        reserved_quantity=lot.reserved_quantity,
        dispatched_quantity=lot.dispatched_quantity,
        available_quantity=lot.available_quantity,
        status=lot.status,
        photo_media_ids=[p.media_asset_id for p in lot.photos],
        created_at=lot.created_at,
    )


def _event_out(ev: HarvestEvent, cycle_status: str, db: Session) -> HarvestEventOut:
    crops = {c.id: c.name for c in db.scalars(select(Crop))}
    units = {u.id: u.code for u in db.scalars(select(Unit))}
    return HarvestEventOut(
        id=ev.id,
        crop_cycle_id=ev.crop_cycle_id,
        sequence_no=ev.sequence_no,
        season_label=ev.season_label,
        harvest_date=ev.harvest_date,
        harvest_end_date=ev.harvest_end_date,
        unit_id=ev.unit_id,
        unit_code=units.get(ev.unit_id, ""),
        total_quantity_base=ev.total_quantity_base,
        base_kind=ev.base_kind,
        total_quantity=ev.total_quantity,
        is_final_harvest=ev.is_final_harvest,
        notes=ev.notes,
        source_channel=ev.source_channel,
        voided_at=ev.voided_at,
        void_reason=ev.void_reason,
        cycle_status=cycle_status,
        lots=[_lot_out(lot, crops, units) for lot in ev.lots],
        created_at=ev.created_at,
    )


@router.get("/crop-cycles", response_model=list[CropCycleOut])
def list_cycles(
    status_filter: str | None = Query(default=None, alias="status"),
    crop: int | None = None,
    farm: uuid.UUID | None = None,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> list[CropCycleOut]:
    rows = service.list_crop_cycles(db, ctx, status=status_filter, crop_id=crop, farm_id=farm)
    return [_cycle_out(c, db) for c in rows]


@router.post("/crop-cycles", response_model=CropCycleOut, status_code=status.HTTP_201_CREATED)
def create_cycle(
    data: CropCycleCreate,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> CropCycleOut:
    return _cycle_out(service.create_crop_cycle(db, ctx, data, request_meta(request)), db)


@router.get("/crop-cycles/{cycle_id}", response_model=CropCycleDetailOut)
def get_cycle_detail(
    cycle_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> CropCycleDetailOut:
    c = service.get_crop_cycle(db, ctx, cycle_id)
    base = _cycle_out(c, db)
    updates = list(
        db.scalars(
            select(CropProgressUpdate)
            .where(CropProgressUpdate.crop_cycle_id == c.id)
            .order_by(CropProgressUpdate.update_date.desc(), CropProgressUpdate.created_at.desc())
        )
    )
    est = db.scalar(
        select(HarvestEstimate)
        .where(HarvestEstimate.crop_cycle_id == c.id, HarvestEstimate.is_current.is_(True))
        .order_by(HarvestEstimate.created_at.desc())
    )
    tasks = list(
        db.scalars(select(CropTask).where(CropTask.crop_cycle_id == c.id).order_by(CropTask.due_date))
    )
    events = list(
        db.scalars(
            select(HarvestEvent)
            .where(HarvestEvent.crop_cycle_id == c.id)
            .order_by(HarvestEvent.sequence_no.desc())
        )
    )
    today = service.today_ist()
    return CropCycleDetailOut(
        **base.model_dump(),
        updates=[_update_out(u) for u in updates],
        current_estimate=_estimate_out(est) if est else None,
        harvest_suggestion=service.suggest_harvest_window(db, c),
        tasks=[_task_out(t, today) for t in tasks],
        harvest_events=[_event_out(ev, c.status, db) for ev in events],
    )


@router.patch("/crop-cycles/{cycle_id}", response_model=CropCycleOut)
def patch_cycle(
    cycle_id: uuid.UUID,
    data: CropCyclePatch,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> CropCycleOut:
    return _cycle_out(service.update_crop_cycle(db, ctx, cycle_id, data, request_meta(request)), db)


@router.post("/crop-cycles/{cycle_id}/status", response_model=CropCycleOut)
def transition_cycle_status(
    cycle_id: uuid.UUID,
    data: CycleStatusTransitionIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> CropCycleOut:
    return _cycle_out(service.transition_cycle_status(db, ctx, cycle_id, data, request_meta(request)), db)


@router.get("/crop-cycles/{cycle_id}/updates", response_model=list[ProgressUpdateOut])
def list_updates(
    cycle_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> list[ProgressUpdateOut]:
    c = service.get_crop_cycle(db, ctx, cycle_id)
    rows = db.scalars(
        select(CropProgressUpdate)
        .where(CropProgressUpdate.crop_cycle_id == c.id)
        .order_by(CropProgressUpdate.update_date.desc(), CropProgressUpdate.created_at.desc())
    )
    return [_update_out(u) for u in rows]


@router.post(
    "/crop-cycles/{cycle_id}/updates", response_model=ProgressUpdateOut, status_code=status.HTTP_201_CREATED
)
def add_update(
    cycle_id: uuid.UUID,
    data: ProgressUpdateIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> ProgressUpdateOut:
    return _update_out(service.add_progress_update(db, ctx, cycle_id, data, request_meta(request)))


@router.post(
    "/crop-cycles/{cycle_id}/updates/{update_id}/correction",
    response_model=ProgressUpdateOut,
    status_code=status.HTTP_201_CREATED,
)
def correct_update(
    cycle_id: uuid.UUID,
    update_id: uuid.UUID,
    data: ProgressUpdateIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> ProgressUpdateOut:
    return _update_out(
        service.add_progress_update(
            db, ctx, cycle_id, data, request_meta(request), corrects_update_id=update_id
        )
    )


@router.get("/crop-cycles/{cycle_id}/harvest-estimates", response_model=list[HarvestEstimateOut])
def list_estimates(
    cycle_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> list[HarvestEstimateOut]:
    c = service.get_crop_cycle(db, ctx, cycle_id)
    rows = db.scalars(
        select(HarvestEstimate)
        .where(HarvestEstimate.crop_cycle_id == c.id)
        .order_by(HarvestEstimate.created_at.desc())
    )
    return [_estimate_out(e) for e in rows]


@router.post(
    "/crop-cycles/{cycle_id}/harvest-estimates",
    response_model=HarvestEstimateOut,
    status_code=status.HTTP_201_CREATED,
)
def add_estimate(
    cycle_id: uuid.UUID,
    data: HarvestEstimateIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> HarvestEstimateOut:
    return _estimate_out(service.add_harvest_estimate(db, ctx, cycle_id, data, request_meta(request)))


@router.get("/crop-cycles/{cycle_id}/harvest-events", response_model=list[HarvestEventOut])
def list_harvest_events(
    cycle_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> list[HarvestEventOut]:
    c = service.get_crop_cycle(db, ctx, cycle_id)
    rows = db.scalars(
        select(HarvestEvent)
        .where(HarvestEvent.crop_cycle_id == c.id)
        .order_by(HarvestEvent.sequence_no.desc())
    )
    return [_event_out(ev, c.status, db) for ev in rows]


@router.post(
    "/crop-cycles/{cycle_id}/harvest-events",
    response_model=HarvestEventOut,
    status_code=status.HTTP_201_CREATED,
)
def record_harvest_event(
    cycle_id: uuid.UUID,
    data: HarvestEventIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> HarvestEventOut:
    ev = service.record_harvest_event(db, ctx, cycle_id, data, request_meta(request))
    cycle = db.get(CropCycle, ev.crop_cycle_id)
    return _event_out(ev, cycle.status if cycle else "", db)


@router.get("/harvest-events/{event_id}", response_model=HarvestEventOut)
def get_harvest_event(
    event_id: uuid.UUID, ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> HarvestEventOut:
    ev = db.get(HarvestEvent, event_id)
    if ev is None:
        raise not_found("Harvest event not found.")
    ensure_owner(ev.farmer_id, ctx)
    cycle = db.get(CropCycle, ev.crop_cycle_id)
    return _event_out(ev, cycle.status if cycle else "", db)


@router.post("/harvest-events/{event_id}/void", response_model=HarvestEventOut)
def void_harvest_event(
    event_id: uuid.UUID,
    data: VoidHarvestIn,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> HarvestEventOut:
    ev = service.void_harvest_event(db, ctx, event_id, data.reason, request_meta(request))
    cycle = db.get(CropCycle, ev.crop_cycle_id)
    return _event_out(ev, cycle.status if cycle else "", db)


@router.get("/produce-lots", response_model=list[ProduceLotOut])
def list_produce_lots(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> list[ProduceLotOut]:
    stmt = (
        select(ProduceLot)
        .where(ProduceLot.farmer_id == ctx.user.id, ProduceLot.status != "discarded")
        .order_by(ProduceLot.harvest_date.desc(), ProduceLot.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(ProduceLot.status == status_filter)
    crops = {c.id: c.name for c in db.scalars(select(Crop))}
    units = {u.id: u.code for u in db.scalars(select(Unit))}
    return [_lot_out(lot, crops, units) for lot in db.scalars(stmt)]


@router.get("/tasks", response_model=list[CropTaskOut])
def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    due_before: date | None = None,
    cycle: uuid.UUID | None = None,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> list[CropTaskOut]:
    today = service.today_ist()
    rows = service.list_tasks(db, ctx, status=status_filter, due_before=due_before, cycle_id=cycle)
    return [_task_out(t, today) for t in rows]


@router.post("/tasks", response_model=CropTaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    data: CropTaskCreate,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> CropTaskOut:
    return _task_out(service.create_task(db, ctx, data, request_meta(request)))


@router.patch("/tasks/{task_id}", response_model=CropTaskOut)
def patch_task(
    task_id: uuid.UUID,
    data: CropTaskPatch,
    request: Request,
    ctx: AuthContext = Depends(farmer_only),
    db: Session = Depends(get_db),
) -> CropTaskOut:
    return _task_out(service.update_task(db, ctx, task_id, data, request_meta(request)))


@router.get("/dashboard/farmer", response_model=FarmerDashboardOut)
def farmer_dashboard(
    ctx: AuthContext = Depends(farmer_only), db: Session = Depends(get_db)
) -> FarmerDashboardOut:
    today = service.today_ist()
    farms_count = (
        db.scalar(select(func.count(Farm.id)).where(Farm.owner_id == ctx.user.id, Farm.archived_at.is_(None)))
        or 0
    )
    active_cycles = list(
        db.scalars(
            select(CropCycle)
            .where(
                CropCycle.farmer_id == ctx.user.id,
                CropCycle.archived_at.is_(None),
                CropCycle.status.in_(("planned", "active", "in_harvest", "in_production")),
            )
            .order_by(CropCycle.created_at.desc())
        )
    )
    pending_tasks = list(
        db.scalars(
            select(CropTask)
            .where(CropTask.farmer_id == ctx.user.id, CropTask.status == "pending")
            .order_by(CropTask.due_date)
        )
    )
    overdue_count = sum(1 for t in pending_tasks if t.due_date < today)
    lots = list(
        db.scalars(
            select(ProduceLot)
            .where(
                ProduceLot.farmer_id == ctx.user.id,
                ProduceLot.status.in_(("available", "partially_reserved")),
            )
            .order_by(ProduceLot.harvest_date.desc())
            .limit(10)
        )
    )
    crops = {c.id: c.name for c in db.scalars(select(Crop))}
    units = {u.id: u.code for u in db.scalars(select(Unit))}
    return FarmerDashboardOut(
        active_cycles_count=len(active_cycles),
        farms_count=int(farms_count),
        pending_tasks_count=len(pending_tasks),
        overdue_tasks_count=overdue_count,
        available_lots_count=len(lots),
        active_cycles=[_cycle_out(c, db) for c in active_cycles[:6]],
        upcoming_tasks=[_task_out(t, today) for t in pending_tasks[:8]],
        recent_lots=[_lot_out(lot, crops, units) for lot in lots[:6]],
    )
