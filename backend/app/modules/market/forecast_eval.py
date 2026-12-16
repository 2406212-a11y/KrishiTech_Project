"""Read-only forecast evaluation and offline-artifact serving for Pune (Pimpri) onion prices."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.market.dry_run import (
    CANONICAL_MARKET_NAME,
    TARGET_COMMODITY,
    TARGET_DISTRICT,
    TARGET_STATE,
    _resolve_pune_pimpri_market,
)
from app.modules.market.models import Commodity, Grade, Market, MarketVariety, PriceObservation
from app.modules.reference.models import District, State, Unit

HORIZONS = (1, 2, 3, 4, 5, 6, 7)
ALPHA_GRID = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
MAX_FRESHNESS_DAYS = 7
MIN_HELD_OUT_SCORED = 30
EVAL_ARTIFACT_PATH = Path(__file__).resolve().with_name("pune_onion_eval.json")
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
            "evaluation_cutoff": self.held_out_end.isoformat(),
            "tuning_window": f"{self.tuning_start.isoformat()}..{self.tuning_end.isoformat()}",
            "held_out_window": f"{self.held_out_start.isoformat()}..{self.held_out_end.isoformat()}",
            "alpha_grid": list(self.alpha_grid),
            "selection_rule": self.selection_rule,
            "origins_total": self.origins_total,
            "origins_skipped_stale": self.origins_skipped_stale,
            "as_of_date": self.as_of_date.isoformat(),
            "latest_report_as_of": (
                self.latest_report_as_of.isoformat() if self.latest_report_as_of else None
            ),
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


@dataclass(frozen=True)
class ArtifactHorizon:
    horizon_days: int
    alpha: float
    held_out_scored: int
    baseline_mae: Decimal | None
    model_mae: Decimal | None
    publish: bool


@dataclass(frozen=True)
class ForecastEvalArtifact:
    evaluation_cutoff: date
    horizons: dict[int, ArtifactHorizon]


def today_ist() -> date:
    """Return current calendar date in Asia/Kolkata (end-of-day server clock)."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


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

    origins_total = 0
    origins_skipped_stale = 0
    fresh_origins: list[date] = []
    baseline_at: dict[date, Decimal] = {}
    ses_at: dict[float, dict[date, Decimal]] = {a: {} for a in ALPHA_GRID}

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
    as_of_fresh = (
        eval_as_of >= last_date
        and latest_as_of is not None
        and (eval_as_of - latest_as_of).days <= MAX_FRESHNESS_DAYS
    )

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
            err_sum = sum(
                (abs(ses_at[a][orig] - actual) for orig, actual in tuning_pairs), Decimal("0")
            )
            mae = err_sum / Decimal(len(tuning_pairs))
            if best_tune_mae is None or mae < best_tune_mae:
                best_tune_mae = mae
                best_alpha = a

        held_count = len(held_out_pairs)
        if held_count > 0:
            base_mae_raw = sum(
                (abs(baseline_at[orig] - actual) for orig, actual in held_out_pairs), Decimal("0")
            ) / Decimal(held_count)
            mod_mae_raw = sum(
                (abs(ses_at[best_alpha][orig] - actual) for orig, actual in held_out_pairs),
                Decimal("0"),
            ) / Decimal(held_count)
            base_mae = base_mae_raw.quantize(Decimal("0.01"))
            mod_mae = mod_mae_raw.quantize(Decimal("0.01"))
            # Publication gate compares unrounded MAE strictly.
            publish = held_count >= MIN_HELD_OUT_SCORED and mod_mae_raw < base_mae_raw
        else:
            base_mae = None
            mod_mae = None
            publish = False

        show_as_of = publish and as_of_fresh
        target_dt: date | None = None
        pred_modal: Decimal | None = None
        if eval_as_of < last_date:
            freshness_reason = (
                "Forecast unavailable — evaluation results were not yet available on this date."
            )
        elif not publish:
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


def save_eval_artifact(report: ForecastEvalReport, path: Path = EVAL_ARTIFACT_PATH) -> Path:
    path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path


def load_eval_artifact(path: Path = EVAL_ARTIFACT_PATH) -> ForecastEvalArtifact:
    raw = json.loads(path.read_text(encoding="utf-8"))
    cutoff = date.fromisoformat(raw["evaluation_cutoff"])
    horizons: dict[int, ArtifactHorizon] = {}
    for row in raw["rows"]:
        h = int(row["horizon_days"])
        horizons[h] = ArtifactHorizon(
            horizon_days=h,
            alpha=float(row["alpha"]),
            held_out_scored=int(row["held_out_scored"]),
            baseline_mae=Decimal(row["baseline_mae"]) if row["baseline_mae"] is not None else None,
            model_mae=Decimal(row["model_mae"]) if row["model_mae"] is not None else None,
            publish=bool(row["publish"]),
        )
    return ForecastEvalArtifact(evaluation_cutoff=cutoff, horizons=horizons)


