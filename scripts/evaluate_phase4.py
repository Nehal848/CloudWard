"""Deterministic SYNTHETIC evaluation harness for Phase 4 Cost Intelligence.

NOTE: All records generated here are deterministic SYNTHETIC data (not real AWS CUR data).
Used to evaluate anomaly precision/recall/false-positives, forecast backtesting metrics
(MAE, RMSE, MAPE), and recommendation evidence quality.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.core.anomaly import detect_anomalies, evaluate_anomaly_detection_quality
from burnwatch.core.finops import (
    compute_historical_comparison,
    compute_tag_coverage,
    previous_billing_period_and_cutoff,
)
from burnwatch.core.forecast_eval import evaluate_forecast_models
from burnwatch.core.recommendations import generate_recommendations
from burnwatch.models import UsageRow


def build_synthetic_eval_dataset() -> tuple[list[UsageRow], set[tuple[str, str, str]]]:
    """Generate 3 months (2026-09, 2026-10, 2026-11-01..2026-11-21) of synthetic CUR rows.

    Returns `(rows, ground_truth_anomaly_keys)` where keys are `(scope, entity_id, date_iso)`.
    """
    rows: list[UsageRow] = []
    start = date(2026, 9, 1)
    end = date(2026, 11, 21)
    cur = start
    while cur <= end:
        bp = f"{cur.year:04d}-{cur.month:02d}"
        # 1. Steady workload: club-web (S3 ~$4/day + slight weekday rhythm) -> no anomalies
        s3_cost = 4.5 if cur.weekday() < 5 else 3.0
        rows.append(UsageRow(bp, cur, "S3", s3_cost, "club-web", account_id="111111111111"))

        # 2. Recurring Monday batch job: batch-etl (EC2 $5 Tue-Sun, $40 every Monday) -> NOT anomalous on Mondays
        batch_cost = 40.0 if cur.weekday() == 0 else 5.0
        rows.append(UsageRow(bp, cur, "EC2", batch_cost, "batch-etl", account_id="111111111111"))

        # 3. Growing workload with recent shift in Nov: lab-ml RDS ($12 in Sep, $18 in Oct, $30 in Nov)
        rds_cost = 12.0 if cur.month == 9 else (18.0 if cur.month == 10 else 30.0)
        rows.append(UsageRow(bp, cur, "RDS", rds_cost, "lab-ml", account_id="222222222222"))

        # 4. Untagged NAT Gateway steady spend ($6/day)
        rows.append(UsageRow(bp, cur, "NAT Gateway", 6.0, "unassigned", account_id="222222222222"))

        # 5. Injected true anomaly on Thursday 2026-11-19: lab-ml CloudWatch jumps $2 -> $120
        cw_cost = 120.0 if cur == date(2026, 11, 19) else 2.0
        rows.append(UsageRow(bp, cur, "CloudWatch", cw_cost, "lab-ml", account_id="222222222222"))

        cur += timedelta(days=1)

    ground_truth = {
        ("project", "lab-ml", "2026-11-19"),
        ("service", "CloudWatch", "2026-11-19"),
        ("account", "222222222222", "2026-11-19"),
    }
    return rows, ground_truth


def run_evaluation() -> dict:
    rows, ground_truth = build_synthetic_eval_dataset()

    # Evaluate anomaly detection across Nov 16 (Monday recurring batch) through Nov 20
    detected_keys: set[tuple[str, str, str]] = set()
    total_points = 0
    monday_fp = 0
    prior_history: list[dict] = []

    for day_num in range(16, 21):
        eval_d = date(2026, 11, day_num)
        curr = [r for r in rows if r.billing_period == "2026-11" and r.usage_date <= eval_d]
        hist = [r for r in rows if r.billing_period < "2026-11"]
        res = detect_anomalies(curr, hist, eval_d, "2026-11", prior_history=prior_history)
        entities_count = (
            len({r.project_id for r in curr if r.project_id != "unassigned"})
            + len({r.product_code for r in curr})
            + len({r.account_id for r in curr if r.account_id})
        )
        total_points += entities_count
        for a in res["anomalies"]:
            key = (a["scope"], a["entity_id"], a["date"])
            detected_keys.add(key)
            if eval_d.weekday() == 0:
                monday_fp += 1
            prior_history.append(a)

    anom_metrics = evaluate_anomaly_detection_quality(detected_keys, ground_truth, total_points)
    anom_metrics["monday_recurring_false_positives"] = monday_fp

    # Evaluate forecasting backtest on 2026-09 & 2026-10 as of 2026-11-19
    nov19 = date(2026, 11, 19)
    rows_up_to_19 = [r for r in rows if r.usage_date <= nov19]
    fc_eval = evaluate_forecast_models(rows_up_to_19, nov19, "2026-11")

    # Evaluate recommendations on 2026-11-19
    curr_19 = [r for r in rows if r.billing_period == "2026-11" and r.usage_date <= nov19]
    prev_p, prev_cut = previous_billing_period_and_cutoff(nov19, "2026-11")
    prev_19 = [r for r in rows if r.billing_period == prev_p and r.usage_date <= prev_cut]
    alloc = compute_tag_coverage(curr_19, budgeted_projects={"club-web", "batch-etl", "lab-ml"})
    hist_cmp = compute_historical_comparison(curr_19, prev_19, nov19, "2026-11", prev_p, prev_cut)
    anom_19 = detect_anomalies(curr_19, [r for r in rows if r.billing_period < "2026-11"], nov19, "2026-11")
    recs = generate_recommendations(
        "2026-11",
        projects=[
            {
                "project_id": "lab-ml",
                "monthly_budget": 500.0,
                "spend": sum(r.unblended_cost for r in curr_19 if r.project_id == "lab-ml"),
                "forecast_spend": 1100.0,
                "effective_tier": "FORECAST_CRIT",
                "display_tier": "CRIT (forecast)",
                "top_drivers": [{"service": "RDS", "amount": 570.0, "share_pct": 78.0}],
                "owner_name": "Maya Lin",
            }
        ],
        allocation=alloc,
        historical=hist_cmp,
        anomalies_result=anom_19,
    )

    return {
        "dataset_notice": "SYNTHETIC_EVALUATION_DATASET_NOT_REAL_AWS_DATA",
        "rows_count": len(rows),
        "anomaly_metrics": anom_metrics,
        "forecast_backtest": fc_eval,
        "recommendations_count": len(recs),
        "recommendations_sample": recs[:2],
    }


if __name__ == "__main__":
    print(json.dumps(run_evaluation(), indent=2))
