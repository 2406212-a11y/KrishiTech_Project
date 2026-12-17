"""Crop lifecycle, progress updates, tasks, harvest events, and produce lots (API_SPECIFICATION.md §7)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.reference.models import LIFECYCLE_TYPES, STAGES

LifecycleType = Literal["annual_single_harvest", "annual_multi_harvest", "perennial"]
StageType = Literal[
    "land_preparation",
    "sowing_transplanting",
    "germination",
    "vegetative",
    "flowering",
    "fruiting",
    "maturity",
    "harvesting",
    "completed",
]
CycleSeason = Literal["kharif", "rabi", "summer", "perennial", "other"]
SowingPrecision = Literal["day", "month", "year"]
EstablishmentMethod = Literal["direct_sowing", "transplanting", "planting", "ratoon", "other"]
CultivationMethod = Literal["conventional", "organic", "natural", "integrated", "other"]
TaskStatus = Literal["pending", "done", "skipped", "cancelled"]
TaskType = Literal[
    "stage_reminder", "activity", "farmer_created", "weather_alert", "harvest_reminder", "sensor_alert"
]


class CropCycleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plot_id: uuid.UUID
    crop_id: int
    variety_id: int | None = None
    variety_text: str | None = Field(default=None, max_length=120)
    lifecycle_type: LifecycleType | None = None
    lifecycle_note: str | None = Field(default=None, max_length=500)
    season: CycleSeason = "other"
    sowing_date: date
    sowing_date_precision: SowingPrecision = "day"
    transplanting_date: date | None = None
    plant_count: int | None = Field(default=None, gt=0)
    current_season_label: str | None = Field(default=None, max_length=40)
    establishment_method: EstablishmentMethod = "direct_sowing"
    cultivated_area: Decimal = Field(gt=0)
    area_unit_id: int
    cultivation_method: CultivationMethod = "conventional"
    expected_duration_days: int | None = Field(default=None, gt=0, le=3650)
    calendar_id: int | None = None
    expected_production_qty: Decimal | None = Field(default=None, gt=0)
    expected_production_unit_id: int | None = None
    notes: str | None = Field(default=None, max_length=1000)


class CropCyclePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variety_id: int | None = None
    variety_text: str | None = Field(default=None, max_length=120)
    season: CycleSeason | None = None
    transplanting_date: date | None = None
    plant_count: int | None = Field(default=None, gt=0)
    cultivation_method: CultivationMethod | None = None
    expected_duration_days: int | None = Field(default=None, gt=0, le=3650)
    expected_production_qty: Decimal | None = Field(default=None, gt=0)
    expected_production_unit_id: int | None = None
    notes: str | None = Field(default=None, max_length=1000)


class CycleStatusTransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["active", "abandoned", "close", "retire", "start_season"]
    season_label: str | None = Field(default=None, max_length=40)
    reason: str | None = Field(default=None, max_length=500)


class CropCycleOut(BaseModel):
    id: uuid.UUID
    farmer_id: uuid.UUID
    farm_id: uuid.UUID
    farm_name: str
    state_name: str = ""
    district_name: str = ""
    plot_id: uuid.UUID
    plot_name: str
    crop_id: int
    crop_name: str
    variety_id: int | None
    variety_text: str | None
    variety_name: str | None = None
    lifecycle_type: str
    lifecycle_note: str | None
    season: str
    sowing_date: date
    sowing_date_precision: str
    transplanting_date: date | None = None
    plant_count: int | None
    current_season_label: str | None
    establishment_method: str
    cultivated_area: Decimal
    area_unit_id: int
    area_unit_code: str
    area_ha: Decimal
    cultivation_method: str
    expected_duration_days: int | None
    duration_source: str | None
    calendar_id: int | None
    reported_stage: str | None
    reported_stage_at: datetime | None
    estimated_stage: str | None
    estimated_stage_basis: dict[str, Any]
    expected_production_qty: Decimal | None
    expected_production_unit_id: int | None
    harvested_quantity_base: Decimal
    harvested_base_kind: str | None
    status: str
    completed_at: datetime | None
    retired_at: datetime | None
    notes: str | None
    created_at: datetime


class ObservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=60)
    value: str | float | int
    unit: str | None = Field(default=None, max_length=30)


class ProgressUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    update_date: date | None = None
    season_label: str | None = Field(default=None, max_length=40)
    stage: StageType
    notes: str | None = Field(default=None, max_length=2000)
    observations: list[ObservationIn] = Field(default_factory=list)
    photo_media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1)
    source_channel: Literal["web", "whatsapp", "assistant"] = "web"


class ProgressUpdateOut(BaseModel):
    id: uuid.UUID
    crop_cycle_id: uuid.UUID
    update_date: date
    season_label: str | None
    stage: str
    notes: str | None
    observations: list[dict[str, Any]]
    source_channel: str
    corrects_update_id: uuid.UUID | None
    photo_media_ids: list[uuid.UUID]
    created_at: datetime


class HarvestEstimateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    season_label: str | None = Field(default=None, max_length=40)
    window_start: date
    window_end: date
    quantity_low: Decimal | None = Field(default=None, ge=0)
    quantity_high: Decimal | None = Field(default=None, ge=0)
    unit_id: int | None = None
    used_suggestion: bool = False


class HarvestWindowSuggestionOut(BaseModel):
    available: bool
    window_start: date | None = None
    window_end: date | None = None
    transplanting_date: date | None = None
    matched_variety: str | None = None
    matched_season: str | None = None
    matched_location: str | None = None
    days_min: int | None = None
    days_max: int | None = None
    source_label: str | None = None
    source_url: str | None = None
    note: str | None = None
    reason_unavailable: str | None = None


class HarvestEstimateOut(BaseModel):
    id: uuid.UUID
    crop_cycle_id: uuid.UUID
    season_label: str | None
    method: str
    window_start: date
    window_end: date
    quantity_low: Decimal | None
    quantity_high: Decimal | None
    unit_id: int | None
    basis: dict[str, Any]
    is_current: bool
    created_at: datetime


class HarvestLotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: Decimal = Field(gt=0)
    unit_id: int
    grade: str | None = Field(default=None, max_length=60)
    variety_text: str | None = Field(default=None, max_length=120)
    quality_notes: str | None = Field(default=None, max_length=500)
    storage_location: str | None = Field(default=None, max_length=200)
    photo_media_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1)


class HarvestEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    harvest_date: date
    harvest_end_date: date | None = None
    season_label: str | None = Field(default=None, max_length=40)
    unit_id: int | None = None
    is_final_harvest: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)
    source_channel: Literal["web", "whatsapp", "assistant"] = "web"
    lots: list[HarvestLotIn] = Field(min_length=1)


class VoidHarvestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=500)


class ProduceLotOut(BaseModel):
    id: uuid.UUID
    lot_code: str
    harvest_event_id: uuid.UUID
    crop_cycle_id: uuid.UUID
    crop_id: int
    crop_name: str
    variety_text: str | None
    season_label: str | None
    harvest_date: date
    actual_quantity: Decimal
    unit_id: int
    unit_code: str
    quantity_base: Decimal
    base_kind: str
    grade: str | None
    quality_notes: str | None
    storage_location: str | None
    reserved_quantity: Decimal
    dispatched_quantity: Decimal
    available_quantity: Decimal
    status: str
    photo_media_ids: list[uuid.UUID]
    created_at: datetime


class HarvestEventOut(BaseModel):
    id: uuid.UUID
    crop_cycle_id: uuid.UUID
    sequence_no: int
    season_label: str | None
    harvest_date: date
    harvest_end_date: date | None
    unit_id: int
    unit_code: str
    total_quantity_base: Decimal
    base_kind: str
    total_quantity: Decimal
    is_final_harvest: bool
    notes: str | None
    source_channel: str
    voided_at: datetime | None
    void_reason: str | None
    cycle_status: str
    lots: list[ProduceLotOut]
    created_at: datetime


class CropTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crop_cycle_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    task_type: TaskType = "farmer_created"
    due_date: date
    due_time: time | None = None
    remind_in_app: bool = True
    remind_whatsapp: bool = False


class CropTaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    due_date: date | None = None
    due_time: time | None = None
    status: TaskStatus | None = None
    snoozed_until: date | None = None


class CropTaskOut(BaseModel):
    id: uuid.UUID
    crop_cycle_id: uuid.UUID | None
    title: str
    description: str | None
    task_type: str
    due_date: date
    due_time: time | None
    status: str
    is_overdue: bool
    completed_at: datetime | None
    origin: str
    remind_in_app: bool
    remind_whatsapp: bool
    snoozed_until: date | None
    created_at: datetime


class CropCycleDetailOut(CropCycleOut):
    updates: list[ProgressUpdateOut]
    current_estimate: HarvestEstimateOut | None
    harvest_suggestion: HarvestWindowSuggestionOut
    tasks: list[CropTaskOut]
    harvest_events: list[HarvestEventOut]


class FarmerDashboardOut(BaseModel):
    active_cycles_count: int
    farms_count: int
    pending_tasks_count: int
    overdue_tasks_count: int
    available_lots_count: int
    active_cycles: list[CropCycleOut]
    upcoming_tasks: list[CropTaskOut]
    recent_lots: list[ProduceLotOut]


assert set(LIFECYCLE_TYPES) and set(STAGES)
