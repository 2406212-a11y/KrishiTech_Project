"""Market reference and price intelligence models (DATABASE_SCHEMA.md §4, §7)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import check_in, created_at_col, register_updated_at, updated_at_col, uuid_pk

IMPORT_STATUSES = (
    "uploaded",
    "profiling",
    "profiled",
    "importing",
    "completed",
    "completed_with_quarantine",
    "failed",
    "cancelled",
)
SYNC_STATUSES = ("succeeded", "failed", "not_configured", "access_denied")
QUARANTINE_STATUSES = ("pending_review", "released", "rejected_by_rule", "rejected_by_admin")
RULE_ACTIONS = ("reject", "quarantine", "import_flagged")
RULE_STATUSES = ("proposed", "approved", "retired")
CONFLICT_STATUSES = ("open", "kept_existing", "replaced", "ignored")
ALERT_CONDITIONS = ("above", "below", "change_pct")


class Market(Base):
    __tablename__ = "market"
    __table_args__ = (UniqueConstraint("state_id", "district_id", "name", name="uq_market_loc_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    state_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("state.id"), nullable=False)
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("district.id"))
    name: Mapped[str] = mapped_column(Text, nullable=False)
    apmc_code: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class MarketAlias(Base):
    __tablename__ = "market_alias"
    __table_args__ = (UniqueConstraint("raw_name", "state_id", name="uq_market_alias_raw_state"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("market.id", ondelete="CASCADE"), nullable=False
    )
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    raw_name: Mapped[str] = mapped_column(Text, nullable=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class Commodity(Base):
    __tablename__ = "commodity"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    agmarknet_code: Mapped[str | None] = mapped_column(Text)
    default_unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class CommodityAlias(Base):
    __tablename__ = "commodity_alias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commodity_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commodity.id", ondelete="CASCADE"), nullable=False
    )
    raw_name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class CropCommodityLink(Base):
    __tablename__ = "crop_commodity_link"

    crop_id: Mapped[int] = mapped_column(Integer, ForeignKey("crop.id", ondelete="CASCADE"), primary_key=True)
    commodity_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commodity.id", ondelete="CASCADE"), primary_key=True
    )


class MarketVariety(Base):
    __tablename__ = "market_variety"
    __table_args__ = (
        UniqueConstraint("commodity_id", "name", name="uq_market_variety_commodity_name"),
        UniqueConstraint("commodity_id", "id", name="uq_market_variety_commodity_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commodity_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commodity.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)


class Grade(Base):
    __tablename__ = "grade"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class UnitAlias(Base):
    __tablename__ = "unit_alias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    raw_name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class DataSource(Base):
    __tablename__ = "data_source"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    licence_note: Mapped[str | None] = mapped_column(Text)
    is_external_dependency: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class DataImportJob(Base):
    __tablename__ = "data_import_job"
    __table_args__ = (
        check_in("status", "status", IMPORT_STATUSES),
        Index(
            "uq_data_import_job_source_sha",
            "source_id",
            "file_sha256",
            unique=True,
            postgresql_where=text("status NOT IN ('failed', 'cancelled')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    media_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id"), nullable=False
    )
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    format_adapter: Mapped[str] = mapped_column(Text, nullable=False, server_default="csv")
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="uploaded")
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_new: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_provenance_only: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_duplicate_in_file: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_conflicts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_flagged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_quarantined: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_rejected_by_rule: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    issues_media_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_asset.id")
    )
    rules_applied: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class DataSyncRun(Base):
    __tablename__ = "data_sync_run"
    __table_args__ = (check_in("status", "status", SYNC_STATUSES),)

    id: Mapped[uuid.UUID] = uuid_pk()
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    started_at: Mapped[datetime] = created_at_col()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False)
    latest_reported_date: Mapped[date | None] = mapped_column(Date)
    rows_new: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_provenance_only: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_quarantined: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    request_log: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    error: Mapped[str | None] = mapped_column(Text)


class DataImportIssueSummary(Base):
    __tablename__ = "data_import_issue_summary"
    __table_args__ = (check_in("outcome", "outcome", ("flagged", "quarantined", "rejected_by_rule")),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_import_job.id", ondelete="CASCADE"), index=True
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sync_run.id", ondelete="CASCADE")
    )
    reason_code: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")


class PriceObservation(Base):
    __tablename__ = register_updated_at("price_observation")
    __table_args__ = (
        UniqueConstraint(
            "market_id",
            "commodity_id",
            "variety_id",
            "grade_id",
            "unit_id",
            "reported_date",
            name="uq_price_observation_key",
        ),
        ForeignKeyConstraint(
            ["commodity_id", "variety_id"],
            ["market_variety.commodity_id", "market_variety.id"],
            name="fk_price_observation_variety",
        ),
        CheckConstraint("min_price IS NULL OR min_price >= 0", name="min_non_neg"),
        CheckConstraint("max_price IS NULL OR max_price >= 0", name="max_non_neg"),
        CheckConstraint("modal_price IS NULL OR modal_price >= 0", name="modal_non_neg"),
        Index("ix_price_obs_commodity_date", "commodity_id", text("reported_date DESC")),
        Index("ix_price_obs_market_commodity_date", "market_id", "commodity_id", text("reported_date DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    market_id: Mapped[int] = mapped_column(Integer, ForeignKey("market.id"), nullable=False)
    commodity_id: Mapped[int] = mapped_column(Integer, ForeignKey("commodity.id"), nullable=False)
    variety_id: Mapped[int] = mapped_column(Integer, nullable=False)
    grade_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("grade.id"), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    reported_date: Mapped[date] = mapped_column(Date, nullable=False)
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    max_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    modal_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    arrival_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    arrival_unit_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("unit.id"))
    quality_flags: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    first_source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    source_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class PriceProvenance(Base):
    __tablename__ = "price_provenance"
    __table_args__ = (
        Index(
            "uq_price_provenance_obs_source_rec",
            "observation_id",
            "source_id",
            text("coalesce(source_record_id, '')"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    observation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("price_observation.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_import_job.id")
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("data_sync_run.id"))
    source_record_id: Mapped[str | None] = mapped_column(Text)
    raw_variety: Mapped[str | None] = mapped_column(Text)
    raw_grade: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = created_at_col()
    created_at: Mapped[datetime] = created_at_col()


class PriceConflict(Base):
    __tablename__ = "price_conflict"
    __table_args__ = (check_in("status", "status", CONFLICT_STATUSES),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    observation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("price_observation.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_import_job.id")
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("data_sync_run.id"))
    existing_values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    incoming_values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class ImportRule(Base):
    __tablename__ = register_updated_at("import_rule")
    __table_args__ = (
        check_in("action", "action", RULE_ACTIONS),
        check_in("status", "status", RULE_STATUSES),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    rule_code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    condition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_text: Mapped[str | None] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="proposed")
    proposed_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id"), nullable=False
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class PriceQuarantineRecord(Base):
    __tablename__ = "price_quarantine_record"
    __table_args__ = (
        check_in("status", "status", QUARANTINE_STATUSES),
        Index("ix_price_quarantine_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_import_job.id", ondelete="CASCADE")
    )
    sync_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sync_run.id", ondelete="CASCADE")
    )
    source_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("data_source.id"), nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer)
    source_record_id: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending_review")
    released_observation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("price_observation.id")
    )
    rule_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("import_rule.id"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class PriceAlert(Base):
    __tablename__ = register_updated_at("price_alert")
    __table_args__ = (check_in("condition", "condition", ALERT_CONDITIONS),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True
    )
    commodity_id: Mapped[int] = mapped_column(Integer, ForeignKey("commodity.id"), nullable=False)
    market_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("market.id"))
    state_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("state.id"))
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    condition: Mapped[str] = mapped_column(Text, nullable=False)
    threshold: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    last_triggered_reported_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class PriceForecastModel(Base):
    __tablename__ = "price_forecast_model"

    id: Mapped[uuid.UUID] = uuid_pk()
    commodity_id: Mapped[int] = mapped_column(Integer, ForeignKey("commodity.id"), nullable=False)
    market_id: Mapped[int] = mapped_column(Integer, ForeignKey("market.id"), nullable=False)
    variety_id: Mapped[int] = mapped_column(Integer, ForeignKey("market_variety.id"), nullable=False)
    unit_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("unit.id"), nullable=False)
    model_type: Mapped[str] = mapped_column(Text, nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    train_start: Mapped[date] = mapped_column(Date, nullable=False)
    train_end: Mapped[date] = mapped_column(Date, nullable=False)
    test_start: Mapped[date] = mapped_column(Date, nullable=False)
    test_end: Mapped[date] = mapped_column(Date, nullable=False)
    mae: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    rmse: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    baseline_mae: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    baseline_rmse: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    passed_gate: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    gate_report: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    trained_at: Mapped[datetime] = created_at_col()


class PriceForecast(Base):
    __tablename__ = "price_forecast"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("price_forecast_model.id", ondelete="CASCADE"), nullable=False
    )
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    horizon_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    predicted_modal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    lower: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    upper: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
