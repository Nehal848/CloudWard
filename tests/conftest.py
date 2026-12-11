"""Shared pytest fixtures for CloudWard unit and integration tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from burnwatch.config import get_project_root
from burnwatch.models import Alert, Driver


@pytest.fixture()
def sample_workspace(tmp_path: Path) -> Path:
    """Copy sample CSV and budgets.json into an isolated temp workspace."""
    root = get_project_root()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "data" / "usage_sample.csv", data_dir / "usage_sample.csv")
    shutil.copy2(root / "data" / "budgets.json", data_dir / "budgets.json")
    return tmp_path


@pytest.fixture()
def sample_alert() -> Alert:
    """Return a representative Alert instance for notifier/summary tests."""
    return Alert(
        alert_id="2026-11-18_lab-ml_FORECAST_CRIT",
        project_id="lab-ml",
        billing_period="2026-11",
        as_of="2026-11-18",
        effective_tier="FORECAST_CRIT",
        display_tier="CRIT (forecast)",
        trigger="forecast",
        spend=412.0,
        monthly_budget=500.0,
        pct_used=82.4,
        forecast_spend=686.67,
        forecast_pct=137.3,
        top_drivers=[
            Driver("EC2", 236.0, 57.3),
            Driver("RDS", 98.0, 23.8),
            Driver("S3", 41.0, 10.0),
            Driver("Other", 37.0, 9.0),
        ],
        owner_name="Maya Lin",
        owner_email="maya.lin@example.edu",
        sms_enabled=True,
        fingerprint="abc123",
        created_at="2026-11-18T12:00:00+00:00",
    )
