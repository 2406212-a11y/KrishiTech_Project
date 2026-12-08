"""Reference data (DATABASE_SCHEMA.md §4) needed from Phase 2.

Market reference tables (market, aliases, commodity, market_variety with its 'Unspecified' rows,
grade, unit_alias) arrive with the first market migration in Phase 5, as §12 requires.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col

LIFECYCLE_TYPES = ("annual_single_harvest", "annual_multi_harvest", "perennial")
CROP_CATEGORIES = ("cereal", "vegetable", "fruit", "plantation", "spice", "tuber", "pulse", "oilseed")
UNIT_KINDS = ("mass", "count", "area", "unconfirmed")
STAGES = (
    "land_preparation",
    "sowing_transplanting",
    "germination",
    "vegetative",
    "flowering",
    "fruiting",
    "maturity",
    "harvesting",
    "completed",
)


class State(Base):
    __tablename__ = "state"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    lgd_code: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class District(Base):
    __tablename__ = "district"
    __table_args__ = (
        UniqueConstraint("state_id", "name", name="uq_district_state_name"),
        UniqueConstraint("state_id", "id", name="uq_district_state_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("state.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    lgd_code: Mapped[str | None] = mapped_column(Text)
    former_names: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    centroid_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    centroid_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))


class Unit(Base):
    __tablename__ = "unit"
    __table_args__ = (
        check_in("kind", "kind", UNIT_KINDS),
        CheckConstraint(
            "(confirmed AND to_base IS NOT NULL AND to_base > 0 AND kind <> 'unconfirmed')"
            " OR (NOT confirmed AND kind = 'unconfirmed')",
            name="confirmed_has_factor",
        ),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    to_base: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))  # kg, pieces or hectares
    display_decimals: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="2")
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    source_note: Mapped[str | None] = mapped_column(Text)


class Crop(Base):
    __tablename__ = register_updated_at("crop")
    __table_args__ = (
        check_in("category", "category", CROP_CATEGORIES),
        check_in("default_lifecycle_type", "default_lifecycle_type", LIFECYCLE_TYPES),
        CheckConstraint(
            "allowed_lifecycle_types <@ "
            "ARRAY['annual_single_harvest','annual_multi_harvest','perennial']::text[]"
            " AND cardinality(allowed_lifecycle_types) >= 1",
            name="allowed_lifecycle_values",
        ),
        CheckConstraint("default_lifecycle_type = ANY(allowed_lifecycle_types)", name="default_is_allowed"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    local_names: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, server_default="{}")
    scientific_name: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    default_lifecycle_type: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_lifecycle_types: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    lifecycle_note: Mapped[str | None] = mapped_column(Text)
    default_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class CropVariety(Base):
    __tablename__ = register_updated_at("crop_variety")
    __table_args__ = (
        UniqueConstraint("crop_id", "name", name="uq_crop_variety_crop_name"),
        CheckConstraint(
            "(duration_min_days IS NULL AND duration_max_days IS NULL) OR "
            "(duration_source IS NOT NULL AND duration_min_days > 0"
            " AND duration_max_days >= duration_min_days)",
            name="duration_needs_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crop.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    duration_min_days: Mapped[int | None] = mapped_column(SmallInteger)
    duration_max_days: Mapped[int | None] = mapped_column(SmallInteger)
    duration_source: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class CropCalendar(Base):
    __tablename__ = register_updated_at("crop_calendar")
    __table_args__ = (
        check_in("season", "season", ("kharif", "rabi", "summer", "perennial", "any")),
        check_in("anchor", "anchor", ("days_after_sowing", "annual_season")),
        CheckConstraint(
            "(anchor = 'annual_season' AND season_start_month BETWEEN 1 AND 12"
            " AND season_start_day BETWEEN 1 AND 31)"
            " OR (anchor = 'days_after_sowing' AND season_start_month IS NULL AND season_start_day IS NULL)",
            name="season_start_matches_anchor",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crop_id: Mapped[int] = mapped_column(ForeignKey("crop.id"), nullable=False, index=True)
    variety_id: Mapped[int | None] = mapped_column(ForeignKey("crop_variety.id"))
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    season: Mapped[str] = mapped_column(Text, nullable=False)
    anchor: Mapped[str] = mapped_column(Text, nullable=False)
    season_start_month: Mapped[int | None] = mapped_column(SmallInteger)
    season_start_day: Mapped[int | None] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class CropCalendarStage(Base):
    __tablename__ = "crop_calendar_stage"
    __table_args__ = (
        check_in("stage", "stage", STAGES),
        UniqueConstraint("calendar_id", "stage", name="uq_crop_calendar_stage_calendar_stage"),
        CheckConstraint("start_day >= 0 AND end_day >= start_day", name="day_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    calendar_id: Mapped[int] = mapped_column(
        ForeignKey("crop_calendar.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    start_day: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    end_day: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class CropCalendarActivity(Base):
    __tablename__ = "crop_calendar_activity"
    __table_args__ = (
        check_in("stage", "stage", STAGES),
        CheckConstraint("recurrence_days IS NULL OR recurrence_days > 0", name="recurrence_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    calendar_id: Mapped[int] = mapped_column(
        ForeignKey("crop_calendar.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    day_offset: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    recurrence_days: Mapped[int | None] = mapped_column(SmallInteger)
