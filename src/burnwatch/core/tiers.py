"""Tier classification and severity ordering for CloudWard."""

from __future__ import annotations

import math

from burnwatch.config import DEFAULT_THRESHOLDS

TIER_SEVERITY: dict[str, int] = {
    "OK": 0,
    "WATCH": 1,
    "WARN": 2,
    "FORECAST_CRIT": 3,
    "CRIT": 4,
}


def validate_thresholds(thresholds: tuple[float, float, float]) -> tuple[float, float, float]:
    """Validate `(watch, warn, crit)` thresholds are finite, positive, and strictly ascending."""
    if len(thresholds) != 3:
        raise ValueError("thresholds must have exactly 3 values: (watch, warn, crit)")
    watch, warn, crit = (float(thresholds[0]), float(thresholds[1]), float(thresholds[2]))
    if not all(math.isfinite(t) for t in (watch, warn, crit)):
        raise ValueError("thresholds must be finite numbers")
    if not (0 < watch < warn < crit):
        raise ValueError("thresholds must be strictly ascending and positive")
    return watch, warn, crit


def compute_pct_used(spend: float, monthly_budget: float) -> float | None:
    """Compute budget utilization percentage, validating budget and handling zero budgets."""
    if not math.isfinite(spend):
        raise ValueError("spend must be a finite number")
    if not math.isfinite(monthly_budget) or monthly_budget < 0:
        raise ValueError(f"monthly_budget must be finite and non-negative, got {monthly_budget!r}")
    if monthly_budget == 0:
        return 0.0 if spend <= 0 else None
    return round((spend / monthly_budget) * 100.0, 9)


def compute_actual_tier(
    pct_used: float | None,
    thresholds: tuple[float, float, float] = DEFAULT_THRESHOLDS,
    spend: float | None = None,
) -> str:
    """Return actual spend tier from percentage used and (watch, warn, crit) thresholds.

    When `pct_used` is None (e.g. positive spend on a zero budget), treats positive
    `spend` as CRIT and non-positive `spend` as OK.
    """
    watch, warn, crit = validate_thresholds(thresholds)
    if pct_used is None:
        if spend is not None and spend > 0:
            return "CRIT"
        return "OK"
    if not math.isfinite(pct_used):
        raise ValueError("pct_used must be finite")
    normalized_pct = round(pct_used, 9)
    if normalized_pct >= crit:
        return "CRIT"
    if normalized_pct >= warn:
        return "WARN"
    if normalized_pct >= watch:
        return "WATCH"
    return "OK"


def compute_effective_tier(
    actual_tier: str,
    forecast_pct: float | None,
    crit_threshold: float = 100.0,
) -> str:
    """Upgrade to FORECAST_CRIT if forecast >= crit_threshold and actual is below CRIT."""
    if actual_tier not in TIER_SEVERITY:
        raise ValueError(f"Unknown actual_tier: {actual_tier!r}")
    if (
        forecast_pct is not None
        and math.isfinite(forecast_pct)
        and round(forecast_pct, 9) >= crit_threshold
        and TIER_SEVERITY[actual_tier] < TIER_SEVERITY["CRIT"]
    ):
        return "FORECAST_CRIT"
    return actual_tier


def format_display_tier(effective_tier: str) -> str:
    """Format internal tier name for human display."""
    if effective_tier == "FORECAST_CRIT":
        return "CRIT (forecast)"
    return effective_tier


def is_alertable_tier(effective_tier: str) -> bool:
    """Return True when effective_tier is WATCH or higher."""
    return TIER_SEVERITY.get(effective_tier, 0) >= TIER_SEVERITY["WATCH"]
