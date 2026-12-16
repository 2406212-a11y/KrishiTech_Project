from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.cli import cli
from app.modules.market.dry_run import (
    DryRunError,
    dry_run_pune_onion_csv,
    ensure_pune_pimpri_market,
    import_pune_onion_csv,
)
from app.modules.market.models import Market, PriceObservation, PriceProvenance

HEADER = (
    "state,district,market,commodity group,commodity,date,"
    "arrival quantity,arrival unit,modal price,price unit,source_file"
)


def _row(
    *,
    state: str = "Maharashtra",
    district: str = "Pune",
    market: str = "Pune(Pimpri)",
    commodity: str = "Onion",
    rep_date: str = "15-01-2021",
    price: str = "1500",
    unit: str = "Rs./Quintal",
    source: str = "mh_a.csv",
) -> str:
    return (
        f"{state},{district},{market},Vegetables,{commodity},"
        f"{rep_date},5,Metric Tonnes,{price},{unit},{source}"
    )


def _write_csv(tmp_path: Path, name: str, lines: list[str]) -> Path:
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_dry_run_filters_validates_and_distinguishes_duplicates_vs_conflicts(
    tmp_path: Path,
) -> None:
    csv_path = _write_csv(
        tmp_path,
        "sample.csv",
        [
            HEADER,
            # Non-matching rows (each differs by one of the four required fields)
            _row(state="Karnataka", source="other.csv"),
            _row(district="Nashik", source="other.csv"),
            _row(market="Pune", source="other.csv"),
            _row(commodity="Potato", source="other.csv"),
            # Valid target rows (exact duplicate 15-01-2021 and conflicting 16-01-2021)
            _row(rep_date="15-01-2021", price="1400.0", source="mh_a.csv"),
            _row(rep_date="15-01-2021", price="1400", source="mh_b.csv"),
            _row(rep_date="16-01-2021", price="1500", source="mh_a.csv"),
            _row(rep_date="16-01-2021", price="1625", source="mh_b.csv"),
            # Rejected target rows by reason
            _row(rep_date="2021-01-17", price="1500"),
            _row(rep_date="18-01-2021", price="1500", unit="Rs./Kg"),
            _row(rep_date="19-01-2021", price=""),
            _row(rep_date="20-01-2021", price="0"),
            _row(rep_date="21-01-2021", price="NaN"),
        ],
    )

    summary = dry_run_pune_onion_csv(csv_path)
    assert summary.total_rows_scanned == 13
    assert summary.target_rows_matched == 9
    assert summary.valid_rows == 4
    assert summary.valid_distinct_dates == 2
    assert str(summary.first_date) == "2021-01-15"
    assert str(summary.last_date) == "2021-01-16"
    assert summary.exact_duplicates == 1
    assert summary.variety == "Unspecified"
    assert summary.grade == "Unspecified"
    assert summary.rejected_by_reason == {
        "invalid_date": 1,
        "invalid_modal_price": 1,
        "invalid_price_unit": 1,
        "missing_modal_price": 1,
        "non_positive_modal_price": 1,
    }
    assert len(summary.conflicting_dates) == 1
    conflict = summary.conflicting_dates[0]
    assert str(conflict.report_date) == "2021-01-16"
    assert [(e.row_number, e.source_file, e.modal_price) for e in conflict.entries] == [
        (8, "mh_a.csv", Decimal("1500")),
        (9, "mh_b.csv", Decimal("1625")),
    ]


def test_dry_run_errors_on_missing_columns_and_empty_target_slice(tmp_path: Path) -> None:
    missing_col_csv = _write_csv(
        tmp_path,
        "missing_col.csv",
        [
            "state,district,market,commodity,date",
            "Maharashtra,Pune,Pune(Pimpri),Onion,15-01-2021",
        ],
    )
    with pytest.raises(DryRunError, match="missing required columns"):
        dry_run_pune_onion_csv(missing_col_csv)

    empty_slice_csv = _write_csv(
        tmp_path,
        "empty_slice.csv",
        [
            HEADER,
            _row(district="Nashik", market="Lasalgaon", source="mh.csv"),
        ],
    )
    runner = CliRunner()
    res = runner.invoke(cli, ["dry-run-pune-onion", str(empty_slice_csv)])
    assert res.exit_code == 1
    assert "No target rows matched" in res.output


def test_dry_run_handles_header_whitespace_and_rejects_zero_valid(tmp_path: Path) -> None:
    padded_header = (
        " state , district , market , commodity group , commodity , "
        "date , arrival quantity , arrival unit , modal price , price unit , source_file "
    )
    padded_csv = _write_csv(
        tmp_path,
        "padded.csv",
        [padded_header, _row(rep_date="15-01-2021", price="1750")],
    )
    summary = dry_run_pune_onion_csv(padded_csv)
    assert summary.valid_rows == 1
    assert summary.valid_distinct_dates == 1

    zero_valid_csv = _write_csv(
        tmp_path,
        "zero_valid.csv",
        [HEADER, _row(rep_date="15-01-2021", price="")],
    )
    with pytest.raises(DryRunError, match="No valid observations remain"):
        dry_run_pune_onion_csv(zero_valid_csv)


def test_import_pune_onion_is_idempotent_and_atomic(tmp_path: Path, db: Session) -> None:
    # Unresolved market blocks import cleanly without partial writes
    existing_market = db.scalar(select(Market).where(Market.name == "Pune (Pimpri)"))
    if existing_market is not None:
        db.delete(existing_market)
        db.commit()

    clean_csv = _write_csv(
        tmp_path,
        "clean.csv",
        [
            HEADER,
            _row(rep_date="15-01-2021", price="1400.0", source="mh_2021.csv"),
            _row(rep_date="15-01-2021", price="1400", source="mh_2021.csv"),
            _row(rep_date="01-12-2026", price="3500", source="mh_2026.csv"),
        ],
    )
    with pytest.raises(DryRunError, match="could not be resolved"):
        import_pune_onion_csv(db, clean_csv)
    assert db.scalar(select(func.count(PriceObservation.id))) == 0

    # Create seed market and verify conflict blocks import with 0 partial writes
    ensure_pune_pimpri_market(db)
    db.commit()

    conflict_csv = _write_csv(
        tmp_path,
        "conflict.csv",
        [
            HEADER,
            _row(rep_date="15-01-2021", price="1400", source="a.csv"),
            _row(rep_date="15-01-2021", price="1600", source="b.csv"),
        ],
    )
    with pytest.raises(DryRunError, match="conflicting modal prices"):
        import_pune_onion_csv(db, conflict_csv)
    assert db.scalar(select(func.count(PriceObservation.id))) == 0

    # First clean import writes 2 observations & 2 provenance rows (exact duplicate collapsed)
    first = import_pune_onion_csv(db, clean_csv)
    assert first.observations_inserted == 2
    assert first.observations_existing == 0
    assert first.provenance_inserted == 2
    assert first.provenance_skipped == 0

    # Second run adds 0 observations and 0 duplicate provenance records
    second = import_pune_onion_csv(db, clean_csv)
    assert second.observations_inserted == 0
    assert second.observations_existing == 2
    assert second.provenance_inserted == 0
    assert second.provenance_skipped == 2
    assert db.scalar(select(func.count(PriceObservation.id))) == 2
    assert db.scalar(select(func.count(PriceProvenance.id))) == 2
