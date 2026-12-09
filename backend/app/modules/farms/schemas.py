"""Farm and plot Pydantic schemas (API_SPECIFICATION.md §6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LocationPrecision = Literal["exact", "village", "district"]
SoilType = Literal[
    "laterite",
    "alluvial",
    "black",
    "red",
    "sandy",
    "loamy",
    "clay",
    "coastal_saline",
    "unknown",
]
IrrigationMethod = Literal["rainfed", "drip", "sprinkler", "flood", "canal", "well", "other"]


class PlotOut(BaseModel):
    id: uuid.UUID
    farm_id: uuid.UUID
    name: str
    area: Decimal
    area_unit_id: int
    area_unit_code: str
    area_ha: Decimal
    soil_type: str
    irrigation_method: str
    lat: Decimal | None
    lng: Decimal | None
    notes: str | None
    archived_at: datetime | None
    created_at: datetime


class FarmCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    village: str | None = Field(default=None, max_length=120)
    taluka: str | None = Field(default=None, max_length=120)
    state_id: int
    district_id: int
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    location_precision: LocationPrecision = "district"
    total_area: Decimal | None = Field(default=None, gt=0)
    area_unit_id: int | None = None
    notes: str | None = Field(default=None, max_length=1000)


class FarmPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    village: str | None = Field(default=None, max_length=120)
    taluka: str | None = Field(default=None, max_length=120)
    state_id: int | None = None
    district_id: int | None = None
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    location_precision: LocationPrecision | None = None
    total_area: Decimal | None = Field(default=None, gt=0)
    area_unit_id: int | None = None
    notes: str | None = Field(default=None, max_length=1000)


class FarmOut(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    name: str
    village: str | None
    taluka: str | None
    state_id: int
    district_id: int
    state_name: str
    district_name: str
    lat: Decimal | None
    lng: Decimal | None
    location_precision: str
    total_area: Decimal | None
    area_unit_id: int | None
    area_unit_code: str | None
    area_ha: Decimal | None
    notes: str | None
    archived_at: datetime | None
    created_at: datetime
    plots: list[PlotOut] = []


class PlotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    area: Decimal = Field(gt=0)
    area_unit_id: int
    soil_type: SoilType = "unknown"
    irrigation_method: IrrigationMethod = "rainfed"
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    notes: str | None = Field(default=None, max_length=1000)


class PlotPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    area: Decimal | None = Field(default=None, gt=0)
    area_unit_id: int | None = None
    soil_type: SoilType | None = None
    irrigation_method: IrrigationMethod | None = None
    lat: Decimal | None = Field(default=None, ge=-90, le=90)
    lng: Decimal | None = Field(default=None, ge=-180, le=180)
    notes: str | None = Field(default=None, max_length=1000)
