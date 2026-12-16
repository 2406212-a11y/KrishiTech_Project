"""Read-only dry run for historical Pune (Pimpri) onion price CSV imports."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.modules.market.service import _parse_decimal

TARGET_STATE = "Maharashtra"
TARGET_DISTRICT = "Pune"
TARGET_MARKET = "Pune(Pimpri)"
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
    """Raised when the CSV cannot be dry-run due to missing file, columns, or target rows."""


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


def _parse_dd_mm_yyyy(raw: str | None) -> date | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%d-%m-%Y").date()
    except ValueError:
        return None


def _normalize_price(value: Decimal) -> Decimal:
    # Normalize trailing fractional zeros so 1650.0 and 1650 compare equal as exact duplicates.
    normalized = value.normalize()
    return Decimal("0") if normalized == 0 else normalized


def dry_run_pune_onion_csv(csv_path: Path) -> DryRunSummary:
    """Scan a local AGMARKNET-style CSV and return a read-only Pune (Pimpri) onion dry-run summary."""
    if not csv_path.is_file():
        raise DryRunError(f"CSV file not found: {csv_path}")

    total_rows = 0
    target_rows = 0
    valid_rows = 0
    exact_duplicates = 0
    rejected: Counter[str] = Counter()
    by_date_price: dict[date, dict[Decimal, list[TraceRow]]] = defaultdict(lambda: defaultdict(list))

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise DryRunError("CSV file is empty or missing a header row.")
        field_set = {col.strip() for col in reader.fieldnames if col is not None}
        missing = [col for col in REQUIRED_COLUMNS if col not in field_set]
        if missing:
            raise DryRunError(f"CSV missing required columns: {', '.join(missing)}")

        for row in reader:
            total_rows += 1
            if (
                (row.get("state") or "").strip() != TARGET_STATE
                or (row.get("district") or "").strip() != TARGET_DISTRICT
                or (row.get("market") or "").strip() != TARGET_MARKET
                or (row.get("commodity") or "").strip() != TARGET_COMMODITY
            ):
                continue

            target_rows += 1
            row_number = reader.line_num
            source_file = (row.get("source_file") or "").strip() or csv_path.name

            rep_date = _parse_dd_mm_yyyy(row.get("date"))
            if rep_date is None:
                rejected["invalid_date"] += 1
                continue

            unit = (row.get("price unit") or "").strip()
            if unit != REQUIRED_PRICE_UNIT:
                rejected["invalid_price_unit"] += 1
                continue

            raw_price = row.get("modal price")
            price, ok_price = _parse_decimal(raw_price)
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
                TraceRow(row_number=row_number, source_file=source_file, modal_price=price)
            )

    if target_rows == 0:
        raise DryRunError(
            f"No target rows matched state={TARGET_STATE}, district={TARGET_DISTRICT}, "
            f"market={TARGET_MARKET}, commodity={TARGET_COMMODITY}."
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

    return DryRunSummary(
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
