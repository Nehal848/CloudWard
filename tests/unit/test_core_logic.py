"""Unit tests for BurnWatch core logic modules."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from burnwatch.adapters.local.usage_csv import CsvUsageSource
from burnwatch.core.aggregator import aggregate_spend, sum_services
from burnwatch.core.drivers import compute_top_drivers
from burnwatch.core.fingerprint import compute_fingerprint
from burnwatch.core.forecast import compute_forecast
from burnwatch.core.tiers import (
    TIER_SEVERITY,
    compute_actual_tier,
    compute_effective_tier,
    format_display_tier,
    is_alertable_tier,
)


def test_tier_boundaries() -> None:
    assert compute_actual_tier(0.0) == "OK"
    assert compute_actual_tier(49.99) == "OK"
    assert compute_actual_tier(50.0) == "WATCH"
    assert compute_actual_tier(79.99) == "WATCH"
    assert compute_actual_tier(80.0) == "WARN"
    assert compute_actual_tier(99.99) == "WARN"
    assert compute_actual_tier(100.0) == "CRIT"
    assert compute_actual_tier(150.0) == "CRIT"


def test_tier_severity_ordering() -> None:
    order = ["OK", "WATCH", "WARN", "FORECAST_CRIT", "CRIT"]
    assert [TIER_SEVERITY[t] for t in order] == [0, 1, 2, 3, 4]
    assert not is_alertable_tier("OK")
    assert is_alertable_tier("WATCH")
    assert is_alertable_tier("FORECAST_CRIT")


def test_forecast_min_days_and_run_rate() -> None:
    spend_fc, pct_fc, method = compute_forecast(120.0, 500.0, date(2026, 11, 6))
    assert spend_fc is None
    assert pct_fc is None
    assert method == "insufficient_days"

    spend_fc, pct_fc, method = compute_forecast(140.0, 500.0, date(2026, 11, 7))
    assert method == "linear_run_rate"
    assert spend_fc == pytest.approx(600.0)
    assert pct_fc == pytest.approx(120.0)

    # Day 1 -> None; Leap-year February (29 days)
    assert compute_forecast(50.0, 500.0, date(2026, 11, 1)) == (None, None, "insufficient_days")
    leap_fc, _, _ = compute_forecast(140.0, 500.0, date(2024, 2, 14))
    assert leap_fc == pytest.approx(290.0)


def test_forecast_crit_logic() -> None:
    assert compute_effective_tier("WARN", 137.3) == "FORECAST_CRIT"
    assert compute_effective_tier("OK", 100.0) == "FORECAST_CRIT"
    assert compute_effective_tier("CRIT", 150.0) == "CRIT"
    assert compute_effective_tier("WATCH", 93.3) == "WATCH"
    assert format_display_tier("FORECAST_CRIT") == "CRIT (forecast)"


def test_driver_ranking_and_other_line() -> None:
    services = {"EC2": 236.0, "RDS": 98.0, "S3": 41.0, "CloudWatch": 22.0, "Lambda": 15.0}
    drivers = compute_top_drivers(services)
    assert [d.service for d in drivers] == ["EC2", "RDS", "S3", "Other"]
    assert [round(d.amount, 2) for d in drivers] == [236.0, 98.0, 41.0, 37.0]
    assert sum(d.amount for d in drivers) == pytest.approx(412.0)
    assert sum(d.share_pct for d in drivers) == pytest.approx(100.0)


def test_fingerprint_stability_and_changes() -> None:
    fp1 = compute_fingerprint("lab-ml", "2026-11", "FORECAST_CRIT", "EC2")
    fp2 = compute_fingerprint("lab-ml", "2026-11", "FORECAST_CRIT", "EC2")
    assert fp1 == fp2
    assert len(fp1) == 64
    assert fp1 != compute_fingerprint("lab-ml", "2026-11", "CRIT", "EC2")
    assert fp1 != compute_fingerprint("lab-ml", "2026-11", "FORECAST_CRIT", "RDS")
    assert fp1 != compute_fingerprint("lab-ml", "2026-12", "FORECAST_CRIT", "EC2")


def test_csv_validation_and_unassigned(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-05,EC2,10.00,\n"
        "2026-11-01,2026-11-05,S3,-5.00,lab-ml\n"
        "2026-11-01,not-a-date,EC2,5.00,lab-ml\n"
        "2026-11-01,2026-11-20,EC2,99.00,lab-ml\n",
        encoding="utf-8",
    )
    source = CsvUsageSource(bad_csv)
    rows = source.load_usage(date(2026, 11, 18), "2026-11")
    assert len(rows) == 1
    assert rows[0].project_id == "unassigned"
    assert len(source.warnings) == 2

    totals = aggregate_spend(rows)
    assert sum_services(totals["unassigned"]) == pytest.approx(10.0)


def test_csv_missing_columns_raises(tmp_path: Path) -> None:
    missing_csv = tmp_path / "missing.csv"
    missing_csv.write_text("col_a,col_b\n1,2\n", encoding="utf-8")
    source = CsvUsageSource(missing_csv)
    with pytest.raises(ValueError, match="missing required columns"):
        source.load_usage(date(2026, 11, 18), "2026-11")
