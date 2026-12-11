"""Unit tests for BurnWatch core logic modules."""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import pytest

from burnwatch.adapters.local.usage_csv import CsvUsageSource
from burnwatch.core.aggregator import aggregate_spend, sum_services
from burnwatch.core.drivers import compute_top_drivers
from burnwatch.core.fingerprint import compute_breach_id, compute_fingerprint
from burnwatch.core.forecast import compute_forecast
from burnwatch.core.tiers import (
    TIER_SEVERITY,
    compute_actual_tier,
    compute_effective_tier,
    compute_pct_used,
    format_display_tier,
    is_alertable_tier,
    validate_thresholds,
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


def test_configurable_thresholds_and_ieee754_boundaries() -> None:
    custom = (25.0, 57.0, 90.0)
    assert compute_actual_tier(24.99, custom) == "OK"
    assert compute_actual_tier(25.0, custom) == "WATCH"
    # (57.0 / 100.0) * 100.0 evaluates to 56.99999999999999 in IEEE-754 float
    pct = compute_pct_used(57.0, 100.0)
    assert pct == 57.0
    assert compute_actual_tier(pct, custom) == "WARN"
    assert compute_actual_tier(90.0, custom) == "CRIT"


def test_zero_invalid_budgets_and_negative_expenditure() -> None:
    assert compute_pct_used(0.0, 0.0) == 0.0
    assert compute_actual_tier(0.0, spend=0.0) == "OK"

    zero_pct = compute_pct_used(12.5, 0.0)
    assert zero_pct is None
    assert compute_actual_tier(zero_pct, spend=12.5) == "CRIT"

    with pytest.raises(ValueError, match="monthly_budget"):
        compute_pct_used(10.0, -100.0)
    with pytest.raises(ValueError, match="monthly_budget"):
        compute_pct_used(10.0, math.nan)
    with pytest.raises(ValueError, match="strictly ascending"):
        validate_thresholds((80.0, 50.0, 100.0))
    with pytest.raises(ValueError, match="strictly ascending"):
        validate_thresholds((0.0, 50.0, 100.0))

    neg_pct = compute_pct_used(-25.0, 500.0)
    assert neg_pct == -5.0
    assert compute_actual_tier(neg_pct) == "OK"
    fc_spend, fc_pct, method = compute_forecast(-25.0, 500.0, date(2026, 11, 15))
    assert method == "linear_run_rate"
    assert fc_spend == 0.0
    assert fc_pct == 0.0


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

    # Negative service credit nets total_spend while positive driver shares still sum to 100%
    net_drivers = compute_top_drivers({"EC2": 100.0, "RDS": 20.0, "S3": -40.0})
    assert sum(d.share_pct for d in net_drivers) == pytest.approx(100.0)
    assert compute_top_drivers({"S3": -20.0}) == []


def test_fingerprint_stability_and_changes() -> None:
    b1 = compute_breach_id("lab-ml", "2026-11")
    b2 = compute_breach_id("lab-ml", "2026-11")
    assert b1 == b2
    assert len(b1) == 64
    assert b1 != compute_breach_id("lab-ml", "2026-12")
    assert b1 != compute_breach_id("club-web", "2026-11")

    fp1 = compute_fingerprint("lab-ml", "2026-11", "FORECAST_CRIT", "EC2")
    fp2 = compute_fingerprint("lab-ml", "2026-11", "FORECAST_CRIT", "RDS")
    assert fp1 == fp2  # Driver shift alone must NOT change fingerprint
    assert fp1 != compute_fingerprint("lab-ml", "2026-11", "CRIT", "EC2")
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


def test_csv_negative_adjustments_duplicates_and_currency(tmp_path: Path) -> None:
    cur_csv = tmp_path / "cur.csv"
    cur_csv.write_text(
        "identity_line_item_id,identity_time_interval,line_item_line_item_type,line_item_currency_code,"
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "id-1,2026-11-05T00:00Z/2026-11-05T01:00Z,Usage,USD,2026-11-01,2026-11-05,EC2,100.00,lab-ml\n"
        "id-1,2026-11-05T00:00Z/2026-11-05T01:00Z,Usage,USD,2026-11-01,2026-11-05,EC2,100.00,lab-ml\n"
        "id-2,2026-11-05T01:00Z/2026-11-05T02:00Z,Credit,USD,2026-11-01,2026-11-05,EC2,-30.00,lab-ml\n"
        "id-3,2026-11-05T02:00Z/2026-11-05T03:00Z,Usage,EUR,2026-11-01,2026-11-05,S3,50.00,lab-ml\n",
        encoding="utf-8",
    )
    source = CsvUsageSource(cur_csv)
    rows = source.load_usage(date(2026, 11, 18), "2026-11")
    assert len(rows) == 2
    assert len(source.warnings) == 2
    assert any("duplicate CUR record" in w for w in source.warnings)
    assert any("unsupported currency 'EUR'" in w for w in source.warnings)

    totals = aggregate_spend(rows)
    assert sum_services(totals["lab-ml"]) == pytest.approx(70.0)


def test_csv_missing_columns_raises(tmp_path: Path) -> None:
    missing_csv = tmp_path / "missing.csv"
    missing_csv.write_text("col_a,col_b\n1,2\n", encoding="utf-8")
    source = CsvUsageSource(missing_csv)
    with pytest.raises(ValueError, match="missing required columns"):
        source.load_usage(date(2026, 11, 18), "2026-11")
