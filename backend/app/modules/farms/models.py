"""Farm and plot models (DATABASE_SCHEMA.md §5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

LOCATION_PRECISIONS = ("exact", "village", "district")
SOIL_TYPES = (
    "laterite",
    "alluvial",
    "black",
    "red",
    "sandy",
    "loamy",
    "clay",
    "coastal_saline",
    "unknown",
)
IRRIGATION_METHODS = ("rainfed", "drip", "sprinkler", "flood", "canal", "well", "other")


class Farm(Base):
    __tablename__ = register_updated_at("farm")
    __table_args__ = (
        UniqueConstraint("owner_id", "id", name="uq_farm_owner_id_id"),
        check_in("location_precision", "location_precision", LOCATION_PRECISIONS),
        ForeignKeyConstraint(
            ["state_id", "district_id"],
            ["district.state_id", "district.id"],
            name="fk_farm_district",
        ),
        CheckConstraint("total_area IS NULL OR total_area > 0", name="total_area_positive"),
        Index("ix_farm_owner_active", "owner_id", postgresql_where=text("archived_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    village: Mapped[str | None] = mapped_column(Text)
    taluka: Mapped[str | None] = mapped_column(Text)
    state_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("state.id"), nullable=False)
    district_id: Mapped[int] = mapped_column(nullable=False)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    location_precision: Mapped[str] = mapped_column(Text, nullable=False, server_default="district")
    total_area: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    area_unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    area_ha: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    notes: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    plots: Mapped[list[Plot]] = relationship(back_populates="farm", order_by="Plot.created_at")


class Plot(Base):
    __tablename__ = register_updated_at("plot")
    __table_args__ = (
        UniqueConstraint("farm_id", "id", name="uq_plot_farm_id_id"),
        check_in("soil_type", "soil_type", SOIL_TYPES),
        check_in("irrigation_method", "irrigation_method", IRRIGATION_METHODS),
        CheckConstraint("area > 0", name="area_positive"),
        Index("ix_plot_farm_active", "farm_id", postgresql_where=text("archived_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("farm.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    area: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    area_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    area_ha: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    soil_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="unknown")
    irrigation_method: Mapped[str] = mapped_column(Text, nullable=False, server_default="rainfed")
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    notes: Mapped[str | None] = mapped_column(Text)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    farm: Mapped[Farm] = relationship(back_populates="plots")
