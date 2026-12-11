"""Unit tests for Phase 3 FinOps intelligence calculations."""

from __future__ import annotations

from datetime import date

import pytest

from burnwatch.core.finops import (
    compute_account_breakdown,
    compute_forecast_details,
    compute_freshness,
    compute_historical_comparison,
    compute_tag_coverage,
    previous_billing_period_and_cutoff,
)
from burnwatch.models import UsageRow


def _row(
    d: date,
    svc: str,
    cost: float,
    proj: str = "lab-ml",
    acct: str | None = None,
    period: str | None = None,
    line_item_type: str | None = None,
) -> UsageRow:
    bp = period or f"{d.year:04d}-{d.month:02d}"
    return UsageRow(
        billing_period=bp,
        usage_date=d,
        product_code=svc,
        unblended_cost=cost,
        project_id=proj,
        line_item_type=line_item_type,
        account_id=acct,
    )


def test_tag_coverage_positive_basis_and_credits_separate() -> None:
    empty_cov = compute_tag_coverage([])
    assert empty_cov["total_spend"] == 0.0
    assert empty_cov["tag_coverage_pct"] is None
    assert empty_cov["missing_attribution"] == []

    # Credits only (zero positive spend) -> coverage is explicitly None, not 0% or 100%
    credits_only = compute_tag_coverage([_row(date(2026, 11, 10), "EC2", -50.0, "unassigned", line_item_type="Credit")])
    assert credits_only["tag_coverage_pct"] is None
    assert credits_only["unassigned_credits"] == pytest.approx(-50.0)

    # Challenge A example: $800 tagged +, $200 unassigned +, -$300 tagged credit, -$50 unassigned refund -> 80%
    rows = [
        _row(date(2026, 11, 10), "EC2", 800.0, "lab-ml", line_item_type="Usage"),
        _row(date(2026, 11, 10), "EC2", -300.0, "lab-ml", line_item_type="Credit"),
        _row(date(2026, 11, 10), "NAT Gateway", 200.0, "unassigned", line_item_type="Usage"),
        _row(date(2026, 11, 10), "NAT Gateway", -50.0, "unassigned", line_item_type="Refund"),
    ]
    cov = compute_tag_coverage(rows, budgeted_projects={"lab-ml"})
    assert cov["total_positive_spend"] == pytest.approx(1000.0)
    assert cov["tagged_positive_spend"] == pytest.approx(800.0)
    assert cov["unassigned_positive_spend"] == pytest.approx(200.0)
    assert cov["tagged_credits"] == pytest.approx(-300.0)
    assert cov["unassigned_credits"] == pytest.approx(-50.0)
    assert cov["credits_total"] == pytest.approx(-350.0)
    assert cov["total_spend"] == pytest.approx(650.0)
    assert cov["tag_coverage_pct"] == pytest.approx(80.0)
    assert cov["coverage_basis"] == "positive_eligible_spend"

    svc_map = {s["service"]: s for s in cov["service_attribution"]}
    assert svc_map["EC2"]["tag_coverage_pct"] == pytest.approx(100.0)
    assert svc_map["EC2"]["credits_total"] == pytest.approx(-300.0)
    assert svc_map["NAT Gateway"]["tag_coverage_pct"] == 0.0
    assert svc_map["NAT Gateway"]["credits_total"] == pytest.approx(-50.0)


def test_freshness_classifications_weekends_backfill_and_delay_sources() -> None:
    ts = "2026-11-18T12:00:00+00:00"
    unknown = compute_freshness([], date(2026, 11, 18), "2026-11", ts, ts)
    assert unknown["status"] == "UNKNOWN"
    assert unknown["delay_source"] == "no_data"
    assert unknown["latest_usage_date"] is None

    # Weekdays only (skipping weekends Nov 7-8, 14-15) up to Nov 18 -> CURRENT (NOT falsely INCOMPLETE!)
    weekdays = [
        _row(date(2026, 11, d), "EC2", 10.0)
        for d in range(1, 19)
        if date(2026, 11, d).weekday() < 5
    ]
    current_wk = compute_freshness(weekdays, date(2026, 11, 18), "2026-11", ts, ts)
    assert current_wk["status"] == "CURRENT"
    assert current_wk["is_provisional"] is True
    assert current_wk["days_without_usage_in_span"] > 0

    # Usage lags 2 days -> DELAYED (usage_data_lag)
    delayed_usage = compute_freshness([_row(date(2026, 11, 16), "EC2", 10.0)], date(2026, 11, 18), "2026-11", ts, ts)
    assert delayed_usage["status"] == "DELAYED"
    assert delayed_usage["delay_source"] == "usage_data_lag"

    # Usage is within 1d (Nov 19), but ingestion occurred 2 days before as_of (Nov 18 vs Nov 20) -> DELAYED (ingestion_lag)
    delayed_ingest = compute_freshness(
        [_row(date(2026, 11, 19), "EC2", 10.0)],
        date(2026, 11, 20),
        "2026-11",
        "2026-11-18T12:00:00+00:00",
        ts,
    )
    assert delayed_ingest["status"] == "DELAYED"
    assert delayed_ingest["delay_source"] == "ingestion_lag"
    assert delayed_ingest["ingestion_lag_days"] == 2

    # Usage lags > 3 days (Nov 12 as of Nov 18) -> INCOMPLETE, then backfill restores CURRENT
    stale = [_row(date(2026, 11, 12), "EC2", 10.0)]
    incomplete = compute_freshness(stale, date(2026, 11, 18), "2026-11", ts, ts)
    assert incomplete["status"] == "INCOMPLETE"

    backfilled = compute_freshness(
        stale + [_row(date(2026, 11, 18), "EC2", 10.0)], date(2026, 11, 18), "2026-11", ts, ts
    )
    assert backfilled["status"] == "CURRENT"
    assert backfilled["latest_usage_date"] == "2026-11-18"


