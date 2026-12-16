from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.cli import cli
from app.modules.market.dry_run import DryRunError, dry_run_pune_onion_csv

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
