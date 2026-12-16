"""Crop lifecycle, progress updates, tasks, harvest events, and produce lots (DATABASE_SCHEMA.md §5, §6)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk
from app.modules.reference.models import LIFECYCLE_TYPES, STAGES

CYCLE_SEASONS = ("kharif", "rabi", "summer", "perennial", "other")
SOWING_PRECISIONS = ("day", "month", "year")
ESTABLISHMENT_METHODS = ("direct_sowing", "transplanting", "planting", "ratoon", "other")
CULTIVATION_METHODS = ("conventional", "organic", "natural", "integrated", "other")
DURATION_SOURCES = ("calendar", "variety", "farmer")
CYCLE_STATUSES = ("planned", "active", "in_harvest", "in_production", "completed", "abandoned", "retired")
TASK_TYPES = (
    "stage_reminder",
    "activity",
    "farmer_created",
    "weather_alert",
    "harvest_reminder",
    "sensor_alert",
)
TASK_STATUSES = ("pending", "done", "skipped", "cancelled")
TASK_ORIGINS = ("calendar", "weather", "sensor", "system", "farmer", "assistant")
ESTIMATE_METHODS = ("farmer_entered", "calendar", "variety_duration", "stage_adjusted")
SOURCE_CHANNELS = ("web", "whatsapp", "assistant")
LOT_STATUSES = ("available", "partially_reserved", "fully_reserved", "depleted", "discarded")
BASE_KINDS = ("mass", "count")


class CropCycle(Base):
    __tablename__ = register_updated_at("crop_cycle")
    __table_args__ = (
        UniqueConstraint("farmer_id", "id", name="uq_crop_cycle_farmer_id_id"),
        ForeignKeyConstraint(
            ["farmer_id", "farm_id"],
            ["farm.owner_id", "farm.id"],
            name="fk_crop_cycle_farm",
        ),
        ForeignKeyConstraint(
            ["farm_id", "plot_id"],
            ["plot.farm_id", "plot.id"],
            name="fk_crop_cycle_plot",
        ),
        check_in("lifecycle_type", "lifecycle_type", LIFECYCLE_TYPES),
        check_in("season", "season", CYCLE_SEASONS),
        check_in("sowing_date_precision", "sowing_date_precision", SOWING_PRECISIONS),
        check_in("establishment_method", "establishment_method", ESTABLISHMENT_METHODS),
        check_in("cultivation_method", "cultivation_method", CULTIVATION_METHODS),
        check_in("status", "status", CYCLE_STATUSES),
        CheckConstraint("cultivated_area > 0", name="cultivated_area_positive"),
        CheckConstraint("harvested_quantity_base >= 0", name="harvested_non_negative"),
        CheckConstraint(
            "harvested_base_kind IS NULL OR harvested_base_kind IN ('mass', 'count')",
            name="harvested_base_kind",
        ),
        CheckConstraint(
            "duration_source IS NULL OR duration_source IN ('calendar', 'variety', 'farmer')",
            name="duration_source",
        ),
        CheckConstraint(
            "reported_stage IS NULL OR reported_stage IN ("
            "'land_preparation','sowing_transplanting','germination','vegetative',"
            "'flowering','fruiting','maturity','harvesting','completed')",
            name="reported_stage",
        ),
        CheckConstraint(
            "estimated_stage IS NULL OR estimated_stage IN ("
            "'land_preparation','sowing_transplanting','germination','vegetative',"
            "'flowering','fruiting','maturity','harvesting','completed')",
            name="estimated_stage",
        ),
        Index("ix_crop_cycle_farmer_status", "farmer_id", "status"),
        Index("ix_crop_cycle_plot_sowing", "plot_id", text("sowing_date DESC")),
        Index("ix_crop_cycle_crop_status", "crop_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    farm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plot_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    variety_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("crop_variety.id"))
    variety_text: Mapped[str | None] = mapped_column(Text)
    lifecycle_type: Mapped[str] = mapped_column(Text, nullable=False)
    lifecycle_note: Mapped[str | None] = mapped_column(Text)
    season: Mapped[str] = mapped_column(Text, nullable=False, server_default="other")
    sowing_date: Mapped[date] = mapped_column(Date, nullable=False)
    sowing_date_precision: Mapped[str] = mapped_column(Text, nullable=False, server_default="day")
    transplanting_date: Mapped[date | None] = mapped_column(Date)
    plant_count: Mapped[int | None] = mapped_column(Integer)
    current_season_label: Mapped[str | None] = mapped_column(Text)
    establishment_method: Mapped[str] = mapped_column(Text, nullable=False, server_default="direct_sowing")
    cultivated_area: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    area_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    cultivation_method: Mapped[str] = mapped_column(Text, nullable=False, server_default="conventional")
    expected_duration_days: Mapped[int | None] = mapped_column(Integer)
    duration_source: Mapped[str | None] = mapped_column(Text)
    calendar_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("crop_calendar.id"))
    reported_stage: Mapped[str | None] = mapped_column(Text)
    reported_stage_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    estimated_stage: Mapped[str | None] = mapped_column(Text)
    estimated_stage_basis: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    expected_production_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    expected_production_unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    harvested_quantity_base: Mapped[Decimal] = mapped_column(
        Numeric(16, 3), nullable=False, server_default="0"
    )
    harvested_base_kind: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class CropProgressUpdate(Base):
    __tablename__ = "crop_progress_update"
    __table_args__ = (
        check_in("stage", "stage", STAGES),
        check_in("source_channel", "source_channel", SOURCE_CHANNELS),
        Index("ix_crop_progress_update_cycle_date", "crop_cycle_id", text("update_date DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    crop_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_cycle.id", ondelete="CASCADE"), nullable=False
    )
    author_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    update_date: Mapped[date] = mapped_column(Date, nullable=False)
    season_label: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    observations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    source_channel: Mapped[str] = mapped_column(Text, nullable=False, server_default="web")
    corrects_update_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_progress_update.id")
    )
    created_at: Mapped[datetime] = created_at_col()

    photos: Mapped[list[CropProgressPhoto]] = relationship(
        back_populates="update", cascade="all, delete-orphan"
    )


class CropProgressPhoto(Base):
    __tablename__ = "crop_progress_photo"

    update_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_progress_update.id", ondelete="CASCADE"), primary_key=True
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id"), primary_key=True
    )
    caption: Mapped[str | None] = mapped_column(Text)

    update: Mapped[CropProgressUpdate] = relationship(back_populates="photos")


class CropTask(Base):
    __tablename__ = register_updated_at("crop_task")
    __table_args__ = (
        check_in("task_type", "task_type", TASK_TYPES),
        check_in("status", "status", TASK_STATUSES),
        check_in("origin", "origin", TASK_ORIGINS),
        Index("ix_crop_task_farmer_status_due", "farmer_id", "status", "due_date"),
        Index(
            "uq_crop_task_calendar_activity",
            "crop_cycle_id",
            text("(origin_ref->>'activity_id')"),
            "due_date",
            unique=True,
            postgresql_where=text("origin = 'calendar' AND origin_ref ? 'activity_id'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_cycle.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    task_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="farmer_created")
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_time: Mapped[time | None] = mapped_column(Time)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="farmer")
    origin_ref: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    remind_in_app: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    remind_whatsapp: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class HarvestEstimate(Base):
    __tablename__ = "harvest_estimate"
    __table_args__ = (
        check_in("method", "method", ESTIMATE_METHODS),
        CheckConstraint("window_end >= window_start", name="window_order"),
        CheckConstraint(
            "quantity_low IS NULL OR quantity_low >= 0",
            name="quantity_low_non_negative",
        ),
        CheckConstraint(
            "quantity_high IS NULL OR quantity_low IS NULL OR quantity_high >= quantity_low",
            name="quantity_range",
        ),
        Index(
            "uq_harvest_estimate_current",
            "crop_cycle_id",
            text("coalesce(season_label, '')"),
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    crop_cycle_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crop_cycle.id", ondelete="CASCADE"), nullable=False
    )
    season_label: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    window_start: Mapped[date] = mapped_column(Date, nullable=False)
    window_end: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_low: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    quantity_high: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = created_at_col()


class HarvestEvent(Base):
    __tablename__ = "harvest_event"
    __table_args__ = (
        UniqueConstraint("crop_cycle_id", "id", name="uq_harvest_event_cycle_id_id"),
        UniqueConstraint("crop_cycle_id", "sequence_no", name="uq_harvest_event_cycle_seq"),
        ForeignKeyConstraint(
            ["farmer_id", "crop_cycle_id"],
            ["crop_cycle.farmer_id", "crop_cycle.id"],
            name="fk_harvest_event_cycle",
        ),
        check_in("base_kind", "base_kind", BASE_KINDS),
        check_in("source_channel", "source_channel", SOURCE_CHANNELS),
        CheckConstraint(
            "harvest_end_date IS NULL OR harvest_end_date >= harvest_date", name="end_after_start"
        ),
        CheckConstraint("total_quantity_base > 0", name="total_quantity_positive"),
        Index("ix_harvest_event_cycle_date", "crop_cycle_id", text("harvest_date DESC")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    crop_cycle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    farmer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    season_label: Mapped[str | None] = mapped_column(Text)
    harvest_date: Mapped[date] = mapped_column(Date, nullable=False)
    harvest_end_date: Mapped[date | None] = mapped_column(Date)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    total_quantity_base: Mapped[Decimal] = mapped_column(Numeric(16, 3), nullable=False)
    base_kind: Mapped[str] = mapped_column(Text, nullable=False)
    total_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    is_final_harvest: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
    source_channel: Mapped[str] = mapped_column(Text, nullable=False, server_default="web")
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()

    lots: Mapped[list[ProduceLot]] = relationship(back_populates="harvest_event")


class ProduceLot(Base):
    __tablename__ = register_updated_at("produce_lot")
    __table_args__ = (
        ForeignKeyConstraint(
            ["crop_cycle_id", "harvest_event_id"],
            ["harvest_event.crop_cycle_id", "harvest_event.id"],
            name="fk_produce_lot_harvest_event",
        ),
        check_in("base_kind", "base_kind", BASE_KINDS),
        check_in("status", "status", LOT_STATUSES),
        CheckConstraint("actual_quantity > 0", name="actual_quantity_positive"),
        CheckConstraint("quantity_base > 0", name="quantity_base_positive"),
        CheckConstraint("reserved_quantity >= 0 AND dispatched_quantity >= 0", name="allocated_non_negative"),
        CheckConstraint(
            "reserved_quantity + dispatched_quantity <= actual_quantity", name="allocated_within_actual"
        ),
        Index("ix_produce_lot_farmer_status", "farmer_id", "status"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    lot_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    harvest_event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    crop_cycle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    farmer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id"), nullable=False)
    variety_text: Mapped[str | None] = mapped_column(Text)
    season_label: Mapped[str | None] = mapped_column(Text)
    harvest_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(16, 3), nullable=False)
    base_kind: Mapped[str] = mapped_column(Text, nullable=False)
    grade: Mapped[str | None] = mapped_column(Text)
    quality_notes: Mapped[str | None] = mapped_column(Text)
    storage_location: Mapped[str | None] = mapped_column(Text)
    reserved_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, server_default="0")
    dispatched_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="available")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    harvest_event: Mapped[HarvestEvent] = relationship(back_populates="lots")
    photos: Mapped[list[ProduceLotPhoto]] = relationship(back_populates="lot", cascade="all, delete-orphan")

    @property
    def available_quantity(self) -> Decimal:
        return self.actual_quantity - self.reserved_quantity - self.dispatched_quantity


class ProduceLotPhoto(Base):
    __tablename__ = "produce_lot_photo"

    lot_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("produce_lot.id", ondelete="CASCADE"), primary_key=True
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id"), primary_key=True
    )
    caption: Mapped[str | None] = mapped_column(Text)

    lot: Mapped[ProduceLot] = relationship(back_populates="photos")
