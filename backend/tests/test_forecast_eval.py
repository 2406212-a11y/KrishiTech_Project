from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.modules.market.forecast_eval import (
    evaluate_series,
    held_out_window_start,
    predict_last_and_ses,
)


def _daily_series(start: date, prices: list[int]) -> list[tuple[date, Decimal]]:
    return [(start + timedelta(days=i), Decimal(str(p))) for i, p in enumerate(prices)]


def test_no_future_data_leakage_at_origin() -> None:
    obs_short = _daily_series(date(2025, 1, 1), [1000, 1100, 1200, 1300])
    obs_with_future = obs_short + _daily_series(date(2025, 1, 5), [9000, 9500, 9900])

    origin = date(2025, 1, 4)
    assert predict_last_and_ses(obs_short, origin, 0.3) == predict_last_and_ses(
        obs_with_future, origin, 0.3
    )


def test_missing_reporting_dates_and_stale_origin_skipping() -> None:
    # 10-day gap between 2025-01-01 and 2025-01-11, then daily until 2026-02-01
    obs: list[tuple[date, Decimal]] = [(date(2025, 1, 1), Decimal("1000"))]
    d = date(2025, 1, 11)
    while d <= date(2026, 2, 1):
        obs.append((d, Decimal("1200")))
        d += timedelta(days=1)

    # Origin on 2025-01-09 is 8 days after 2025-01-01 -> stale (> 7 days)
    assert predict_last_and_ses(obs, date(2025, 1, 9), 0.3) is None
    # Origin on 2025-01-08 is exactly 7 days after 2025-01-01 -> allowed
    assert predict_last_and_ses(obs, date(2025, 1, 8), 0.3) is not None

    report = evaluate_series(obs, as_of_date=date(2026, 2, 10))
    # Days 2025-01-09 and 2025-01-10 are >7 days after 2025-01-01 -> 2 skipped origins
    assert report.origins_skipped_stale == 2
    # 2026-02-10 is 9 days after 2026-02-01 -> as_of_fresh is False
    assert report.as_of_fresh is False
    assert all(not r.show_as_of for r in report.rows)


def test_held_out_split_and_publication_thresholds() -> None:
    assert held_out_window_start(date(2026, 12, 1)) == date(2025, 12, 2)

    # Case 1: Fewer than 30 held-out scored predictions -> publish must be False
    short_obs: list[tuple[date, Decimal]] = []
    d = date(2024, 1, 1)
    while d <= date(2025, 12, 1):
        short_obs.append((d, Decimal("1000")))
        d += timedelta(days=1)
    # Add only 10 observations in the final 12 months
    for i in range(1, 11):
        short_obs.append((date(2026, 11, 20) + timedelta(days=i), Decimal("1000")))
    short_rep = evaluate_series(short_obs)
    assert all(r.held_out_scored < 30 and not r.publish for r in short_rep.rows)

    # Case 2: >= 30 held-out observations with noisy mean-reverting series where SES beats last-price
    noisy_obs: list[tuple[date, Decimal]] = []
    d = date(2024, 6, 1)
    i = 0
    while d <= date(2026, 12, 1):
        # Alternating +-200 around 2000: last-price error is 400 at h=1, SES(alpha<0.5) has smaller MAE
        price = Decimal("2200") if i % 2 == 0 else Decimal("1800")
        noisy_obs.append((d, price))
        d += timedelta(days=1)
        i += 1
    noisy_rep = evaluate_series(noisy_obs, as_of_date=date(2026, 12, 1))
    h1 = noisy_rep.rows[0]
    assert h1.horizon_days == 1
    assert h1.held_out_scored >= 30
    assert h1.model_mae is not None and h1.baseline_mae is not None
    assert h1.model_mae < h1.baseline_mae
    assert h1.publish is True
    assert h1.show_as_of is True

    # Case 3: Constant series -> model_mae == baseline_mae (not strictly lower) -> publish False
    flat_obs = _daily_series(date(2024, 6, 1), [2000] * 600)
    flat_rep = evaluate_series(flat_obs)
    assert all(
        r.held_out_scored >= 30 and r.model_mae == r.baseline_mae and not r.publish
        for r in flat_rep.rows
    )
