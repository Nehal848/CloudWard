"""Explainable, non-destructive FinOps optimization recommendations."""

from __future__ import annotations

import hashlib
from typing import Any

from burnwatch.config import UNASSIGNED_PROJECT


def _rec_id(category: str, entity_id: str, billing_period: str, service: str = "") -> str:
    payload = f"{category}|{entity_id}|{billing_period}|{service}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def generate_recommendations(
    billing_period: str,
    projects: list[dict[str, Any]],
    allocation: dict[str, Any],
    historical: dict[str, Any],
    anomalies_result: dict[str, Any],
    status_overrides: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Generate evidence-backed, non-destructive recommendations with status tracking."""
    overrides = status_overrides or {}
    recs: list[dict[str, Any]] = []

    def _with_status(rec: dict[str, Any]) -> dict[str, Any]:
        ov = overrides.get(rec["recommendation_id"]) or {}
        rec["status"] = ov.get("status", "OPEN")
        rec["status_updated_by"] = ov.get("updated_by")
        rec["status_updated_at"] = ov.get("updated_at")
        rec["status_note"] = ov.get("note")
        return rec

    # 1. Unassigned / untagged spend visibility recommendation
    unassigned_pos = float(allocation.get("unassigned_positive_spend", 0.0) or 0.0)
    if unassigned_pos >= 10.0:
        untagged_svcs = [
            s for s in (allocation.get("service_attribution") or []) if s.get("unassigned_spend", 0.0) > 0
        ][:3]
        top_svc = untagged_svcs[0]["service"] if untagged_svcs else "Multiple"
        svc_summary = ", ".join(f"{s['service']} (${s['unassigned_spend']:.2f})" for s in untagged_svcs)
        rid = _rec_id("unassigned_spend_review", UNASSIGNED_PROJECT, billing_period)
        recs.append(
            _with_status(
                {
                    "recommendation_id": rid,
                    "category": "unassigned_spend_review",
                    "project_id": UNASSIGNED_PROJECT,
                    "account_id": None,
                    "service": top_svc,
                    "reason": "Significant untagged cloud spend lacks user_project attribution.",
                    "what_changed": f"${unassigned_pos:.2f} of positive spend has no project tag.",
                    "where": f"Top untagged services: {svc_summary or 'N/A'}",
                    "why_flagged": (
                        f"Tag coverage is {allocation.get('tag_coverage_pct')}% "
                        f"(${unassigned_pos:.2f} untagged out of ${allocation.get('total_positive_spend', 0.0):.2f} eligible)."
                    ),
                    "supporting_evidence": {
                        "unassigned_positive_spend": round(unassigned_pos, 2),
                        "tag_coverage_pct": allocation.get("tag_coverage_pct"),
                        "top_untagged_services": untagged_svcs,
                    },
                    "potential_impact": {
                        "type": "unattributed_spend_visibility",
                        "amount": round(unassigned_pos, 2),
                        "note": "Attribution gap exposure - CUR alone cannot prove savings without resource owner review.",
                    },
                    "confidence": "HIGH",
                    "suggested_next_action": (
                        "Audit untagged resources in AWS Resource Groups / Tag Editor and enforce "
                        "user_project tagging policies before evaluating right-sizing."
                    ),
                }
            )
        )

    # 2. Projects exceeding or projected to exceed budget (non-destructive investigation)
    for proj in projects:
        eff_tier = proj.get("effective_tier")
        if eff_tier not in ("CRIT", "FORECAST_CRIT"):
            continue
        pid = str(proj["project_id"])
        budget = float(proj.get("monthly_budget") or 0.0)
        spend = float(proj.get("spend") or 0.0)
        fc_spend = proj.get("forecast_spend")
        top_drivers = proj.get("top_drivers") or []
        top_svc = top_drivers[0]["service"] if top_drivers else "Multiple"
        overrun = max(0.0, (float(fc_spend) if fc_spend is not None else spend) - budget)
        rid = _rec_id("budget_overrun_investigation", pid, billing_period, top_svc)
        recs.append(
            _with_status(
                {
                    "recommendation_id": rid,
                    "category": "budget_overrun_investigation",
                    "project_id": pid,
                    "account_id": None,
                    "service": top_svc,
                    "reason": f"Project {pid} is in {proj.get('display_tier', eff_tier)} status.",
                    "what_changed": f"MTD spend reached ${spend:.2f} vs ${budget:.2f} monthly budget.",
                    "where": f"project={pid}, primary driver={top_svc}",
                    "why_flagged": (
                        f"Effective tier is {eff_tier} with top driver {top_svc} "
                        f"(${top_drivers[0]['amount']:.2f}, {top_drivers[0]['share_pct']:.1f}% share)."
                        if top_drivers
                        else f"Effective tier is {eff_tier}."
                    ),
                    "supporting_evidence": {
                        "spend": round(spend, 2),
                        "monthly_budget": round(budget, 2),
                        "forecast_spend": fc_spend,
                        "top_drivers": top_drivers[:3],
                        "mom_comparison": proj.get("mom_comparison"),
                    },
                    "potential_impact": {
                        "type": "projected_budget_overrun",
                        "amount": round(overrun, 2) if overrun > 0 else None,
                        "note": "Estimated budget overrun exposure; verify CloudWatch CPU/IOPS utilization before resizing or terminating resources.",
                    },
                    "confidence": "MEDIUM" if eff_tier == "FORECAST_CRIT" else "HIGH",
                    "suggested_next_action": (
                        f"Inspect {top_svc} utilization metrics (CloudWatch/Compute Optimizer) with owner "
                        f"{proj.get('owner_name', pid)} and verify whether workload growth is intentional."
                    ),
                }
            )
        )

    # 3. Recurring / major service expenditure increases vs prior comparable MTD
    if historical.get("comparison_status") != "no_prior_data":
        for svc_item in (historical.get("major_increases") or {}).get("services", []):
            delta = float(svc_item.get("delta_amount") or 0.0)
            mom_pct = svc_item.get("mom_change_pct")
            if delta < 25.0 or (mom_pct is not None and mom_pct < 30.0):
                continue
            svc_name = str(svc_item["service"])
            rid = _rec_id("recurring_service_increase", svc_name, billing_period, svc_name)
            pct_str = f"+{mom_pct:.1f}%" if mom_pct is not None else "above $0 prior baseline"
            recs.append(
                _with_status(
                    {
                        "recommendation_id": rid,
                        "category": "recurring_service_increase",
                        "project_id": None,
                        "account_id": None,
                        "service": svc_name,
                        "reason": f"{svc_name} spend grew significantly compared to prior comparable MTD.",
                        "what_changed": (
                            f"{svc_name} rose from ${svc_item['previous_spend']:.2f} to "
                            f"${svc_item['current_spend']:.2f} (+${delta:.2f}, {pct_str})."
                        ),
                        "where": f"service={svc_name} ({historical.get('comparison_status')})",
                        "why_flagged": f"MTD increase >= $25.00 (+${delta:.2f}) and >= 30% ({pct_str}).",
                        "supporting_evidence": {
                            "previous_comparable_spend": svc_item["previous_spend"],
                            "current_mtd_spend": svc_item["current_spend"],
                            "delta_amount": delta,
                            "mom_change_pct": mom_pct,
                            "comparison_status": historical.get("comparison_status"),
                        },
                        "potential_impact": {
                            "type": "mtd_spend_increase",
                            "amount": round(delta, 2),
                            "note": "Observed MTD spend increase vs prior period; savings depend on utilization validation.",
                        },
                        "confidence": "MEDIUM" if historical.get("is_partial_comparison") else "HIGH",
                        "suggested_next_action": (
                            f"Inspect {svc_name} usage types and CloudWatch utilization; if baseline growth is "
                            "confirmed steady-state, evaluate Savings Plans or storage lifecycle policies."
                        ),
                    }
                )
            )

    # 4. Anomaly-driven investigation recommendations
    for anom in anomalies_result.get("anomalies") or []:
        scope = str(anom["scope"])
        entity = str(anom["entity_id"])
        rid = _rec_id("anomaly_investigation", entity, billing_period, scope)
        recs.append(
            _with_status(
                {
                    "recommendation_id": rid,
                    "category": "anomaly_investigation",
                    "project_id": entity if scope == "project" else None,
                    "account_id": entity if scope == "account" else None,
                    "service": entity if scope == "service" else "Multiple",
                    "reason": anom["what_changed"],
                    "what_changed": anom["what_changed"],
                    "where": anom["where"],
                    "why_flagged": anom["why_flagged"],
                    "supporting_evidence": anom["evidence"],
                    "potential_impact": {
                        "type": "daily_anomaly_excess",
                        "amount": anom["delta_amount"],
                        "note": "Single-day excess above baseline median; verify whether spike is transient or ongoing.",
                    },
                    "confidence": "HIGH" if anom["severity"] == "HIGH" else "MEDIUM",
                    "suggested_next_action": anom["suggested_investigation"],
                }
            )
        )

    return recs
