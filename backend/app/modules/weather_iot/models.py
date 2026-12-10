"""Weather and IoT sensor models (DATABASE_SCHEMA.md §8)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

DEVICE_STATUSES = ("registered", "active", "offline", "retired")
SENSOR_METRICS = ("soil_moisture_raw", "soil_temperature_c", "battery_v")
CALIBRATION_METHODS = ("gravimetric_two_point", "gravimetric_multi_point", "factory")
READING_QUALITIES = ("ok", "out_of_range", "clock_skew")
WEATHER_ALERT_TYPES = ("heavy_rain", "high_wind", "heat", "cold")
SENSOR_ALERT_TYPES = ("offline", "out_of_range", "moisture_threshold")


class WeatherLocation(Base):
    __tablename__ = "weather_location"
    __table_args__ = (UniqueConstraint("lat_grid", "lng_grid", name="uq_weather_location_grid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lat_grid: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    lng_grid: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)


class WeatherSnapshot(Base):
    __tablename__ = "weather_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("weather_location.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = created_at_col()
    current: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    hourly: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    daily: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class WeatherAlert(Base):
    __tablename__ = "weather_alert"
    __table_args__ = (check_in("alert_type", "alert_type", WEATHER_ALERT_TYPES),)

    id: Mapped[uuid.UUID] = uuid_pk()
    location_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("weather_location.id", ondelete="CASCADE"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False, server_default="moderate")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    official: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()


class SensorDevice(Base):
    __tablename__ = register_updated_at("sensor_device")
    __table_args__ = (check_in("status", "status", DEVICE_STATUSES),)

    id: Mapped[uuid.UUID] = uuid_pk()
    serial_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    model: Mapped[str] = mapped_column(Text, nullable=False, server_default="ESP32-Soil-v1")
    hardware_version: Mapped[str | None] = mapped_column(Text)
    firmware_version: Mapped[str | None] = mapped_column(Text)
    plot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("plot.id"))
    installed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    depth_cm: Mapped[int | None] = mapped_column(SmallInteger)
    position_note: Mapped[str | None] = mapped_column(Text)
    expected_interval_sec: Mapped[int] = mapped_column(Integer, nullable=False, server_default="900")
    token_hash: Mapped[bytes | None] = mapped_column(BYTEA, unique=True)
    token_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="registered")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class SensorCalibration(Base):
    __tablename__ = "sensor_calibration"
    __table_args__ = (
        check_in("metric", "metric", SENSOR_METRICS),
        check_in("method", "method", CALIBRATION_METHODS),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sensor_device.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metric: Mapped[str] = mapped_column(Text, nullable=False)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    coefficients: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    soil_type: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[datetime] = created_at_col()
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rmse: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = created_at_col()


class SensorReading(Base):
    __tablename__ = "sensor_reading"
    __table_args__ = (
        UniqueConstraint("device_id", "metric", "recorded_at", name="uq_sensor_reading_key"),
        check_in("metric", "metric", SENSOR_METRICS),
        check_in("quality", "quality", READING_QUALITIES),
        Index("ix_sensor_reading_device_metric_time", "device_id", "metric", text("recorded_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sensor_device.id", ondelete="CASCADE"), nullable=False
    )
    metric: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = created_at_col()
    raw_value: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    calibrated_value: Mapped[Decimal | None] = mapped_column(Numeric(8, 3))
    calibration_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sensor_calibration.id")
    )
    quality: Mapped[str] = mapped_column(Text, nullable=False, server_default="ok")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class SensorAlert(Base):
    __tablename__ = "sensor_alert"
    __table_args__ = (check_in("alert_type", "alert_type", SENSOR_ALERT_TYPES),)

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sensor_device.id", ondelete="CASCADE"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(Text, nullable=False)
    opened_at: Mapped[datetime] = created_at_col()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
