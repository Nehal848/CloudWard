"""Linear run-rate month-end spend forecasting."""

from __future__ import annotations

import calendar
import math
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
    Clamps negative net spend run-rates to 0.0 so credits do not produce negative forecasts.
    """
    if not math.isfinite(spend):
        raise ValueError("spend must be a finite number")
    days_elapsed = as_of.day
    if days_elapsed < min_forecast_days:
        return None, None, "insufficient_days"

    days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]
    effective_spend = max(0.0, spend)
    forecast_spend = (effective_spend / days_elapsed) * days_in_month
    forecast_pct = None
    if monthly_budget is not None and monthly_budget > 0:
        forecast_pct = round((forecast_spend / monthly_budget) * 100.0, 9)
    return forecast_spend, forecast_pct, "linear_run_rate"
