"""Spend evaluation, tier escalation, driver ranking, and Breach Fingerprint logic."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EvaluationResult:
    """Evaluated spend, forecast, tier, top drivers, and fingerprint for one project."""

    project: str
    period: str
    budget: float
    total_spend: float
    pct_used: float
    forecast_spend: float
    forecast_pct: float
    base_tier: str
    tier: str
    escalated_by_forecast: bool
    top_drivers: list[dict[str, Any]]
    top_driver_name: str
    fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize evaluation to a JSON-compatible dictionary."""
        return {
            "project": self.project,
            "period": self.period,
            "budget": round(self.budget, 2),
            "total_spend": round(self.total_spend, 2),
            "pct_used": round(self.pct_used, 2),
            "forecast_spend": round(self.forecast_spend, 2),
            "forecast_pct": round(self.forecast_pct, 2),
            "base_tier": self.base_tier,
            "tier": self.tier,
            "escalated_by_forecast": self.escalated_by_forecast,
            "top_drivers": self.top_drivers,
            "top_driver_name": self.top_driver_name,
            "fingerprint": self.fingerprint,
        }


def classify_tier(pct_used: float, thresholds: tuple[float, float, float] = (50.0, 80.0, 100.0)) -> str:
    """Map budget percentage used to OK, WATCH, WARN, or CRIT."""
    watch, warn, crit = thresholds
    if pct_used >= crit:
        return "CRIT"
    if pct_used >= warn:
        return "WARN"
    if pct_used >= watch:
        return "WATCH"
    return "OK"


def rank_top_drivers(service_spend: dict[str, float], top_n: int = 3) -> list[dict[str, Any]]:
    """Return top `top_n` AWS services sorted by spend descending."""
    ordered = sorted(
        ((svc, amt) for svc, amt in service_spend.items() if amt > 0),
        key=lambda item: (-item[1], item[0]),
    )
    return [{"service": svc, "spend": round(amt, 2)} for svc, amt in ordered[:top_n]]


def compute_fingerprint(project: str, period: str, tier: str, top_driver_name: str) -> str:
    """Compute SHA-256 Breach Fingerprint from project, period, tier, and #1 driver name."""
    raw = f"{project}|{period}|{tier}|{top_driver_name}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_project(
    project: str,
    service_spend: dict[str, float],
    budget: float,
    day_of_month: int,
    days_in_month: int,
    period: str,
    thresholds: tuple[float, float, float] = (50.0, 80.0, 100.0),
) -> EvaluationResult:
    """Evaluate month-to-date spend, linear forecast, tier escalation, and fingerprint."""
    total_spend = round(sum(service_spend.values()), 2)
    pct_used = (total_spend / budget) * 100.0 if budget > 0 else 0.0
    forecast_spend = (total_spend / max(day_of_month, 1)) * days_in_month
    forecast_pct = (forecast_spend / budget) * 100.0 if budget > 0 else 0.0

    base_tier = classify_tier(pct_used, thresholds)
    crit_threshold = thresholds[2]
    escalated_by_forecast = forecast_pct >= crit_threshold and base_tier != "CRIT"
    tier = "CRIT" if escalated_by_forecast else base_tier

    top_drivers = rank_top_drivers(service_spend, top_n=3)
    top_driver_name = top_drivers[0]["service"] if top_drivers else "None"
    fingerprint = compute_fingerprint(project, period, tier, top_driver_name)

    return EvaluationResult(
        project=project,
        period=period,
        budget=budget,
        total_spend=total_spend,
        pct_used=pct_used,
        forecast_spend=forecast_spend,
        forecast_pct=forecast_pct,
        base_tier=base_tier,
        tier=tier,
        escalated_by_forecast=escalated_by_forecast,
        top_drivers=top_drivers,
        top_driver_name=top_driver_name,
        fingerprint=fingerprint,
    )
