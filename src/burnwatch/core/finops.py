"""Pure FinOps intelligence calculations (allocation, freshness, MoM, forecast, accounts)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from burnwatch.adapters.local.usage_csv import CREDIT_ADJUSTMENT_TYPES
from burnwatch.config import (
    FRESHNESS_CURRENT_MAX_LAG_DAYS,
    FRESHNESS_DELAYED_MAX_LAG_DAYS,
    MIN_FORECAST_DAYS,
    UNASSIGNED_PROJECT,
)
from burnwatch.core.forecast import compute_forecast
from burnwatch.models import UsageRow


def is_credit_or_adjustment(row: UsageRow) -> bool:
    """Return True if a usage row is a credit, refund, or negative adjustment per Phase 1 rules."""
    if row.unblended_cost < 0:
        return True
    return bool(row.line_item_type and row.line_item_type.strip().lower() in CREDIT_ADJUSTMENT_TYPES)


def compute_tag_coverage(
    rows: list[UsageRow],
    budgeted_projects: set[str] | None = None,
) -> dict[str, Any]:
    """Compute cost allocation coverage on positive eligible spend, reporting credits separately."""
    tagged_positive = 0.0
    unassigned_positive = 0.0
    tagged_credits = 0.0
    unassigned_credits = 0.0
    unbudgeted_tagged_spend = 0.0
    unbudgeted_totals: dict[str, float] = defaultdict(float)
    svc_tagged_pos: dict[str, float] = defaultdict(float)
    svc_unassigned_pos: dict[str, float] = defaultdict(float)
    svc_credits: dict[str, float] = defaultdict(float)

    for row in rows:
        amt = row.unblended_cost
        is_adj = is_credit_or_adjustment(row)
        if row.project_id == UNASSIGNED_PROJECT:
            if not is_adj and amt >= 0:
                unassigned_positive += amt
                svc_unassigned_pos[row.product_code] += amt
            else:
                unassigned_credits += amt
                svc_credits[row.product_code] += amt
        else:
            if not is_adj and amt >= 0:
                tagged_positive += amt
                svc_tagged_pos[row.product_code] += amt
            else:
                tagged_credits += amt
                svc_credits[row.product_code] += amt
            if budgeted_projects is not None and row.project_id not in budgeted_projects:
                unbudgeted_tagged_spend += amt
                unbudgeted_totals[row.project_id] += amt

    total_positive = tagged_positive + unassigned_positive
    credits_total = tagged_credits + unassigned_credits
    tagged_net = tagged_positive + tagged_credits
    unassigned_net = unassigned_positive + unassigned_credits
    total_net = tagged_net + unassigned_net

    coverage_pct: float | None = (
        round((tagged_positive / total_positive) * 100.0, 2) if total_positive > 0 else None
    )

    missing_attribution: list[dict[str, Any]] = []
    if round(unassigned_positive, 2) > 0 or round(unassigned_net, 2) != 0:
        missing_attribution.append(
            {
                "project_id": UNASSIGNED_PROJECT,
                "reason": "missing_project_tag",
                "spend": round(unassigned_net, 2),
                "positive_spend": round(unassigned_positive, 2),
            }
        )
    for proj_id, amt in sorted(unbudgeted_totals.items(), key=lambda x: (-x[1], x[0])):
        missing_attribution.append(
            {
                "project_id": proj_id,
                "reason": "no_budget_configured",
                "spend": round(amt, 2),
            }
        )

    all_services = sorted(
        set(svc_tagged_pos.keys()) | set(svc_unassigned_pos.keys()) | set(svc_credits.keys())
    )
    service_attribution: list[dict[str, Any]] = []
    for svc in all_services:
        t_pos = svc_tagged_pos.get(svc, 0.0)
        u_pos = svc_unassigned_pos.get(svc, 0.0)
        c_amt = svc_credits.get(svc, 0.0)
        s_pos_total = t_pos + u_pos
        s_cov: float | None = round((t_pos / s_pos_total) * 100.0, 2) if s_pos_total > 0 else None
        service_attribution.append(
            {
                "service": svc,
                "total_spend": round(s_pos_total + c_amt, 2),
                "positive_total_spend": round(s_pos_total, 2),
                "tagged_spend": round(t_pos, 2),
                "unassigned_spend": round(u_pos, 2),
                "credits_total": round(c_amt, 2),
                "tag_coverage_pct": s_cov,
            }
        )
    service_attribution.sort(
        key=lambda s: (-s["unassigned_spend"], -s["positive_total_spend"], s["service"])
    )

    return {
        "total_spend": round(total_net, 2),
        "tagged_spend": round(tagged_net, 2),
        "unassigned_spend": round(unassigned_net, 2),
        "total_positive_spend": round(total_positive, 2),
        "tagged_positive_spend": round(tagged_positive, 2),
        "unassigned_positive_spend": round(unassigned_positive, 2),
        "credits_total": round(credits_total, 2),
        "tagged_credits": round(tagged_credits, 2),
        "unassigned_credits": round(unassigned_credits, 2),
        "unbudgeted_tagged_spend": round(unbudgeted_tagged_spend, 2),
        "tag_coverage_pct": coverage_pct,
        "coverage_basis": "positive_eligible_spend",
        "missing_attribution": missing_attribution,
        "service_attribution": service_attribution,
    }


def compute_freshness(
    rows: list[UsageRow],
    as_of: date,
    billing_period: str,
    ingested_at: str,
    last_execution_at: str,
    current_max_lag_days: int = FRESHNESS_CURRENT_MAX_LAG_DAYS,
    delayed_max_lag_days: int = FRESHNESS_DELAYED_MAX_LAG_DAYS,
) -> dict[str, Any]:
    """Assess billing data recency without penalizing weekends or zero-usage days."""
    if current_max_lag_days < 0 or delayed_max_lag_days < current_max_lag_days:
        raise ValueError("Invalid freshness lag thresholds")

    ingested_date = datetime.fromisoformat(ingested_at).date()
    ingestion_lag_days = max(0, (as_of - ingested_date).days)

    if not rows:
        return {
            "status": "UNKNOWN",
            "billing_period": billing_period,
            "as_of": as_of.isoformat(),
            "latest_usage_date": None,
            "lag_days": None,
            "usage_lag_days": None,
            "ingestion_lag_days": ingestion_lag_days,
            "delay_source": "no_data",
            "active_usage_days": 0,
            "days_without_usage_in_span": None,
            "ingested_at": ingested_at,
            "last_execution_at": last_execution_at,
            "is_provisional": True,
            "note": f"No billing usage records available for {billing_period} as of {as_of.isoformat()}.",
        }

    usage_dates = {r.usage_date for r in rows}
    latest_date = max(usage_dates)
    usage_lag_days = max(0, (as_of - latest_date).days)
    days_without_usage = max(0, latest_date.day - len(usage_dates))

    usage_delayed = usage_lag_days > current_max_lag_days
    ingestion_delayed = ingestion_lag_days > current_max_lag_days
    if usage_delayed and ingestion_delayed:
        delay_source = "both"
    elif usage_delayed:
        delay_source = "usage_data_lag"
    elif ingestion_delayed:
        delay_source = "ingestion_lag"
    else:
        delay_source = "none"

    if usage_lag_days > delayed_max_lag_days:
        status = "INCOMPLETE"
        note = (
            f"Latest usage date {latest_date.isoformat()} lags {as_of.isoformat()} by {usage_lag_days} day(s) "
            f"(> {delayed_max_lag_days}d); billing period data is incomplete."
        )
    elif usage_delayed or ingestion_delayed:
        status = "DELAYED"
        note = (
            f"Delay detected ({delay_source}): usage lag={usage_lag_days}d, "
            f"ingestion lag={ingestion_lag_days}d (threshold <= {current_max_lag_days}d)."
        )
    else:
        status = "CURRENT"
        note = (
            f"Latest usage date {latest_date.isoformat()} is within {current_max_lag_days}d of {as_of.isoformat()}; "
            "provisional - recent CUR charges may still be finalizing."
        )

    return {
        "status": status,
        "billing_period": billing_period,
        "as_of": as_of.isoformat(),
        "latest_usage_date": latest_date.isoformat(),
        "lag_days": usage_lag_days,
        "usage_lag_days": usage_lag_days,
        "ingestion_lag_days": ingestion_lag_days,
        "delay_source": delay_source,
        "active_usage_days": len(usage_dates),
        "days_without_usage_in_span": days_without_usage,
        "ingested_at": ingested_at,
        "last_execution_at": last_execution_at,
        "is_provisional": True,
        "note": note,
    }


def previous_billing_period_and_cutoff(as_of: date, billing_period: str) -> tuple[str, date]:
    """Return `(prev_billing_period, prev_as_of_cutoff)` aligned by day-of-month."""
    year_str, month_str = billing_period.split("-", 1)
    year, month = int(year_str), int(month_str)
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    prev_period = f"{prev_year:04d}-{prev_month:02d}"
    prev_days = calendar.monthrange(prev_year, prev_month)[1]
    prev_cutoff = date(prev_year, prev_month, min(as_of.day, prev_days))
    return prev_period, prev_cutoff


def _pct_delta(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return round(((current - previous) / previous) * 100.0, 2)


def compute_historical_comparison(
    current_rows: list[UsageRow],
    previous_rows: list[UsageRow],
    as_of: date,
    current_period: str,
    previous_period: str,
    previous_cutoff: date,
    budgeted_projects: set[str] | None = None,
) -> dict[str, Any]:
    """Compare current MTD spend vs aligned previous-month MTD spend by project and service."""
    curr_total = sum(r.unblended_cost for r in current_rows)
    prev_total = sum(r.unblended_cost for r in previous_rows)
    delta_total = curr_total - prev_total
    mom_pct = _pct_delta(curr_total, prev_total)

    curr_dates = {r.usage_date for r in current_rows}
    prev_dates = {r.usage_date for r in previous_rows}
    curr_max_day = max(curr_dates).day if curr_dates else 0
    prev_max_day = max(prev_dates).day if prev_dates else 0
    has_credits = any(is_credit_or_adjustment(r) for r in current_rows) or any(
        is_credit_or_adjustment(r) for r in previous_rows
    )

    is_partial = (
        (not previous_rows)
        or (curr_max_day != prev_max_day)
        or (as_of.day != previous_cutoff.day)
    )
    if not previous_rows:
        status = "no_prior_data"
        note = f"No historical usage records found for {previous_period} through {previous_cutoff.isoformat()}."
    elif prev_total < 0:
        status = "negative_prior_baseline"
        note = (
            f"Prior comparable period ({previous_period} days 1-{previous_cutoff.day}) had negative net spend "
            f"(${prev_total:.2f}); percentage change is omitted to avoid sign distortion."
        )
    elif curr_max_day != prev_max_day:
        status = "partial_range_mismatch"
        note = (
            f"Incomplete MTD alignment: {current_period} reaches day {curr_max_day} "
            f"({len(curr_dates)} active day(s)) vs {previous_period} day {prev_max_day} "
            f"({len(prev_dates)} active day(s))."
        )
    elif as_of.day != previous_cutoff.day:
        status = "month_length_adjusted"
        note = (
            f"Month-to-date ({current_period} days 1-{as_of.day}) vs shorter prior month "
            f"({previous_period} days 1-{previous_cutoff.day})."
        )
    else:
        status = "comparable_mtd"
        note = (
            f"Month-to-date ({current_period} days 1-{as_of.day}) vs comparable prior period "
            f"({previous_period} days 1-{previous_cutoff.day})."
        )

    if len(curr_dates) != len(prev_dates) and status == "comparable_mtd":
        note += f" Active usage days differ ({len(curr_dates)} vs {len(prev_dates)})."
    if has_credits:
        note += " Includes credits/refunds which may reflect usage from a different billing month."

    curr_proj: dict[str, float] = defaultdict(float)
    prev_proj: dict[str, float] = defaultdict(float)
    curr_svc: dict[str, float] = defaultdict(float)
    prev_svc: dict[str, float] = defaultdict(float)

    for r in current_rows:
        proj_key = (
            UNASSIGNED_PROJECT
            if (budgeted_projects is not None and r.project_id not in budgeted_projects)
            else r.project_id
        )
        curr_proj[proj_key] += r.unblended_cost
        curr_svc[r.product_code] += r.unblended_cost

    for r in previous_rows:
        proj_key = (
            UNASSIGNED_PROJECT
            if (budgeted_projects is not None and r.project_id not in budgeted_projects)
            else r.project_id
        )
        prev_proj[proj_key] += r.unblended_cost
        prev_svc[r.product_code] += r.unblended_cost

    projects_cmp: list[dict[str, Any]] = []
    for pid in sorted(set(curr_proj.keys()) | set(prev_proj.keys())):
        c_amt = curr_proj.get(pid, 0.0)
        p_amt = prev_proj.get(pid, 0.0)
        projects_cmp.append(
            {
                "project_id": pid,
                "current_spend": round(c_amt, 2),
                "previous_spend": round(p_amt, 2),
                "delta_amount": round(c_amt - p_amt, 2),
                "mom_change_pct": _pct_delta(c_amt, p_amt),
            }
        )
    projects_cmp.sort(key=lambda x: (-x["delta_amount"], x["project_id"]))

    services_cmp: list[dict[str, Any]] = []
    for svc in sorted(set(curr_svc.keys()) | set(prev_svc.keys())):
        c_amt = curr_svc.get(svc, 0.0)
        p_amt = prev_svc.get(svc, 0.0)
        services_cmp.append(
            {
                "service": svc,
                "current_spend": round(c_amt, 2),
                "previous_spend": round(p_amt, 2),
                "delta_amount": round(c_amt - p_amt, 2),
                "mom_change_pct": _pct_delta(c_amt, p_amt),
            }
        )
    services_cmp.sort(key=lambda x: (-x["delta_amount"], x["service"]))

    major_increases = {
        "projects": [p for p in projects_cmp if p["delta_amount"] > 0][:3],
        "services": [s for s in services_cmp if s["delta_amount"] > 0][:3],
    }

    return {
        "current_period": current_period,
        "previous_period": previous_period,
        "current_cutoff": as_of.isoformat(),
        "previous_cutoff": previous_cutoff.isoformat(),
        "current_spend": round(curr_total, 2),
        "previous_spend": round(prev_total, 2),
        "delta_amount": round(delta_total, 2),
        "mom_change_pct": mom_pct,
        "comparison_status": status,
        "is_partial_comparison": is_partial,
        "contains_credits_or_adjustments": has_credits,
        "comparison_note": note,
        "projects": projects_cmp,
        "services": services_cmp,
        "major_increases": major_increases,
    }


def compute_forecast_details(
    spend: float,
    monthly_budget: float | None,
    as_of: date,
    generated_at: str,
    freshness_status: str = "CURRENT",
    active_usage_days: int | None = None,
    previous_mtd_spend: float | None = None,
    min_forecast_days: int = MIN_FORECAST_DAYS,
) -> dict[str, Any]:
    """Return baseline linear forecast paired with data-maturity indicators (not accuracy)."""
    forecast_spend, forecast_pct, method = compute_forecast(
        spend, monthly_budget, as_of, min_forecast_days=min_forecast_days
    )
    days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]
    days_elapsed = as_of.day
    days_remaining = max(0, days_in_month - days_elapsed)

    if method == "insufficient_days" or (active_usage_days is not None and active_usage_days == 0):
        quality = "INSUFFICIENT_DATA"
        reason = (
            f"Data maturity only: {days_elapsed} elapsed day(s) (minimum {min_forecast_days} required)."
            if method == "insufficient_days"
            else "Data maturity only: no usage records available in the billing period."
        )
    elif freshness_status in ("DELAYED", "INCOMPLETE", "UNKNOWN") or days_elapsed < 14:
        quality = "PROVISIONAL"
        reason = (
            f"Data maturity only: {days_elapsed} elapsed day(s) with freshness={freshness_status}; "
            "does not measure predictive accuracy."
        )
    elif active_usage_days is not None and active_usage_days < min_forecast_days:
        quality = "PROVISIONAL"
        reason = (
            f"Data maturity only: {active_usage_days} active usage day(s) across {days_elapsed} elapsed days; "
            "does not measure predictive accuracy."
        )
    else:
        quality = "ESTABLISHED"
        reason = (
            f"Data maturity only: {days_elapsed} elapsed day(s) ({active_usage_days or days_elapsed} active) "
            "with CURRENT data; assumes linear run-rate and does not guarantee forecast accuracy."
        )

    historical_delta_pct = (
        _pct_delta(spend, previous_mtd_spend) if previous_mtd_spend is not None else None
    )

    return {
        "methodology": method,
        "generated_at": generated_at,
        "days_elapsed": days_elapsed,
        "days_remaining": days_remaining,
        "days_in_month": days_in_month,
        "actual_spend": round(spend, 2),
        "projected_spend": round(forecast_spend, 2) if forecast_spend is not None else None,
        "projected_budget_pct": round(forecast_pct, 1) if forecast_pct is not None else None,
        "data_quality": quality,
        "data_quality_reason": reason,
        "maturity_disclaimer": "Indicates data availability and period maturity only, not predictive accuracy.",
        "historical_mtd_delta_pct": historical_delta_pct,
    }


def compute_account_breakdown(rows: list[UsageRow]) -> dict[str, Any]:
    """Group expenditure by AWS account ID -> project -> service without merging accounts."""
    if not any(r.account_id for r in rows):
        return {"available": False, "accounts": []}

    acct_proj_svc: dict[str, dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(float))
    )
    acct_svc: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    acct_tagged_pos: dict[str, float] = defaultdict(float)
    acct_unassigned_pos: dict[str, float] = defaultdict(float)
    acct_credits: dict[str, float] = defaultdict(float)
    acct_unassigned_net: dict[str, float] = defaultdict(float)
    acct_total_net: dict[str, float] = defaultdict(float)

    for r in rows:
        acct = r.account_id or "unknown"
        amt = r.unblended_cost
        is_adj = is_credit_or_adjustment(r)
        acct_proj_svc[acct][r.project_id][r.product_code] += amt
        acct_svc[acct][r.product_code] += amt
        acct_total_net[acct] += amt
        if r.project_id == UNASSIGNED_PROJECT:
            acct_unassigned_net[acct] += amt
            if not is_adj and amt >= 0:
                acct_unassigned_pos[acct] += amt
            else:
                acct_credits[acct] += amt
        else:
            if not is_adj and amt >= 0:
                acct_tagged_pos[acct] += amt
            else:
                acct_credits[acct] += amt

    accounts: list[dict[str, Any]] = []
    for acct_id in sorted(acct_proj_svc.keys()):
        t_pos = acct_tagged_pos.get(acct_id, 0.0)
        u_pos = acct_unassigned_pos.get(acct_id, 0.0)
        pos_total = t_pos + u_pos
        cov: float | None = round((t_pos / pos_total) * 100.0, 2) if pos_total > 0 else None
        total_net = acct_total_net.get(acct_id, 0.0)
        unassigned_net = acct_unassigned_net.get(acct_id, 0.0)
        credits_amt = acct_credits.get(acct_id, 0.0)

        projects_list: list[dict[str, Any]] = []
        for pid, svc_map in acct_proj_svc[acct_id].items():
            p_total = sum(svc_map.values())
            projects_list.append(
                {
                    "project_id": pid,
                    "spend": round(p_total, 2),
                    "services": [
                        {"service": s, "spend": round(a, 2)}
                        for s, a in sorted(svc_map.items(), key=lambda x: (-x[1], x[0]))
                    ],
                }
            )
        projects_list.sort(key=lambda p: (-p["spend"], p["project_id"]))

        services_list = [
            {"service": s, "spend": round(a, 2)}
            for s, a in sorted(acct_svc[acct_id].items(), key=lambda x: (-x[1], x[0]))
        ]
        accounts.append(
            {
                "account_id": acct_id,
                "total_spend": round(total_net, 2),
                "tagged_spend": round(total_net - unassigned_net, 2),
                "unassigned_spend": round(unassigned_net, 2),
                "credits_total": round(credits_amt, 2),
                "tag_coverage_pct": cov,
                "projects": projects_list,
                "services": services_list,
            }
        )

    accounts.sort(key=lambda a: (-a["total_spend"], a["account_id"]))
    return {"available": True, "accounts": accounts}
