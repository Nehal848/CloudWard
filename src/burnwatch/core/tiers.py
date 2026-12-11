"""Tier classification and severity ordering for BurnWatch."""

from __future__ import annotations

from burnwatch.config import DEFAULT_THRESHOLDS

TIER_SEVERITY: dict[str, int] = {
    "OK": 0,
    "WATCH": 1,
    "WARN": 2,
    "FORECAST_CRIT": 3,
    "CRIT": 4,
}


def compute_actual_tier(
    pct_used: float,
    thresholds: tuple[float, float, float] = DEFAULT_THRESHOLDS,
) -> str:
    """Return actual spend tier from percentage used and (watch, warn, crit) thresholds."""
    watch, warn, crit = thresholds
    if pct_used >= crit:
        return "CRIT"
    if pct_used >= warn:
        return "WARN"
    if pct_used >= watch:
        return "WATCH"
    return "OK"


def compute_effective_tier(
    actual_tier: str,
    forecast_pct: float | None,
    crit_threshold: float = 100.0,
) -> str:
    """Upgrade to FORECAST_CRIT if forecast >= crit_threshold and actual is below CRIT."""
    if (
        forecast_pct is not None
        and forecast_pct >= crit_threshold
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