def _is_supported_pune_onion(db: Session, market_id: int, commodity_id: int) -> bool:
    market = db.get(Market, market_id)
    commodity = db.get(Commodity, commodity_id)
    if market is None or commodity is None or commodity.name.strip().lower() != TARGET_COMMODITY.lower():
        return False
    state = db.get(State, market.state_id)
    district = db.get(District, market.district_id) if market.district_id else None
    return (
        state is not None
        and state.name.strip().lower() == TARGET_STATE.lower()
        and district is not None
        and district.name.strip().lower() == TARGET_DISTRICT.lower()
        and market.name.strip().lower() == CANONICAL_MARKET_NAME.lower()
    )


def build_pune_onion_forecast_card(
    db: Session,
    *,
    market_id: int,
    commodity_id: int,
    forecast_date: date | None = None,
    artifact: ForecastEvalArtifact | None = None,
) -> dict[str, Any]:
    """Serve the 7-day forecast card using the saved offline evaluation artifact."""
    eval_date = forecast_date or today_ist()
    quintal = db.scalar(select(Unit).where(Unit.code == "QUINTAL"))
    grade = db.scalar(select(Grade).where(Grade.code == "Unspecified"))
    variety = db.scalar(
        select(MarketVariety).where(
            MarketVariety.commodity_id == commodity_id,
            MarketVariety.name == "Unspecified",
        )
    )

    obs: list[tuple[date, Decimal]] = []
    if quintal is not None and grade is not None and variety is not None:
        rows = db.execute(
            select(PriceObservation.reported_date, PriceObservation.modal_price)
            .where(
                PriceObservation.market_id == market_id,
                PriceObservation.commodity_id == commodity_id,
                PriceObservation.variety_id == variety.id,
                PriceObservation.grade_id == grade.id,
                PriceObservation.unit_id == quintal.id,
                PriceObservation.reported_date <= eval_date,
                PriceObservation.is_simulated.is_(False),
                PriceObservation.modal_price.is_not(None),
            )
            .order_by(PriceObservation.reported_date.asc())
        ).all()
        obs = [(d, p) for d, p in rows if p is not None]

    latest_date_iso = obs[-1][0].isoformat() if obs else None
    latest_price_str = str(obs[-1][1]) if obs else None

    if not _is_supported_pune_onion(db, market_id, commodity_id):
        return {
            "available": False,
            "status": "unavailable",
            "reason": "Forecast unavailable for this market and commodity",
            "forecast_date": eval_date.isoformat(),
            "latest_reported_date": latest_date_iso,
            "latest_reported_price": latest_price_str,
            "unit_code": "QUINTAL",
            "horizons": [],
        }

    eval_art = artifact or load_eval_artifact()
    if eval_date < eval_art.evaluation_cutoff:
        return {
            "available": False,
            "status": "unavailable",
            "reason": "Forecast unavailable — evaluation results were not yet available on this date.",
            "forecast_date": eval_date.isoformat(),
            "latest_reported_date": latest_date_iso,
            "latest_reported_price": latest_price_str,
            "unit_code": "QUINTAL",
            "horizons": [],
        }

    if not obs or (eval_date - obs[-1][0]).days > MAX_FRESHNESS_DAYS:
        return {
            "available": False,
            "status": "unavailable",
            "reason": "Forecast unavailable — latest report is more than seven days old",
            "forecast_date": eval_date.isoformat(),
            "latest_reported_date": latest_date_iso,
            "latest_reported_price": latest_price_str,
            "unit_code": "QUINTAL",
            "horizons": [],
        }

    eligible: list[dict[str, Any]] = []
    for h in HORIZONS:
        spec = eval_art.horizons.get(h)
        if spec is None or not spec.publish:
            continue
        preds = predict_last_and_ses(obs, eval_date, spec.alpha)
        if preds is None:
            continue
        estimated_price = preds[1].quantize(Decimal("0.01"))
        eligible.append(
            {
                "horizon_days": h,
                "target_date": (eval_date + timedelta(days=h)).isoformat(),
                "estimated_price": str(estimated_price),
                "typical_backtest_error": str(spec.model_mae) if spec.model_mae is not None else None,
                "held_out_scored": spec.held_out_scored,
                "baseline_mae": str(spec.baseline_mae) if spec.baseline_mae is not None else None,
            }
        )

    if not eligible:
        return {
            "available": False,
            "status": "unavailable",
            "reason": "Forecast unavailable — no horizon passed publication thresholds.",
            "forecast_date": eval_date.isoformat(),
            "latest_reported_date": latest_date_iso,
            "latest_reported_price": latest_price_str,
            "unit_code": "QUINTAL",
            "horizons": [],
        }

    return {
        "available": True,
        "status": "available",
        "reason": None,
        "forecast_date": eval_date.isoformat(),
        "latest_reported_date": latest_date_iso,
        "latest_reported_price": latest_price_str,
        "unit_code": "QUINTAL",
        "horizons": eligible,
    }


def load_pune_onion_observations(db: Session) -> list[tuple[date, Decimal]]:
    """Load verified Pune (Pimpri) Onion modal prices in Rs./Quintal sorted by date."""
    market = _resolve_pune_pimpri_market(db)
    commodity = db.scalar(select(Commodity).where(func.lower(Commodity.name) == TARGET_COMMODITY.lower()))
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
            PriceObservation.is_simulated.is_(False),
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
