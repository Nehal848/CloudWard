"""Unit and synthetic-evaluation tests for Phase 4 cost intelligence."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

from burnwatch.core.anomaly import detect_anomalies
from burnwatch.core.forecast_eval import evaluate_forecast_models
from burnwatch.core.recommendations import generate_recommendations
from burnwatch.models import UsageRow

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from evaluate_phase4 import run_evaluation


def test_anomaly_detection_skips_insufficient_baseline_and_recurring_weekday() -> None:
    # Fewer than 7 baseline days -> skipped safely
    short_rows = [
        UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0 if d < 5 else 200.0, "lab-ml")
        for d in range(1, 6)
    ]
    res_short = detect_anomalies(short_rows, [], date(2026, 11, 5), "2026-11", min_baseline_days=7)
    assert res_short["anomalies"] == []
    assert res_short["skipped_insufficient_baseline"] >= 1

    # Recurring Monday batch job ($40 every Monday vs $5 Tue-Sun) -> NOT flagged on Monday Nov 16
    rows = []
    for day in range(1, 17):
        d = date(2026, 11, day)
        amt = 40.0 if d.weekday() == 0 else 5.0
        rows.append(UsageRow("2026-11", d, "EC2", amt, "batch-etl"))
    nov16 = date(2026, 11, 16)  # Monday
    assert nov16.weekday() == 0
    res_mon = detect_anomalies(rows, [], nov16, "2026-11")
    assert res_mon["anomalies"] == []
    assert res_mon["recurring_patterns_filtered"] >= 1


def test_anomaly_cooldown_suppresses_repeat_notifications() -> None:
    rows = [
        UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0, "lab-ml") for d in range(1, 18)
    ]
    rows.append(UsageRow("2026-11", date(2026, 11, 18), "EC2", 95.0, "lab-ml"))
    res1 = detect_anomalies(rows, [], date(2026, 11, 18), "2026-11")
    assert len(res1["active_alerts"]) == 2  # project + service

    # Next day (Nov 19) spikes again within 7-day cooldown -> recorded in anomalies, suppressed in active_alerts
    rows.append(UsageRow("2026-11", date(2026, 11, 19), "EC2", 110.0, "lab-ml"))
    res2 = detect_anomalies(rows, [], date(2026, 11, 19), "2026-11", prior_history=res1["anomalies"])
    assert len(res2["anomalies"]) == 2
    assert res2["suppressed_by_cooldown"] == 2
    assert res2["active_alerts"] == []


def test_forecast_backtesting_chronological_and_selection_gate() -> None:
    # Only current month -> insufficient backtest points, retains linear_run_rate
    curr_only = [UsageRow("2026-11", date(2026, 11, d), "EC2", 20.0, "lab-ml") for d in range(1, 19)]
    res_fb = evaluate_forecast_models(curr_only, date(2026, 11, 18), "2026-11")
    assert res_fb["deployed_model"] == "linear_run_rate"
    assert res_fb["improvement_justified"] is False

    # Synthetic constant daily spend ($10/day across Oct + Nov): baseline MAE=0, no model beats MAE=0 -> retains baseline
    constant_rows = [UsageRow("2026-10", date(2026, 10, d), "EC2", 10.0, "lab-ml") for d in range(1, 32)]
    constant_rows += [UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0, "lab-ml") for d in range(1, 19)]
    res_const = evaluate_forecast_models(constant_rows, date(2026, 11, 18), "2026-11")
    assert res_const["models"]["linear_run_rate"]["mae"] == 0.0
    assert res_const["deployed_model"] == "linear_run_rate"
    assert res_const["improvement_justified"] is False


def test_recommendations_never_recommend_blind_deletion_or_fabricate_savings() -> None:
    recs = generate_recommendations(
        billing_period="2026-11",
        projects=[{
            "project_id": "lab-ml",
            "monthly_budget": 500.0,
            "spend": 550.0,
            "forecast_spend": 850.0,
            "effective_tier": "CRIT",
            "display_tier": "CRIT",
            "top_drivers": [{"service": "EC2", "amount": 400.0, "share_pct": 72.7}],
            "owner_name": "Maya Lin",
        }],
        allocation={
            "unassigned_positive_spend": 48.0,
            "total_positive_spend": 598.0,
            "tag_coverage_pct": 91.97,
            "service_attribution": [{"service": "NAT Gateway", "unassigned_spend": 48.0}],
        },
        historical={
            "comparison_status": "comparable_mtd",
            "is_partial_comparison": False,
            "major_increases": {"services": [{"service": "EC2", "previous_spend": 200.0, "current_spend": 400.0, "delta_amount": 200.0, "mom_change_pct": 100.0}]},
        },
        anomalies_result={"anomalies": []},
    )
    assert len(recs) == 3
    for r in recs:
        assert r["status"] == "OPEN"
        assert r["what_changed"]
        assert r["where"]
        assert r["why_flagged"]
        assert r["supporting_evidence"]
        assert "delete" not in r["suggested_next_action"].lower()
        assert "terminate" not in r["suggested_next_action"].lower()


def test_synthetic_phase4_evaluation_harness() -> None:
    report = run_evaluation()
    assert report["dataset_notice"] == "SYNTHETIC_EVALUATION_DATASET_NOT_REAL_AWS_DATA"
    m = report["anomaly_metrics"]
    assert m["true_positives"] == 3  # project + service + account on 2026-11-19
    assert m["false_positives"] == 0
    assert m["false_negatives"] == 0
    assert m["monday_recurring_false_positives"] == 0
    assert m["precision"] == 1.0
    assert m["recall"] == 1.0
    models = report["forecast_backtest"]["models"]
    assert {m_info["points"] for m_info in models.values()} == {5}
    assert report["recommendations_count"] >= 3

