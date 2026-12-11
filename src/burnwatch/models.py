"""Data models for BurnWatch."""

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class UsageRow:
    """Single CUR-style usage line item."""

    billing_period: str
    usage_date: date
    product_code: str
    unblended_cost: float
    project_id: str
    line_item_id: str | None = None
    line_item_type: str | None = None
    currency: str = "USD"
    account_id: str | None = None


@dataclass
class Budget:
    """Per-project budget and notification rule."""

    project_id: str
    monthly_budget: float
    owner_name: str
    owner_email: str
    sms_enabled: bool = False
    thresholds: tuple[float, float, float] = (50.0, 80.0, 100.0)

    def to_dict(self) -> dict[str, Any]:
        """Serialize budget to a JSON-compatible dictionary."""
        return {
            "project_id": self.project_id,
            "monthly_budget": self.monthly_budget,
            "owner_name": self.owner_name,
            "owner_email": self.owner_email,
            "sms_enabled": self.sms_enabled,
            "thresholds": list(self.thresholds),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Budget":
        """Deserialize budget from a dictionary."""
        raw_thresholds = data.get("thresholds", [50.0, 80.0, 100.0])
        thresholds = (
            float(raw_thresholds[0]),
            float(raw_thresholds[1]),
            float(raw_thresholds[2]),
        )
        return cls(
            project_id=str(data["project_id"]),
            monthly_budget=float(data["monthly_budget"]),
            owner_name=str(data["owner_name"]),
            owner_email=str(data["owner_email"]),
            sms_enabled=bool(data.get("sms_enabled", False)),
            thresholds=thresholds,
        )


@dataclass(frozen=True)
class Driver:
    """Cost driver entry for a project."""

    service: str
    amount: float
    share_pct: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize driver to a dictionary."""
        return {
            "service": self.service,
            "amount": round(self.amount, 2),
            "share_pct": round(self.share_pct, 1),
        }


@dataclass
class ProjectStatus:
    """Evaluated cost and alert status for a single project."""

    project_id: str
    billing_period: str
    as_of: str
    spend: float
    monthly_budget: float | None
    pct_used: float | None
    actual_tier: str
    effective_tier: str
    display_tier: str
    forecast_spend: float | None
    forecast_pct: float | None
    forecast_method: str
    trigger: str
    top_drivers: list[Driver] = field(default_factory=list)
    owner_name: str = ""
    owner_email: str = ""
    sms_enabled: bool = False
    fingerprint: str | None = None
    last_alert_at: str | None = None
    is_unassigned: bool = False
    forecast_details: dict[str, Any] | None = None
    mom_comparison: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize project status to a JSON-compatible dictionary."""
        data = asdict(self)
        data["spend"] = round(self.spend, 2)
        if self.pct_used is not None:
            data["pct_used"] = round(self.pct_used, 1)
        if self.forecast_spend is not None:
            data["forecast_spend"] = round(self.forecast_spend, 2)
        if self.forecast_pct is not None:
            data["forecast_pct"] = round(self.forecast_pct, 1)
        data["top_drivers"] = [d.to_dict() for d in self.top_drivers]
        return data


@dataclass
class Alert:
    """Alert payload emitted when a project crosses a new threshold or #1 driver."""

    alert_id: str
    project_id: str
    billing_period: str
    as_of: str
    effective_tier: str
    display_tier: str
    trigger: str
    spend: float
    monthly_budget: float
    pct_used: float | None
    forecast_spend: float | None
    forecast_pct: float | None
    top_drivers: list[Driver]
    owner_name: str
    owner_email: str
    sms_enabled: bool
    fingerprint: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize alert to a JSON-compatible dictionary."""
        data = asdict(self)
        data["spend"] = round(self.spend, 2)
        if self.pct_used is not None:
            data["pct_used"] = round(self.pct_used, 1)
        if self.forecast_spend is not None:
            data["forecast_spend"] = round(self.forecast_spend, 2)
        if self.forecast_pct is not None:
            data["forecast_pct"] = round(self.forecast_pct, 1)
        data["top_drivers"] = [d.to_dict() for d in self.top_drivers]
        return data
