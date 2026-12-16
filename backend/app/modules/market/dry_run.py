"""Read-only dry run and local import for historical Pune (Pimpri) onion price CSVs."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.market.models import (
    Commodity,
    Grade,
    Market,
    MarketAlias,
    MarketVariety,
    PriceObservation,
    PriceProvenance,
)
from app.modules.market.service import _parse_decimal, ensure_market_defaults
from app.modules.reference.models import District, State, Unit

TARGET_STATE = "Maharashtra"
TARGET_DISTRICT = "Pune"
TARGET_MARKET = "Pune(Pimpri)"
CANONICAL_MARKET_NAME = "Pune (Pimpri)"
TARGET_COMMODITY = "Onion"
REQUIRED_PRICE_UNIT = "Rs./Quintal"

REQUIRED_COLUMNS = (
    "state",
    "district",
    "market",
    "commodity",
    "date",
    "modal price",
    "price unit",
    "source_file",
)


class DryRunError(ValueError):
    """Raised when the CSV cannot be dry-run or imported cleanly."""


@dataclass(frozen=True)
class TraceRow:
    row_number: int
    source_file: str
    modal_price: Decimal


@dataclass(frozen=True)
class ConflictingDate:
    report_date: date
    entries: list[TraceRow]


@dataclass(frozen=True)
class DryRunSummary:
    csv_path: str
    total_rows_scanned: int
    target_rows_matched: int
    valid_rows: int
    valid_distinct_dates: int
    first_date: date | None
    last_date: date | None
    rejected_by_reason: dict[str, int]
    exact_duplicates: int
    conflicting_dates: list[ConflictingDate]
    variety: str = "Unspecified"
    grade: str = "Unspecified"

    def to_dict(self) -> dict[str, Any]:
        return {
            "csv_path": self.csv_path,
            "total_rows_scanned": self.total_rows_scanned,
            "target_rows_matched": self.target_rows_matched,
            "valid_rows": self.valid_rows,
            "valid_distinct_dates": self.valid_distinct_dates,
            "first_date": self.first_date.isoformat() if self.first_date else None,
            "last_date": self.last_date.isoformat() if self.last_date else None,
            "rejected_by_reason": self.rejected_by_reason,
            "exact_duplicates": self.exact_duplicates,
            "conflicting_same_date_count": len(self.conflicting_dates),
            "conflicting_dates": [
                {
                    "date": c.report_date.isoformat(),
                    "entries": [
                        {
                            "row_number": e.row_number,
                            "source_file": e.source_file,
                            "modal_price": str(e.modal_price),
                        }
                        for e in c.entries
                    ],
                }
                for c in self.conflicting_dates
            ],
            "variety": self.variety,
            "grade": self.grade,
        }


@dataclass(frozen=True)
class ImportSummary:
    dry_run: DryRunSummary
    market_id: int
    market_name: str
    observations_inserted: int
    observations_existing: int
    provenance_inserted: int
    provenance_skipped: int


def _parse_dd_mm_yyyy(raw: str | None) -> date | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d-%m-%Y").date()
    except ValueError:
        return None


def _normalize_price(value: Decimal) -> Decimal:
    normalized = value.normalize()
    return Decimal("0") if normalized == 0 else normalized


def _scan_pune_onion_csv(csv_path: Path) -> tuple[DryRunSummary, list[tuple[date, TraceRow]]]:
    if not csv_path.is_file():
        raise DryRunError(f"CSV file not found: {csv_path}")

    total_rows = 0
    target_rows = 0
    valid_rows = 0
    exact_duplicates = 0
    rejected: Counter[str] = Counter()
    by_date_price: dict[date, dict[Decimal, list[TraceRow]]] = defaultdict(lambda: defaultdict(list))

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_reader = csv.reader(handle)
        header_row = next(raw_reader, None)
        if not header_row:
            raise DryRunError("CSV file is empty or missing a header row.")

        headers = [col.strip() for col in header_row]
        if len(headers) != len(set(headers)):
            raise DryRunError("CSV contains duplicate column headers after trimming whitespace.")
        missing = [col for col in REQUIRED_COLUMNS if col not in headers]
        if missing:
            raise DryRunError(f"CSV missing required columns: {', '.join(missing)}")

        col_idx = {name: i for i, name in enumerate(headers)}
        for line_num, values in enumerate(raw_reader, start=2):
            total_rows += 1

            def get_col(name: str, row_vals: list[str] = values) -> str:
                idx = col_idx[name]
                return row_vals[idx] if idx < len(row_vals) else ""

            if (
                get_col("state").strip() != TARGET_STATE
                or get_col("district").strip() != TARGET_DISTRICT
                or get_col("market").strip() != TARGET_MARKET
                or get_col("commodity").strip() != TARGET_COMMODITY
            ):
                continue

            target_rows += 1
            source_file = get_col("source_file").strip() or csv_path.name

            rep_date = _parse_dd_mm_yyyy(get_col("date"))
            if rep_date is None:
                rejected["invalid_date"] += 1
                continue

            unit = get_col("price unit").strip()
            if unit != REQUIRED_PRICE_UNIT:
                rejected["invalid_price_unit"] += 1
                continue

            price, ok_price = _parse_decimal(get_col("modal price"))
            if not ok_price or (price is not None and not price.is_finite()):
                rejected["invalid_modal_price"] += 1
                continue
            if price is None:
                rejected["missing_modal_price"] += 1
                continue
            if price <= 0:
                rejected["non_positive_modal_price"] += 1
                continue

            valid_rows += 1
            norm_price = _normalize_price(price)
            price_map = by_date_price[rep_date]
            if norm_price in price_map:
                exact_duplicates += 1
            price_map[norm_price].append(
                TraceRow(row_number=line_num, source_file=source_file, modal_price=price)
            )

    if target_rows == 0:
        raise DryRunError(
            f"No target rows matched state={TARGET_STATE}, district={TARGET_DISTRICT}, "
            f"market={TARGET_MARKET}, commodity={TARGET_COMMODITY}."
        )
    if valid_rows == 0:
        raise DryRunError(
            f"No valid observations remain after validation ({dict(sorted(rejected.items()))})."
        )

    dates_sorted = sorted(by_date_price)
    conflicts = [
        ConflictingDate(
            report_date=d,
            entries=[entry for entries in by_date_price[d].values() for entry in entries],
        )
        for d in dates_sorted
        if len(by_date_price[d]) > 1
    ]
    clean_records = [
        (d, next(iter(by_date_price[d].values()))[0])
        for d in dates_sorted
        if len(by_date_price[d]) == 1
    ]

    summary = DryRunSummary(
        csv_path=str(csv_path),
        total_rows_scanned=total_rows,
        target_rows_matched=target_rows,
        valid_rows=valid_rows,
        valid_distinct_dates=len(dates_sorted),
        first_date=dates_sorted[0] if dates_sorted else None,
        last_date=dates_sorted[-1] if dates_sorted else None,
        rejected_by_reason=dict(sorted(rejected.items())),
        exact_duplicates=exact_duplicates,
        conflicting_dates=conflicts,
    )
    return summary, clean_records


def dry_run_pune_onion_csv(csv_path: Path) -> DryRunSummary:
    """Scan a local AGMARKNET-style CSV and return a read-only Pune (Pimpri) onion dry-run summary."""
    summary, _ = _scan_pune_onion_csv(csv_path)
    return summary


def ensure_pune_pimpri_market(db: Session) -> Market:
    """Idempotently ensure Maharashtra -> Pune -> Pune (Pimpri) and its CSV alias exist."""
    state = db.scalar(select(State).where(func.lower(State.name) == TARGET_STATE.lower()))
    if state is None:
        raise DryRunError(f"State '{TARGET_STATE}' could not be resolved.")
    district = db.scalar(
        select(District).where(
            District.state_id == state.id,
            func.lower(District.name) == TARGET_DISTRICT.lower(),
        )
    )
    if district is None:
        raise DryRunError(f"District '{TARGET_DISTRICT}' in {TARGET_STATE} could not be resolved.")

    market = db.scalar(
        select(Market).where(
            Market.state_id == state.id,
            Market.district_id == district.id,
            func.lower(Market.name) == CANONICAL_MARKET_NAME.lower(),
        )
    )
    if market is None:
        market = Market(state_id=state.id, district_id=district.id, name=CANONICAL_MARKET_NAME)
        db.add(market)
        db.flush()
    alias = db.scalar(
        select(MarketAlias).where(
            MarketAlias.raw_name == TARGET_MARKET,
            MarketAlias.state_id == state.id,
        )
    )
    if alias is None:
        db.add(MarketAlias(market_id=market.id, state_id=state.id, raw_name=TARGET_MARKET))
        db.flush()
    return market


def _resolve_pune_pimpri_market(db: Session) -> Market:
    state = db.scalar(select(State).where(func.lower(State.name) == TARGET_STATE.lower()))
    if state is None:
        raise DryRunError(f"State '{TARGET_STATE}' could not be resolved.")
    district = db.scalar(
        select(District).where(
            District.state_id == state.id,
            func.lower(District.name) == TARGET_DISTRICT.lower(),
        )
    )
    if district is None:
        raise DryRunError(f"District '{TARGET_DISTRICT}' in {TARGET_STATE} could not be resolved.")

    market = db.scalar(
        select(Market).where(
            Market.state_id == state.id,
            Market.district_id == district.id,
            func.lower(Market.name) == CANONICAL_MARKET_NAME.lower(),
        )
    )
    if market is None:
        alias = db.scalar(
            select(MarketAlias).where(
                MarketAlias.state_id == state.id,
                func.lower(MarketAlias.raw_name).in_(
                    [TARGET_MARKET.lower(), CANONICAL_MARKET_NAME.lower()]
                ),
            )
        )
        if alias is not None:
            candidate = db.get(Market, alias.market_id)
            if candidate is not None and candidate.district_id == district.id:
                market = candidate

    if market is None:
        raise DryRunError(
            f"Market '{CANONICAL_MARKET_NAME}' in {TARGET_DISTRICT}, {TARGET_STATE} could not be resolved."
        )
    return market


def import_pune_onion_csv(db: Session, csv_path: Path) -> ImportSummary:
    """Validate and idempotently import Pune (Pimpri) onion prices into PostgreSQL."""
    summary, clean_records = _scan_pune_onion_csv(csv_path)
    if summary.conflicting_dates:
        raise DryRunError(
            f"Import blocked: {len(summary.conflicting_dates)} date(s) have conflicting modal prices."
        )

    market = _resolve_pune_pimpri_market(db)
    sources = ensure_market_defaults(db)
    agmarknet = sources["agmarknet_import"]
    quintal = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    unspec_grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    if quintal is None or unspec_grade is None:
        raise DryRunError("Required reference unit QUINTAL or grade Unspecified is missing.")

    onion = db.scalar(select(Commodity).where(func.lower(Commodity.name) == TARGET_COMMODITY.lower()))
    if onion is None:
        onion = Commodity(name=TARGET_COMMODITY, default_unit_id=quintal.id)
        db.add(onion)
        db.flush()

    variety = db.scalar(
        select(MarketVariety).where(
            MarketVariety.commodity_id == onion.id,
            MarketVariety.name == "Unspecified",
        )
    )
    if variety is None:
        variety = MarketVariety(commodity_id=onion.id, name="Unspecified")
        db.add(variety)
        db.flush()

    existing_by_date = {
        obs.reported_date: obs
        for obs in db.scalars(
            select(PriceObservation).where(
                PriceObservation.market_id == market.id,
                PriceObservation.commodity_id == onion.id,
                PriceObservation.variety_id == variety.id,
                PriceObservation.grade_id == unspec_grade.id,
                PriceObservation.unit_id == quintal.id,
            )
        )
    }

    existing_prov_keys: set[tuple[int, int, str]] = set()
    if existing_by_date:
        obs_ids = [obs.id for obs in existing_by_date.values()]
        for prov in db.scalars(
            select(PriceProvenance).where(
                PriceProvenance.observation_id.in_(obs_ids),
                PriceProvenance.source_id == agmarknet.id,
            )
        ):
            existing_prov_keys.add((prov.observation_id, prov.source_id, prov.source_record_id or ""))

    obs_inserted = 0
    obs_existing = 0
    prov_inserted = 0
    prov_skipped = 0

    try:
        for rep_date, trace in clean_records:
            price_2dp = trace.modal_price.quantize(Decimal("0.01"))
            source_rec_id = f"{trace.source_file}:{trace.row_number}"
            obs = existing_by_date.get(rep_date)
            if obs is None:
                obs = PriceObservation(
                    market_id=market.id,
                    commodity_id=onion.id,
                    variety_id=variety.id,
                    grade_id=unspec_grade.id,
                    unit_id=quintal.id,
                    reported_date=rep_date,
                    modal_price=price_2dp,
                    first_source_id=agmarknet.id,
                    source_count=1,
                    is_simulated=False,
                )
                db.add(obs)
                db.flush()
                existing_by_date[rep_date] = obs
                obs_inserted += 1
            else:
                if obs.modal_price is not None and obs.modal_price != price_2dp:
                    raise DryRunError(
                        f"Conflicting modal price on {rep_date.isoformat()}: "
                        f"stored={obs.modal_price}, csv={price_2dp} (row {trace.row_number})."
                    )
                obs_existing += 1

            prov_key = (obs.id, agmarknet.id, source_rec_id)
            if prov_key in existing_prov_keys:
                prov_skipped += 1
            else:
                db.add(
                    PriceProvenance(
                        observation_id=obs.id,
                        source_id=agmarknet.id,
                        source_record_id=source_rec_id,
                        raw_variety="Unspecified",
                        raw_grade="Unspecified",
                    )
                )
                existing_prov_keys.add(prov_key)
                prov_inserted += 1

        db.commit()
    except Exception:
        db.rollback()
        raise

    return ImportSummary(
        dry_run=summary,
        market_id=market.id,
        market_name=market.name,
        observations_inserted=obs_inserted,
        observations_existing=obs_existing,
        provenance_inserted=prov_inserted,
        provenance_skipped=prov_skipped,
    )


def format_dry_run_summary(summary: DryRunSummary) -> str:
    lines = [
        f"CSV: {summary.csv_path}",
        f"Total rows scanned: {summary.total_rows_scanned}",
        f"Target rows matched: {summary.target_rows_matched}",
        f"Valid rows: {summary.valid_rows}",
        f"Valid distinct reporting dates: {summary.valid_distinct_dates}",
        f"First date: {summary.first_date.isoformat() if summary.first_date else 'None'}",
        f"Last date: {summary.last_date.isoformat() if summary.last_date else 'None'}",
        f"Exact duplicates (collapsed): {summary.exact_duplicates}",
        f"Rejected rows by reason: {summary.rejected_by_reason}",
        f"Conflicting same-date prices ({len(summary.conflicting_dates)} dates):",
    ]
    for conflict in summary.conflicting_dates:
        joined = ", ".join(
            f"row {e.row_number} ({e.source_file}): {e.modal_price}" for e in conflict.entries
        )
        lines.append(f"  - {conflict.report_date.isoformat()}: {joined}")
    return "\n".join(lines)
