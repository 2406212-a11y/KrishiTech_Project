"""Market intelligence schemas (API_SPECIFICATION.md §9)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ImportCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_id: uuid.UUID
    source_code: Literal[
        "agmarknet_import", "datagov_api", "krishlal_raw", "krishlal_cleaned", "manual_daily_upload"
    ] = "agmarknet_import"
    format_adapter: str = "csv"
    options: dict[str, Any] = Field(default_factory=dict)


class ImportJobOut(BaseModel):
    id: uuid.UUID
    source_code: str
    file_name: str
    status: str
    profile: dict[str, Any]
    rows_total: int
    rows_new: int
    rows_provenance_only: int
    rows_duplicate_in_file: int
    rows_conflicts: int
    rows_flagged: int
    rows_quarantined: int
    rows_rejected_by_rule: int
    issues_media_id: uuid.UUID | None
    created_at: datetime


class QuarantineOut(BaseModel):
    id: int
    import_job_id: uuid.UUID | None
    source_row_number: int | None
    raw: dict[str, Any]
    reason_codes: list[str]
    status: str
    released_observation_id: int | None
    rule_id: int | None
    review_note: str | None
    created_at: datetime


class QuarantineActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_id: int | None = None
    note: str | None = Field(default=None, max_length=500)


class ImportRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_code: str = "agmarknet_import"
    rule_code: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=3, max_length=500)
    condition: dict[str, Any]
    action: Literal["reject", "quarantine", "import_flagged"]
    evidence_text: str | None = None


class ImportRuleOut(BaseModel):
    id: int
    rule_code: str
    description: str
    condition: dict[str, Any]
    action: str
    status: str
    version: int
    created_at: datetime


class PriceObservationOut(BaseModel):
    id: int
    market_id: int
    market_name: str
    state_name: str
    commodity_id: int
    commodity_name: str
    variety_name: str
    grade_code: str
    unit_code: str
    reported_date: date
    min_price: Decimal | None
    max_price: Decimal | None
    modal_price: Decimal | None
    quality_flags: int
    source_name: str
    source_count: int
    is_simulated: bool


class PriceAlertIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commodity_id: int
    market_id: int | None = None
    state_id: int | None = None
    unit_id: int
    condition: Literal["above", "below", "change_pct"]
    threshold: Decimal = Field(gt=0)


class SellingEstimateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    crop_id: int
    quantity: Decimal = Field(gt=0)
    unit_id: int
    district_id: int | None = None
    transport_cost: Decimal = Field(default=Decimal("0"), ge=0)


class TrainForecastIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commodity_id: int
    market_id: int
    variety_id: int | None = None
    unit_id: int | None = None
