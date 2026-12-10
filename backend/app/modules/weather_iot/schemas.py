"""Weather and IoT sensor Pydantic schemas (API_SPECIFICATION.md §10)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SensorMetric = Literal["soil_moisture_raw", "soil_temperature_c", "battery_v"]
CalibrationMethod = Literal["gravimetric_two_point", "gravimetric_multi_point", "factory"]


class SensorCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    serial_number: str = Field(min_length=2, max_length=80)
    model: str = "ESP32-Soil-v1"
    plot_id: uuid.UUID | None = None
    depth_cm: int | None = Field(default=None, gt=0, le=500)
    expected_interval_sec: int = Field(default=900, gt=10, le=86400)
    is_simulated: bool = False


class SensorPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plot_id: uuid.UUID | None = None
    depth_cm: int | None = Field(default=None, gt=0, le=500)
    status: Literal["registered", "active", "offline", "retired"] | None = None


class CalibrationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: SensorMetric = "soil_moisture_raw"
    method: CalibrationMethod = "gravimetric_two_point"
    coefficients: dict[str, float]
    soil_type: str | None = None
    rmse: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class ReadingItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: SensorMetric
    raw_value: Decimal
    recorded_at: datetime
    seq: int | None = None


class BatchReadingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    readings: list[ReadingItemIn] = Field(min_length=1, max_length=500)


class SimulateReadingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: int = Field(default=6, ge=1, le=50)
