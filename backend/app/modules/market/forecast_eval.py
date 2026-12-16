"""Read-only forecast evaluation for Pune (Pimpri) historical onion prices."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.market.dry_run import TARGET_COMMODITY, _resolve_pune_pimpri_market
from app.modules.market.models import Commodity, Grade, MarketVariety, PriceObservation
from app.modules.reference.models import Unit

HORIZONS = (1, 2, 3, 4, 5, 6, 7)
ALPHA_GRID = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
MAX_FRESHNESS_DAYS = 7
MIN_HELD_OUT_SCORED = 30
SELECTION_RULE = (
    "Per horizon, choose alpha from ALPHA_GRID minimizing rolling-backtest MAE "
    "on target dates before held_out_start (ties broken toward smaller alpha), "
    "then freeze alpha before scoring the held-out period."
)


@dataclass(frozen=True)
class HorizonDecision:
    horizon_days: int
    alpha: float
    tuning_scored: int
    held_out_scored: int
    baseline_mae: Decimal | None
    model_mae: Decimal | None
    publish: bool
    show_as_of: bool
    freshness_reason: str
    target_date: date | None = None
    predicted_modal: Decimal | None = None


@dataclass(frozen=True)
class ForecastEvalReport:
    total_observations: int
    first_date: date
    last_date: date
    tuning_start: date
    tuning_end: date
    held_out_start: date
    held_out_end: date
    alpha_grid: tuple[float, ...]
    selection_rule: str
    origins_total: int
    origins_skipped_stale: int
    as_of_date: date
    latest_report_as_of: date | None
    as_of_fresh: bool
    rows: list[HorizonDecision]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_observations": self.total_observations,
            "first_date": self.first_date.isoformat(),
            "last_date": self.last_date.isoformat(),
            "tuning_window": f"{self.tuning_start.isoformat()}..{self.tuning_end.isoformat()}",
            "held_out_window": f"{self.held_out_start.isoformat()}..{self.held_out_end.isoformat()}",
            "alpha_grid": list(self.alpha_grid),
            "selection_rule": self.selection_rule,
            "origins_total": self.origins_total,
            "origins_skipped_stale": self.origins_skipped_stale,
            "as_of_date": self.as_of_date.isoformat(),
            "latest_report_as_of": self.latest_report_as_of.isoformat() if self.latest_report_as_of else None,
            "as_of_fresh": self.as_of_fresh,
            "rows": [
                {
                    "horizon_days": r.horizon_days,
                    "alpha": r.alpha,
                    "tuning_scored": r.tuning_scored,
                    "held_out_scored": r.held_out_scored,
                    "baseline_mae": str(r.baseline_mae) if r.baseline_mae is not None else None,
                    "model_mae": str(r.model_mae) if r.model_mae is not None else None,
                    "publish": r.publish,
                    "show_as_of": r.show_as_of,
                    "freshness_reason": r.freshness_reason,
                    "target_date": r.target_date.isoformat() if r.target_date else None,
                    "predicted_modal": str(r.predicted_modal) if r.predicted_modal is not None else None,
                }
                for r in self.rows
            ],
        }


def held_out_window_start(last_date: date) -> date:
    """Return the first target date of the final 12 calendar months ending at last_date."""
    try:
        prev_year = last_date.replace(year=last_date.year - 1)
    except ValueError:
        prev_year = date(last_date.year - 1, 2, 28)
    return prev_year + timedelta(days=1)


def predict_last_and_ses(
    observations: Sequence[tuple[date, Decimal]],
    origin: date,
    alpha: float,
) -> tuple[Decimal, Decimal] | None:
    """Predict (baseline, ses) at origin using only observations <= origin, or None if stale."""
    history = [(d, p) for d, p in observations if d <= origin]
    if not history:
        return None
    latest_date, latest_price = history[-1]
    if (origin - latest_date).days > MAX_FRESHNESS_DAYS:
        return None

    alpha_dec = Decimal(str(alpha))
    one_minus = Decimal("1") - alpha_dec
    level = history[0][1]
    for _, price in history[1:]:
        level = alpha_dec * price + one_minus * level
    return latest_price, level


def today_ist() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def evaluate_series(
    observations: Sequence[tuple[date, Decimal]],
    *,
    as_of_date: date | None = None,
) -> ForecastEvalReport:
    """Run rolling-origin evaluation on (reported_date, modal_price) pairs without DB writes."""
    if len(observations) < 2:
        raise ValueError("At least two observations are required for forecast evaluation.")

    sorted_obs = sorted(observations, key=lambda item: item[0])
    actual_by_date = dict(sorted_obs)
    if len(actual_by_date) != len(sorted_obs):
        raise ValueError("Duplicate reporting dates found in evaluation series.")

    first_date = sorted_obs[0][0]
    last_date = sorted_obs[-1][0]
    hold_start = held_out_window_start(last_date)
    tuning_start = first_date + timedelta(days=1)
    tuning_end = hold_start - timedelta(days=1)
    eval_as_of = as_of_date or today_ist()

    # Precompute SES levels up to each origin date for every alpha in the grid,
    # strictly using only observations dated <= origin.
    origins_total = 0
    origins_skipped_stale = 0
    fresh_origins: list[date] = []
    baseline_at: dict[date, Decimal] = {}
    ses_at: dict[float, dict[date, Decimal]] = {a: {} for a in ALPHA_GRID}

    # Incremental state per alpha maintains exact equivalence to re-running on history <= origin.
    obs_idx = 0
    n_obs = len(sorted_obs)
    latest_obs_date: date | None = None
    latest_obs_price: Decimal | None = None
    levels: dict[float, Decimal | None] = {a: None for a in ALPHA_GRID}
    alpha_decs = {a: Decimal(str(a)) for a in ALPHA_GRID}

    cursor = first_date
    last_origin = last_date - timedelta(days=1)
    while cursor <= last_origin:
        while obs_idx < n_obs and sorted_obs[obs_idx][0] <= cursor:
            d, price = sorted_obs[obs_idx]
            latest_obs_date = d
            latest_obs_price = price
            for a in ALPHA_GRID:
                prev_lvl = levels[a]
                if prev_lvl is None:
                    levels[a] = price
                else:
                    ad = alpha_decs[a]
                    levels[a] = ad * price + (Decimal("1") - ad) * prev_lvl
            obs_idx += 1

        origins_total += 1
        assert latest_obs_date is not None and latest_obs_price is not None
        if (cursor - latest_obs_date).days > MAX_FRESHNESS_DAYS:
            origins_skipped_stale += 1
        else:
            fresh_origins.append(cursor)
            baseline_at[cursor] = latest_obs_price
            for a in ALPHA_GRID:
                lvl = levels[a]
                assert lvl is not None
                ses_at[a][cursor] = lvl
        cursor += timedelta(days=1)

    latest_as_of = max((d for d, _ in sorted_obs if d <= eval_as_of), default=None)
    as_of_fresh = latest_as_of is not None and (eval_as_of - latest_as_of).days <= MAX_FRESHNESS_DAYS

    rows: list[HorizonDecision] = []
    for h in HORIZONS:
        delta = timedelta(days=h)
        tuning_pairs: list[tuple[date, Decimal]] = []
        held_out_pairs: list[tuple[date, Decimal]] = []
        for orig in fresh_origins:
            tgt = orig + delta
            actual = actual_by_date.get(tgt)
            if actual is None:
                continue
            if tgt < hold_start:
                tuning_pairs.append((orig, actual))
            elif tgt <= last_date:
                held_out_pairs.append((orig, actual))

        best_alpha = ALPHA_GRID[0]
        best_tune_mae: Decimal | None = None
        for a in ALPHA_GRID:
            if not tuning_pairs:
                continue
            err_sum = sum((abs(ses_at[a][orig] - actual) for orig, actual in tuning_pairs), Decimal("0"))
            mae = err_sum / Decimal(len(tuning_pairs))
            if best_tune_mae is None or mae < best_tune_mae:
                best_tune_mae = mae
                best_alpha = a

        held_count = len(held_out_pairs)
        if held_count > 0:
            base_mae = (
                sum((abs(baseline_at[orig] - actual) for orig, actual in held_out_pairs), Decimal("0"))
                / Decimal(held_count)
            ).quantize(Decimal("0.01"))
            mod_mae = (
                sum((abs(ses_at[best_alpha][orig] - actual) for orig, actual in held_out_pairs), Decimal("0"))
                / Decimal(held_count)
            ).quantize(Decimal("0.01"))
        else:
            base_mae = None
            mod_mae = None

        publish = (
            held_count >= MIN_HELD_OUT_SCORED
            and base_mae is not None
            and mod_mae is not None
            and mod_mae < base_mae
        )
        show_as_of = publish and as_of_fresh
        target_dt: date | None = None
        pred_modal: Decimal | None = None
        if not publish:
            freshness_reason = "Blocked by publication gate"
        elif not as_of_fresh:
            freshness_reason = "Forecast unavailable — latest report is more than seven days old"
        else:
            freshness_reason = "Fresh and qualified"
            preds = predict_last_and_ses(sorted_obs, eval_as_of, best_alpha)
            if preds is not None:
                target_dt = eval_as_of + delta
                pred_modal = preds[1].quantize(Decimal("0.01"))

        rows.append(
            HorizonDecision(
                horizon_days=h,
                alpha=best_alpha,
                tuning_scored=len(tuning_pairs),
                held_out_scored=held_count,
                baseline_mae=base_mae,
                model_mae=mod_mae,
                publish=publish,
                show_as_of=show_as_of,
                freshness_reason=freshness_reason,
                target_date=target_dt,
                predicted_modal=pred_modal,
            )
        )

    return ForecastEvalReport(
        total_observations=len(sorted_obs),
        first_date=first_date,
        last_date=last_date,
        tuning_start=tuning_start,
        tuning_end=tuning_end,
        held_out_start=hold_start,
        held_out_end=last_date,
        alpha_grid=ALPHA_GRID,
        selection_rule=SELECTION_RULE,
        origins_total=origins_total,
        origins_skipped_stale=origins_skipped_stale,
        as_of_date=eval_as_of,
        latest_report_as_of=latest_as_of,
        as_of_fresh=as_of_fresh,
        rows=rows,
    )


def load_pune_onion_observations(db: Session) -> list[tuple[date, Decimal]]:
    """Load verified Pune (Pimpri) Onion modal prices in Rs./Quintal sorted by date."""
    market = _resolve_pune_pimpri_market(db)
    commodity = db.scalar(select(Commodity).where(Commodity.name == TARGET_COMMODITY))
    quintal = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    if commodity is None or quintal is None or grade is None:
        raise ValueError("Required Onion/QUINTAL/Unspecified reference rows are missing.")
    variety = db.scalar(
        select(MarketVariety).where(
            MarketVariety.commodity_id == commodity.id, MarketVariety.name == "Unspecified"
        )
    )
    if variety is None:
        raise ValueError("Unspecified market variety for Onion is missing.")

    rows = db.execute(
        select(PriceObservation.reported_date, PriceObservation.modal_price)
        .where(
            PriceObservation.market_id == market.id,
            PriceObservation.commodity_id == commodity.id,
            PriceObservation.variety_id == variety.id,
            PriceObservation.grade_id == grade.id,
            PriceObservation.unit_id == quintal.id,
            PriceObservation.modal_price.is_not(None),
        )
        .order_by(PriceObservation.reported_date.asc())
    ).all()
    return [(d, p) for d, p in rows if p is not None]


def format_eval_report(report: ForecastEvalReport) -> str:
    lines = [
        f"Observations: {report.total_observations} ({report.first_date} to {report.last_date})",
        f"Tuning target window: {report.tuning_start} to {report.tuning_end}",
        f"Held-out target window: {report.held_out_start} to {report.held_out_end}",
        f"Alpha grid: {list(report.alpha_grid)}",
        f"Selection rule: {report.selection_rule}",
        f"Origins evaluated: {report.origins_total} | Skipped (>7d stale): {report.origins_skipped_stale}",
        (
            f"As-of freshness ({report.as_of_date}): "
            f"latest_report={report.latest_report_as_of}, fresh={report.as_of_fresh}"
        ),
        "",
        "Horizon | Alpha | Held-out N | Baseline MAE | SES MAE | Publish | Show As-Of",
        "--------+-------+------------+--------------+---------+---------+-----------",
    ]
    for r in report.rows:
        b = f"{r.baseline_mae}" if r.baseline_mae is not None else "N/A"
        m = f"{r.model_mae}" if r.model_mae is not None else "N/A"
        pub = "PUBLISH" if r.publish else "DO_NOT_PUBLISH"
        show = "YES" if r.show_as_of else "NO"
        lines.append(
            f"   +{r.horizon_days}d  | {r.alpha:5.2f} | {r.held_out_scored:10d} | "
            f"{b:>12s} | {m:>7s} | {pub:<14s} | {show}"
        )
    return "\n".join(lines)