def test_historical_comparison_calendar_and_credit_edges() -> None:
    assert previous_billing_period_and_cutoff(date(2026, 1, 31), "2026-01") == ("2025-12", date(2025, 12, 31))
    assert previous_billing_period_and_cutoff(date(2026, 3, 31), "2026-03") == ("2026-02", date(2026, 2, 28))
    assert previous_billing_period_and_cutoff(date(2024, 3, 31), "2024-03") == ("2024-02", date(2024, 2, 29))
    assert previous_billing_period_and_cutoff(date(2024, 2, 29), "2024-02") == ("2024-01", date(2024, 1, 29))
    assert previous_billing_period_and_cutoff(date(2026, 11, 1), "2026-11") == ("2026-10", date(2026, 10, 1))

    curr_d1 = [_row(date(2026, 11, 1), "EC2", 25.0, "lab-ml")]
    prev_d1 = [_row(date(2026, 10, 1), "EC2", 20.0, "lab-ml")]
    d1_cmp = compute_historical_comparison(
        curr_d1, prev_d1, date(2026, 11, 1), "2026-11", "2026-10", date(2026, 10, 1)
    )
    assert d1_cmp["comparison_status"] == "comparable_mtd"
    assert d1_cmp["mom_change_pct"] == pytest.approx(25.0)

    # Different max day -> partial_range_mismatch
    mismatch = compute_historical_comparison(
        [_row(date(2026, 11, 10), "EC2", 20.0)],
        [_row(date(2026, 10, 18), "EC2", 10.0)],
        date(2026, 11, 18),
        "2026-11",
        "2026-10",
        date(2026, 10, 18),
    )
    assert mismatch["comparison_status"] == "partial_range_mismatch"
    assert mismatch["is_partial_comparison"] is True

    # Negative prior-month net spend -> omit % delta and warn
    neg_prev = [_row(date(2026, 10, 1), "EC2", -50.0, "lab-ml", line_item_type="Credit")]
    neg_cmp = compute_historical_comparison(
        curr_d1, neg_prev, date(2026, 11, 1), "2026-11", "2026-10", date(2026, 10, 1)
    )
    assert neg_cmp["comparison_status"] == "negative_prior_baseline"
    assert neg_cmp["mom_change_pct"] is None
    assert neg_cmp["contains_credits_or_adjustments"] is True


def test_forecast_data_maturity_disclaimers() -> None:
    ts = "2026-11-18T12:00:00+00:00"
    insuff = compute_forecast_details(100.0, 500.0, date(2026, 11, 5), ts)
    assert insuff["data_quality"] == "INSUFFICIENT_DATA"
    assert "not predictive accuracy" in insuff["maturity_disclaimer"].lower()

    prov = compute_forecast_details(200.0, 500.0, date(2026, 11, 10), ts, freshness_status="CURRENT", active_usage_days=10)
    assert prov["data_quality"] == "PROVISIONAL"

    est = compute_forecast_details(
        412.0, 500.0, date(2026, 11, 18), ts, freshness_status="CURRENT", active_usage_days=18, previous_mtd_spend=320.0
    )
    assert est["data_quality"] == "ESTABLISHED"
    assert "not guarantee forecast accuracy" in est["data_quality_reason"].lower()


def test_multi_account_breakdown_never_merges_accounts() -> None:
    assert compute_account_breakdown([_row(date(2026, 11, 18), "EC2", 10.0)]) == {"available": False, "accounts": []}

    rows = [
        _row(date(2026, 11, 18), "EC2", 120.0, "lab-ml", acct="111111111111"),
        _row(date(2026, 11, 18), "EC2", -20.0, "lab-ml", acct="111111111111", line_item_type="Credit"),
        _row(date(2026, 11, 18), "S3", 30.0, "unassigned", acct="111111111111"),
        _row(date(2026, 11, 18), "EC2", 80.0, "lab-ml", acct="222222222222"),
    ]
    ab = compute_account_breakdown(rows)
    assert ab["available"] is True
    by_acct = {a["account_id"]: a for a in ab["accounts"]}
    assert by_acct["111111111111"]["total_spend"] == pytest.approx(130.0)
    assert by_acct["111111111111"]["credits_total"] == pytest.approx(-20.0)
    assert by_acct["111111111111"]["tag_coverage_pct"] == pytest.approx(80.0)
    assert by_acct["222222222222"]["total_spend"] == pytest.approx(80.0)
    assert by_acct["222222222222"]["tag_coverage_pct"] == pytest.approx(100.0)
