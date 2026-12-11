"""Linear run-rate month-end spend forecasting."""

from __future__ import annotations

import calendar
from datetime import date

from burnwatch.config import MIN_FORECAST_DAYS


def compute_forecast(
    spend: float,
    monthly_budget: float | None,
    as_of: date,
    min_forecast_days: int = MIN_FORECAST_DAYS,
) -> tuple[float | None, float | None, str]:
    """Compute `(forecast_spend, forecast_pct, method)` using linear daily run-rate.

    Returns `(None, None, "insufficient_days")` when `as_of.day < min_forecast_days`.
    """
    days_elapsed = as_of.day
    if days_elapsed < min_forecast_days:
        return None, None, "insufficient_days"

    days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]
    forecast_spend = (spend / days_elapsed) * days_in_month
    forecast_pct = None
    if monthly_budget is not None and monthly_budget > 0:
        forecast_pct = (forecast_spend / monthly_budget) * 100.0
    return forecast_spend, forecast_pct, "linear_run_rate"
