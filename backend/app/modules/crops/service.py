"""Crop lifecycle, progress updates, tasks, harvest events, and produce lots business logic."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.crops.models import (
    CropCycle,
    CropProgressPhoto,
    CropProgressUpdate,
    CropTask,
    HarvestEstimate,
    HarvestEvent,
    ProduceLot,
    ProduceLotPhoto,
)
from app.modules.crops.schemas import (
    CropCycleCreate,
    CropCyclePatch,
    CropTaskCreate,
    CropTaskPatch,
    CycleStatusTransitionIn,
    HarvestEstimateIn,
    HarvestEventIn,
    HarvestWindowSuggestionOut,
    ProgressUpdateIn,
)
from app.modules.farms.models import Farm, Plot
from app.modules.farms.service import normalise_area_ha
from app.modules.identity.deps import AuthContext, ensure_owner
from app.modules.media.models import MediaAsset
from app.modules.platform.audit import RequestMeta, record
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

IST = ZoneInfo("Asia/Kolkata")


def today_ist() -> date:
    return datetime.now(IST).date()


def _validate_media_ids(
    db: Session,
    ctx: AuthContext,
    media_ids: list[uuid.UUID],
    *,
    expected_purpose: str | None = None,
    owner_user_id: uuid.UUID | None = None,
) -> None:
    if not media_ids:
        return
    rows = list(db.scalars(select(MediaAsset).where(MediaAsset.id.in_(media_ids))))
    found = {m.id: m for m in rows if m.deleted_at is None}
    expected_owner = owner_user_id or ctx.user.id
    for mid in media_ids:
        m = found.get(mid)
        if m is None or (not ctx.is_admin and m.owner_user_id != expected_owner):
            raise AppError(422, "invalid_media", "One or more attached photos could not be found.")
        if expected_purpose is not None and m.purpose != expected_purpose:
            raise AppError(422, "invalid_media_purpose", "Attached file must be a crop photo.")
        if expected_purpose is not None and m.sha256 is None:
            raise AppError(422, "incomplete_media_upload", "Photo upload has not been completed yet.")


def _pick_calendar(
    db: Session, crop_id: int, variety_id: int | None, state_id: int, season: str, calendar_id: int | None
) -> CropCalendar | None:
    if calendar_id is not None:
        cal = db.get(CropCalendar, calendar_id)
        if cal is None or cal.crop_id != crop_id or not cal.is_active:
            raise AppError(422, "invalid_calendar", "Selected crop calendar does not match this crop.")
        return cal

    cals = list(
        db.scalars(
            select(CropCalendar)
            .where(CropCalendar.crop_id == crop_id, CropCalendar.is_active.is_(True))
            .order_by(CropCalendar.version.desc())
        )
    )
    if not cals:
        return None
    # Prefer exact state + season/variety match
    scored = sorted(
        cals,
        key=lambda c: (
            c.variety_id == variety_id if variety_id is not None else c.variety_id is None,
            c.state_id == state_id,
            c.season == season,
        ),
        reverse=True,
    )
    return scored[0]


def _estimate_stage_from_calendar(
    db: Session, cal: CropCalendar | None, sowing_date: date
) -> tuple[str | None, dict[str, object]]:
    if cal is None:
        return None, {}
    stages = list(
        db.scalars(
            select(CropCalendarStage)
            .where(CropCalendarStage.calendar_id == cal.id)
            .order_by(CropCalendarStage.start_day)
        )
    )
    if not stages:
        return None, {}
    today = today_ist()
    if cal.anchor == "annual_season" and cal.season_start_month and cal.season_start_day:
        anchor_date = date(today.year, cal.season_start_month, cal.season_start_day)
        if anchor_date > today:
            anchor_date = date(today.year - 1, cal.season_start_month, cal.season_start_day)
        days = (today - anchor_date).days
    else:
        days = (today - sowing_date).days

    chosen = stages[0].stage if days <= 0 else stages[-1].stage
    for st in stages:
        if st.start_day <= days <= st.end_day:
            chosen = st.stage
            break
    return chosen, {"calendar_id": cal.id, "calendar_version": cal.version, "days_elapsed": days}


def _generate_calendar_tasks(db: Session, cycle: CropCycle, cal: CropCalendar) -> None:
    activities = list(
        db.scalars(select(CropCalendarActivity).where(CropCalendarActivity.calendar_id == cal.id))
    )
    for act in activities:
        due = cycle.sowing_date + timedelta(days=int(act.day_offset))
        db.add(
            CropTask(
                farmer_id=cycle.farmer_id,
                crop_cycle_id=cycle.id,
                title=act.title,
                description=act.description,
                task_type="activity",
                due_date=due,
                origin="calendar",
                origin_ref={"calendar_id": cal.id, "activity_id": act.id, "stage": act.stage},
            )
        )


def _validate_transplanting_date(transplanting_date: date | None) -> None:
    if transplanting_date is not None and transplanting_date > today_ist():
        raise AppError(
            422,
            "future_transplanting_date",
            "Transplanting date cannot be in the future.",
            {
                "fields": [
                    {"field": "transplanting_date", "message": "Transplanting date cannot be in the future."}
                ]
            },
        )


def create_crop_cycle(db: Session, ctx: AuthContext, data: CropCycleCreate, meta: RequestMeta) -> CropCycle:
    plot = db.get(Plot, data.plot_id)
    if plot is None or plot.archived_at is not None:
        raise not_found("Plot not found.")
    ensure_owner(plot.farm.owner_id, ctx, admin_can_read=False)

    crop = db.get(Crop, data.crop_id)
    if crop is None or not crop.is_active:
        raise AppError(422, "invalid_crop", "Select an active crop from the catalogue.")

    lifecycle = data.lifecycle_type or crop.default_lifecycle_type
    if lifecycle not in crop.allowed_lifecycle_types:
        raise AppError(
            422,
            "lifecycle_not_allowed",
            f"{crop.name} does not allow lifecycle '{lifecycle}'.",
        )

    variety: CropVariety | None = None
    if data.variety_id is not None:
        variety = db.get(CropVariety, data.variety_id)
        if variety is None or variety.crop_id != crop.id:
            raise AppError(422, "invalid_variety", "Selected variety does not belong to this crop.")

    _validate_transplanting_date(data.transplanting_date)
    area_ha, _ = normalise_area_ha(db, data.cultivated_area, data.area_unit_id)
    if area_ha > plot.area_ha:
        raise AppError(
            422,
            "area_exceeds_plot",
            "Cultivated area cannot exceed the plot area.",
            {"fields": [{"field": "cultivated_area", "message": f"Plot area is {plot.area_ha} ha."}]},
        )

    if data.expected_production_unit_id is not None:
        p_unit = db.get(Unit, data.expected_production_unit_id)
        if p_unit is None or not p_unit.confirmed or p_unit.kind not in ("mass", "count"):
            raise AppError(422, "invalid_unit", "Select a confirmed mass or count unit.")

    cal = _pick_calendar(db, crop.id, data.variety_id, plot.farm.state_id, data.season, data.calendar_id)
    est_stage, est_basis = _estimate_stage_from_calendar(db, cal, data.sowing_date)

    duration_days = data.expected_duration_days
    duration_source: str | None = "farmer" if duration_days else None
    if duration_days is None and variety and variety.duration_max_days:
        duration_days = variety.duration_max_days
        duration_source = "variety"
    elif duration_days is None and cal is not None:
        max_end = db.scalar(
            select(func.max(CropCalendarStage.end_day)).where(CropCalendarStage.calendar_id == cal.id)
        )
        if max_end:
            duration_days = int(max_end)
            duration_source = "calendar"

    initial_status = "planned" if data.sowing_date > today_ist() else "active"
    season_label = data.current_season_label
    if lifecycle == "perennial" and not season_label:
        yr = data.sowing_date.year
        season_label = f"{yr}-{str(yr + 1)[-2:]}"

    cycle = CropCycle(
        farmer_id=ctx.user.id,
        farm_id=plot.farm_id,
        plot_id=plot.id,
        crop_id=crop.id,
        variety_id=data.variety_id,
        variety_text=data.variety_text,
        lifecycle_type=lifecycle,
        lifecycle_note=data.lifecycle_note,
        season="perennial" if lifecycle == "perennial" and data.season == "other" else data.season,
        sowing_date=data.sowing_date,
        sowing_date_precision=data.sowing_date_precision,
        transplanting_date=data.transplanting_date,
        plant_count=data.plant_count,
        current_season_label=season_label,
        establishment_method=data.establishment_method,
        cultivated_area=data.cultivated_area,
        area_unit_id=data.area_unit_id,
        area_ha=area_ha,
        cultivation_method=data.cultivation_method,
        expected_duration_days=duration_days,
        duration_source=duration_source,
        calendar_id=cal.id if cal else None,
        estimated_stage=est_stage,
        estimated_stage_basis=est_basis,
        expected_production_qty=data.expected_production_qty,
        expected_production_unit_id=data.expected_production_unit_id,
        status=initial_status,
        notes=data.notes,
    )
    db.add(cycle)
    db.flush()

    if cal is not None:
        _generate_calendar_tasks(db, cycle, cal)

    if duration_days is not None:
        win_start = data.sowing_date + timedelta(days=max(1, duration_days - 10))
        win_end = data.sowing_date + timedelta(days=duration_days + 10)
        db.add(
            HarvestEstimate(
                crop_cycle_id=cycle.id,
                season_label=season_label if lifecycle == "perennial" else None,
                method="variety_duration" if duration_source == "variety" else "calendar",
                window_start=win_start,
                window_end=win_end,
                quantity_low=data.expected_production_qty,
                quantity_high=data.expected_production_qty,
                unit_id=data.expected_production_unit_id,
                basis={"duration_days": duration_days, "source": duration_source},
                created_by=ctx.user.id,
                is_current=True,
            )
        )

    record(
        db,
        "crop_cycle.create",
        actor_id=ctx.user.id,
        entity_type="crop_cycle",
        entity_id=cycle.id,
        changes={"crop_id": crop.id, "lifecycle_type": lifecycle},
        meta=meta,
    )
    db.commit()
    return cycle


def get_crop_cycle(db: Session, ctx: AuthContext, cycle_id: uuid.UUID) -> CropCycle:
    cycle = db.get(CropCycle, cycle_id)
    if cycle is None or cycle.archived_at is not None:
        raise not_found("Crop cycle not found.")
    ensure_owner(cycle.farmer_id, ctx)
    return cycle


def list_crop_cycles(
    db: Session,
    ctx: AuthContext,
    *,
    status: str | None = None,
    crop_id: int | None = None,
    farm_id: uuid.UUID | None = None,
) -> list[CropCycle]:
    stmt = (
        select(CropCycle)
        .where(CropCycle.farmer_id == ctx.user.id, CropCycle.archived_at.is_(None))
        .order_by(CropCycle.created_at.desc())
    )
    if status:
        stmt = stmt.where(CropCycle.status == status)
    if crop_id is not None:
        stmt = stmt.where(CropCycle.crop_id == crop_id)
    if farm_id is not None:
        stmt = stmt.where(CropCycle.farm_id == farm_id)
    return list(db.scalars(stmt))


def effective_variety_name(db: Session, cycle: CropCycle) -> str | None:
    """Return the effective variety name from catalogue variety or free-text."""
    if cycle.variety_id is not None:
        variety = db.get(CropVariety, cycle.variety_id)
        if variety is not None:
            return variety.name
    cleaned = (cycle.variety_text or "").strip()
    return cleaned or None


def update_crop_cycle(
    db: Session, ctx: AuthContext, cycle_id: uuid.UUID, data: CropCyclePatch, meta: RequestMeta
) -> CropCycle:
    cycle = get_crop_cycle(db, ctx, cycle_id)
    ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    if "transplanting_date" in data.model_fields_set:
        _validate_transplanting_date(data.transplanting_date)
        cycle.transplanting_date = data.transplanting_date
    if "variety_id" in data.model_fields_set and data.variety_id is not None:
        variety = db.get(CropVariety, data.variety_id)
        if variety is None or variety.crop_id != cycle.crop_id:
            raise AppError(422, "invalid_variety", "Selected variety does not belong to this crop.")
        cycle.variety_id = data.variety_id
    if "variety_text" in data.model_fields_set:
        cleaned = (data.variety_text or "").strip() or None
        cycle.variety_text = cleaned
        if "variety_id" not in data.model_fields_set and cycle.variety_id is not None:
            existing = db.get(CropVariety, cycle.variety_id)
            existing_norm = " ".join((existing.name if existing else "").strip().lower().split())
            new_norm = " ".join((cleaned or "").strip().lower().split())
            if not new_norm or new_norm != existing_norm:
                cycle.variety_id = None
    if data.season is not None:
        cycle.season = data.season
    for field in (
        "plant_count",
        "cultivation_method",
        "expected_duration_days",
        "expected_production_qty",
        "expected_production_unit_id",
        "notes",
    ):
        val = getattr(data, field)
        if val is not None:
            setattr(cycle, field, val)
    record(
        db, "crop_cycle.update", actor_id=ctx.user.id, entity_type="crop_cycle", entity_id=cycle.id, meta=meta
    )
    db.commit()
    return cycle


def suggest_harvest_window(db: Session, cycle: CropCycle) -> HarvestWindowSuggestionOut:
    """Return a sourced harvest-window suggestion when a reviewed rule matches."""
    if cycle.transplanting_date is None:
        return HarvestWindowSuggestionOut(
            available=False,
            reason_unavailable="Enter a transplanting date to check for a harvest-window suggestion.",
        )

    crop = db.get(Crop, cycle.crop_id)
    farm = db.get(Farm, cycle.farm_id)
    state = db.get(State, farm.state_id) if farm else None
    district = db.get(District, farm.district_id) if farm else None
    variety_name = effective_variety_name(db, cycle)
    normalized_variety = " ".join((variety_name or "").strip().lower().split())

    eligible = (
        crop is not None
        and crop.name.strip().lower() == "onion"
        and state is not None
        and state.name.strip().lower() == "maharashtra"
        and district is not None
        and district.name.strip().lower() == "akola"
        and cycle.season == "kharif"
        and normalized_variety == "bhima shubhra"
    )
    if not eligible:
        return HarvestWindowSuggestionOut(
            available=False,
            reason_unavailable=(
                "No reviewed harvest-window rule matches this crop, variety, district, and season."
            ),
        )

    return HarvestWindowSuggestionOut(
        available=True,
        window_start=cycle.transplanting_date + timedelta(days=110),
        window_end=cycle.transplanting_date + timedelta(days=115),
        transplanting_date=cycle.transplanting_date,
        matched_variety="Bhima Shubhra",
        matched_season="kharif",
        matched_location="Akola, Maharashtra",
        days_min=110,
        days_max=115,
        source_label="ICAR - Bhima Shubhra white onion (Kharif, Akola)",
        source_url="https://www.icar.gov.in/en/node/2135",
        note=(
            "Estimate based on 110-115 calendar days after transplanting. "
            "Confirm bulb maturity in the field before harvesting."
        ),
    )


def transition_cycle_status(
    db: Session, ctx: AuthContext, cycle_id: uuid.UUID, data: CycleStatusTransitionIn, meta: RequestMeta
) -> CropCycle:
    cycle = get_crop_cycle(db, ctx, cycle_id)
    ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    now = datetime.now(UTC)
    action = data.action
    old_status = cycle.status

    if action == "active":
        if cycle.status != "planned":
            raise AppError(
                409, "invalid_cycle_transition", f"Cannot activate a cycle in status '{cycle.status}'."
            )
        cycle.status = "active"
    elif action == "abandoned":
        if cycle.status in ("completed", "abandoned", "retired"):
            raise AppError(409, "invalid_cycle_transition", f"Cycle is already '{cycle.status}'.")
        cycle.status = "abandoned"
    elif action == "close":
        if cycle.lifecycle_type != "annual_multi_harvest" or cycle.status not in ("active", "in_harvest"):
            raise AppError(
                409,
                "invalid_cycle_transition",
                "Only active or in-harvest multi-harvest cycles can be closed.",
            )
        cycle.status = "completed"
        cycle.completed_at = now
    elif action == "retire":
        if cycle.lifecycle_type != "perennial" or cycle.status not in ("active", "in_production"):
            raise AppError(
                409,
                "invalid_cycle_transition",
                "Only active or in-production perennial cycles can be retired.",
            )
        cycle.status = "retired"
        cycle.retired_at = now
    elif action == "start_season":
        if cycle.lifecycle_type != "perennial" or cycle.status not in ("active", "in_production"):
            raise AppError(
                409,
                "invalid_cycle_transition",
                "Only perennial cycles in 'active' or 'in_production' can start a season.",
            )
        if not data.season_label:
            raise AppError(422, "season_label_required", "Provide a season label (e.g. 2026-27).")
        cycle.current_season_label = data.season_label.strip()
        cycle.status = "in_production"

    record(
        db,
        "crop_cycle.status",
        actor_id=ctx.user.id,
        entity_type="crop_cycle",
        entity_id=cycle.id,
        changes={"from": old_status, "to": cycle.status, "action": action, "reason": data.reason},
        meta=meta,
    )
    db.commit()
    return cycle


def add_progress_update(
    db: Session,
    ctx: AuthContext,
    cycle_id: uuid.UUID,
    data: ProgressUpdateIn,
    meta: RequestMeta,
    *,
    corrects_update_id: uuid.UUID | None = None,
) -> CropProgressUpdate:
    cycle = get_crop_cycle(db, ctx, cycle_id)
    ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    _validate_media_ids(
        db,
        ctx,
        data.photo_media_ids,
        expected_purpose="crop_photo",
        owner_user_id=cycle.farmer_id,
    )

    if corrects_update_id is not None:
        orig = db.get(CropProgressUpdate, corrects_update_id)
        if orig is None or orig.crop_cycle_id != cycle.id:
            raise not_found("Original progress update not found.")

    upd = CropProgressUpdate(
        crop_cycle_id=cycle.id,
        author_user_id=ctx.user.id,
        update_date=data.update_date or today_ist(),
        season_label=data.season_label
        or (cycle.current_season_label if cycle.lifecycle_type == "perennial" else None),
        stage=data.stage,
        notes=data.notes,
        observations=[o.model_dump() for o in data.observations],
        source_channel=data.source_channel,
        corrects_update_id=corrects_update_id,
    )
    for mid in data.photo_media_ids:
        upd.photos.append(CropProgressPhoto(media_asset_id=mid))
    db.add(upd)

    cycle.reported_stage = data.stage
    cycle.reported_stage_at = datetime.now(UTC)

    record(
        db,
        "crop_progress.add",
        actor_id=ctx.user.id,
        entity_type="crop_cycle",
        entity_id=cycle.id,
        changes={"stage": data.stage},
        meta=meta,
    )
    db.commit()
    return upd


def add_harvest_estimate(
    db: Session, ctx: AuthContext, cycle_id: uuid.UUID, data: HarvestEstimateIn, meta: RequestMeta
) -> HarvestEstimate:
    cycle = get_crop_cycle(db, ctx, cycle_id)
    ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    if data.window_end < data.window_start:
        raise AppError(422, "invalid_window", "Harvest window end must be on or after start.")
    if (
        data.quantity_low is not None
        and data.quantity_high is not None
        and data.quantity_high < data.quantity_low
    ):
        raise AppError(422, "invalid_quantity_range", "High estimate must be >= low estimate.")
    if data.unit_id is not None:
        u = db.get(Unit, data.unit_id)
        if u is None or not u.confirmed or u.kind not in ("mass", "count"):
            raise AppError(422, "invalid_unit", "Select a confirmed mass or count unit.")

    season_lbl = data.season_label or (
        cycle.current_season_label if cycle.lifecycle_type == "perennial" else None
    )
    prev_est = db.scalar(
        select(HarvestEstimate)
        .where(
            HarvestEstimate.crop_cycle_id == cycle.id,
            func.coalesce(HarvestEstimate.season_label, "") == (season_lbl or ""),
            HarvestEstimate.is_current.is_(True),
        )
        .order_by(HarvestEstimate.created_at.desc())
    )
    dates_only = (
        "quantity_low" not in data.model_fields_set
        and "quantity_high" not in data.model_fields_set
        and "unit_id" not in data.model_fields_set
    )
    qty_low = prev_est.quantity_low if dates_only and prev_est is not None else data.quantity_low
    qty_high = prev_est.quantity_high if dates_only and prev_est is not None else data.quantity_high
    unit_id = prev_est.unit_id if dates_only and prev_est is not None else data.unit_id

    db.execute(
        update(HarvestEstimate)
        .where(
            HarvestEstimate.crop_cycle_id == cycle.id,
            func.coalesce(HarvestEstimate.season_label, "") == (season_lbl or ""),
            HarvestEstimate.is_current.is_(True),
        )
        .values(is_current=False)
    )
    est = HarvestEstimate(
        crop_cycle_id=cycle.id,
        season_label=season_lbl,
        method="farmer_entered",
        window_start=data.window_start,
        window_end=data.window_end,
        quantity_low=qty_low,
        quantity_high=qty_high,
        unit_id=unit_id,
        basis={"entered_by": "farmer", "from_suggestion": data.used_suggestion},
        created_by=ctx.user.id,
        is_current=True,
    )
    db.add(est)
    record(
        db,
        "harvest_estimate.add",
        actor_id=ctx.user.id,
        entity_type="crop_cycle",
        entity_id=cycle.id,
        meta=meta,
    )
    db.commit()
    return est


def _confirmed_lot_unit(db: Session, unit_id: int) -> Unit:
    u = db.get(Unit, unit_id)
    if u is None or not u.confirmed or u.to_base is None or u.kind not in ("mass", "count"):
        raise AppError(422, "unit_not_confirmed", "Produce lots must use a confirmed mass or count unit.")
    return u


def record_harvest_event(
    db: Session, ctx: AuthContext, cycle_id: uuid.UUID, data: HarvestEventIn, meta: RequestMeta
) -> HarvestEvent:
    cycle = get_crop_cycle(db, ctx, cycle_id)
    ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    if cycle.status in ("completed", "abandoned", "retired"):
        raise AppError(409, "invalid_cycle_transition", f"Cannot record harvest on a '{cycle.status}' cycle.")
    if data.harvest_end_date and data.harvest_end_date < data.harvest_date:
        raise AppError(422, "invalid_harvest_dates", "Harvest end date must be on or after harvest date.")

    season_label = data.season_label or (
        cycle.current_season_label if cycle.lifecycle_type == "perennial" else None
    )
    if cycle.lifecycle_type == "perennial" and not season_label:
        raise AppError(422, "season_label_required", "Season label is required for perennial harvest events.")

    lot_units: list[Unit] = []
    for lot_in in data.lots:
        _validate_media_ids(db, ctx, lot_in.photo_media_ids)
        lot_units.append(_confirmed_lot_unit(db, lot_in.unit_id))

    kinds = {u.kind for u in lot_units}
    if len(kinds) > 1:
        raise AppError(
            422,
            "incompatible_units",
            "All lots in a harvest event must share the same unit kind (mass or count).",
        )
    base_kind = kinds.pop()

    if cycle.harvested_base_kind is not None and cycle.harvested_base_kind != base_kind:
        raise AppError(
            422,
            "incompatible_units",
            f"Cycle already has harvests in '{cycle.harvested_base_kind}'; cannot mix with '{base_kind}'.",
        )

    display_unit = _confirmed_lot_unit(db, data.unit_id or lot_units[0].id)
    if display_unit.kind != base_kind:
        raise AppError(422, "incompatible_units", "Event display unit must match the lots' unit kind.")

    if cycle.lifecycle_type == "perennial":
        is_final = False
    elif cycle.lifecycle_type == "annual_single_harvest":
        is_final = True if data.is_final_harvest is None else data.is_final_harvest
    else:
        is_final = bool(data.is_final_harvest)

    max_seq = db.scalar(
        select(func.max(HarvestEvent.sequence_no)).where(HarvestEvent.crop_cycle_id == cycle.id)
    )
    seq = int(max_seq or 0) + 1

    total_base = Decimal("0")
    lot_rows: list[ProduceLot] = []
    for lot_in, unit in zip(data.lots, lot_units, strict=True):
        assert unit.to_base is not None
        qty_base = (lot_in.quantity * unit.to_base).quantize(Decimal("0.001"))
        total_base += qty_base
        code = f"LOT-{data.harvest_date.year}-{uuid.uuid4().hex[:6].upper()}"
        lot = ProduceLot(
            lot_code=code,
            crop_cycle_id=cycle.id,
            farmer_id=cycle.farmer_id,
            crop_id=cycle.crop_id,
            variety_text=lot_in.variety_text or cycle.variety_text,
            season_label=season_label,
            harvest_date=data.harvest_date,
            actual_quantity=lot_in.quantity,
            unit_id=unit.id,
            quantity_base=qty_base,
            base_kind=base_kind,
            grade=lot_in.grade,
            quality_notes=lot_in.quality_notes,
            storage_location=lot_in.storage_location,
        )
        for mid in lot_in.photo_media_ids:
            lot.photos.append(ProduceLotPhoto(media_asset_id=mid))
        lot_rows.append(lot)

    assert display_unit.to_base is not None
    total_display = (total_base / display_unit.to_base).quantize(Decimal("0.001"))

    event = HarvestEvent(
        crop_cycle_id=cycle.id,
        farmer_id=cycle.farmer_id,
        sequence_no=seq,
        season_label=season_label,
        harvest_date=data.harvest_date,
        harvest_end_date=data.harvest_end_date,
        unit_id=display_unit.id,
        total_quantity_base=total_base,
        base_kind=base_kind,
        total_quantity=total_display,
        is_final_harvest=is_final,
        notes=data.notes,
        source_channel=data.source_channel,
        recorded_by=ctx.user.id,
    )
    event.lots.extend(lot_rows)
    db.add(event)

    cycle.harvested_quantity_base = (cycle.harvested_quantity_base or Decimal("0")) + total_base
    cycle.harvested_base_kind = base_kind

    if cycle.lifecycle_type == "perennial":
        cycle.status = "in_production"
        if season_label:
            cycle.current_season_label = season_label
    elif is_final:
        cycle.status = "completed"
        cycle.completed_at = datetime.now(UTC)
    else:
        cycle.status = "in_harvest"

    db.flush()
    # Notify buyers with open orders on this cycle (never changes order status).
    from app.modules.identity.models import BuyerProfile
    from app.modules.notifications.service import notify
    from app.modules.procurement.models import ProcurementOrder

    open_orders = list(
        db.scalars(
            select(ProcurementOrder).where(
                ProcurementOrder.crop_cycle_id == cycle.id,
                ProcurementOrder.status.in_(("confirmed", "partially_allocated")),
            )
        )
    )
    for ord_row in open_orders:
        bp = db.get(BuyerProfile, ord_row.buyer_profile_id)
        if bp:
            notify(
                db,
                user_id=bp.user_id,
                type="harvest_recorded",
                title=f"New harvest recorded for {ord_row.order_number}",
                body=f"Farmer recorded {total_display} {display_unit.code} across {len(lot_rows)} lot(s).",
                entity_type="procurement_order",
                entity_id=ord_row.id,
            )

    record(
        db,
        "harvest_event.record",
        actor_id=ctx.user.id,
        entity_type="harvest_event",
        entity_id=event.id,
        changes={
            "cycle_id": str(cycle.id),
            "lots": len(lot_rows),
            "total_quantity_base": str(total_base),
            "cycle_status": cycle.status,
        },
        meta=meta,
    )
    db.commit()
    return event


def void_harvest_event(
    db: Session, ctx: AuthContext, event_id: uuid.UUID, reason: str, meta: RequestMeta
) -> HarvestEvent:
    event = db.get(HarvestEvent, event_id)
    if event is None:
        raise not_found("Harvest event not found.")
    ensure_owner(event.farmer_id, ctx, admin_can_read=False)
    if event.voided_at is not None:
        raise AppError(409, "already_voided", "This harvest event has already been voided.")

    for lot in event.lots:
        if lot.reserved_quantity > 0 or lot.dispatched_quantity > 0:
            raise AppError(
                409,
                "harvest_event_has_allocations",
                "Cannot void a harvest event whose produce lots have order allocations.",
            )

    event.voided_at = datetime.now(UTC)
    event.void_reason = reason.strip()
    for lot in event.lots:
        lot.status = "discarded"

    cycle = db.get(CropCycle, event.crop_cycle_id)
    assert cycle is not None
    cycle.harvested_quantity_base = max(
        Decimal("0"), (cycle.harvested_quantity_base or Decimal("0")) - event.total_quantity_base
    )

    other_active = db.scalar(
        select(func.count(HarvestEvent.id)).where(
            HarvestEvent.crop_cycle_id == cycle.id,
            HarvestEvent.id != event.id,
            HarvestEvent.voided_at.is_(None),
        )
    )
    if not other_active:
        cycle.harvested_base_kind = None

    if cycle.status == "completed" and event.is_final_harvest:
        cycle.completed_at = None
        if cycle.lifecycle_type == "annual_single_harvest" and not other_active:
            cycle.status = "active"
        else:
            cycle.status = "in_harvest" if other_active else "active"

    record(
        db,
        "harvest_event.void",
        actor_id=ctx.user.id,
        entity_type="harvest_event",
        entity_id=event.id,
        changes={"reason": event.void_reason, "cycle_status": cycle.status},
        meta=meta,
    )
    db.commit()
    return event


def list_tasks(
    db: Session,
    ctx: AuthContext,
    *,
    status: str | None = None,
    due_before: date | None = None,
    cycle_id: uuid.UUID | None = None,
) -> list[CropTask]:
    stmt = (
        select(CropTask)
        .where(CropTask.farmer_id == ctx.user.id)
        .order_by(CropTask.due_date, CropTask.created_at)
    )
    if status:
        stmt = stmt.where(CropTask.status == status)
    if due_before:
        stmt = stmt.where(CropTask.due_date <= due_before)
    if cycle_id:
        stmt = stmt.where(CropTask.crop_cycle_id == cycle_id)
    return list(db.scalars(stmt))


def create_task(db: Session, ctx: AuthContext, data: CropTaskCreate, meta: RequestMeta) -> CropTask:
    if data.crop_cycle_id is not None:
        cycle = get_crop_cycle(db, ctx, data.crop_cycle_id)
        ensure_owner(cycle.farmer_id, ctx, admin_can_read=False)
    task = CropTask(
        farmer_id=ctx.user.id,
        crop_cycle_id=data.crop_cycle_id,
        title=data.title.strip(),
        description=data.description,
        task_type=data.task_type,
        due_date=data.due_date,
        due_time=data.due_time,
        origin="farmer",
        remind_in_app=data.remind_in_app,
        remind_whatsapp=data.remind_whatsapp,
    )
    db.add(task)
    db.flush()
    record(db, "task.create", actor_id=ctx.user.id, entity_type="crop_task", entity_id=task.id, meta=meta)
    db.commit()
    return task


def update_task(
    db: Session, ctx: AuthContext, task_id: uuid.UUID, data: CropTaskPatch, meta: RequestMeta
) -> CropTask:
    task = db.get(CropTask, task_id)
    if task is None:
        raise not_found("Task not found.")
    ensure_owner(task.farmer_id, ctx, admin_can_read=False)
    for field in ("title", "description", "due_date", "due_time", "snoozed_until"):
        val = getattr(data, field)
        if val is not None:
            setattr(task, field, val.strip() if isinstance(val, str) else val)
    if data.status is not None:
        task.status = data.status
        task.completed_at = datetime.now(UTC) if data.status == "done" else None
    record(db, "task.update", actor_id=ctx.user.id, entity_type="crop_task", entity_id=task.id, meta=meta)
    db.commit()
    return task
