"""Rough monthly AWS cost estimator for CloudWard."""

from __future__ import annotations

import argparse

# Approximate US-East-1 unit prices (USD) for rough sizing only.
APPROX_AWS_UNIT_PRICES: dict[str, float] = {
    "lambda_per_1m_requests": 0.20,
    "lambda_gb_second": 0.0000166667,
    "athena_per_tb_scanned": 5.00,
    "cur_scan_gb_per_run": 0.05,  # Partitioned Parquet CUR scan per check
    "dynamodb_per_1m_writes": 1.25,
    "dynamodb_per_1m_reads": 0.25,
    "sns_sms_per_message": 0.00645,
    "ses_per_1000_emails": 0.10,
    "s3_gb_month": 0.023,
    "cloudwatch_logs_per_gb": 0.50,
}


def estimate_monthly_cost(projects: int, runs_per_day: int, days: int = 30) -> dict[str, float]:
    """Estimate monthly AWS cost in USD for `projects` at `runs_per_day`."""
    total_runs = runs_per_day * days
    lambda_invocations = total_runs * (projects + 1)
    lambda_cost = (lambda_invocations / 1_000_000) * APPROX_AWS_UNIT_PRICES["lambda_per_1m_requests"]
    lambda_cost += lambda_invocations * 0.25 * 0.5 * APPROX_AWS_UNIT_PRICES["lambda_gb_second"]

    tb_scanned = (total_runs * APPROX_AWS_UNIT_PRICES["cur_scan_gb_per_run"]) / 1024.0
    athena_cost = tb_scanned * APPROX_AWS_UNIT_PRICES["athena_per_tb_scanned"]

    ddb_writes = (lambda_invocations / 1_000_000) * APPROX_AWS_UNIT_PRICES["dynamodb_per_1m_writes"]
    ddb_reads = ((lambda_invocations * 2) / 1_000_000) * APPROX_AWS_UNIT_PRICES["dynamodb_per_1m_reads"]

    # Assume ~10% of project-checks emit an alert (email + occasional SMS)
    alerts = lambda_invocations * 0.10
    notif_cost = (alerts / 1000.0) * APPROX_AWS_UNIT_PRICES["ses_per_1000_emails"]
    notif_cost += (alerts * 0.25) * APPROX_AWS_UNIT_PRICES["sns_sms_per_message"]

    storage_logs = 0.2 * APPROX_AWS_UNIT_PRICES["cloudwatch_logs_per_gb"] + 0.5 * APPROX_AWS_UNIT_PRICES["s3_gb_month"]
    total = lambda_cost + athena_cost + ddb_writes + ddb_reads + notif_cost + storage_logs
    return {
        "lambda": lambda_cost,
        "athena": athena_cost,
        "dynamodb": ddb_writes + ddb_reads,
        "notifications": notif_cost,
        "storage_and_logs": storage_logs,
        "total": total,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Estimate monthly AWS cost for CloudWard")
    parser.add_argument("--projects", type=int, default=20, help="Number of monitored projects")
    parser.add_argument("--runs-per-day", type=int, default=1, help="Scheduled checks per day")
    args = parser.parse_args(argv)

    breakdown = estimate_monthly_cost(args.projects, args.runs_per_day)
    print(f"Rough Monthly AWS Cost Estimate ({args.projects} projects, {args.runs_per_day} run/day):")
    for key in ("lambda", "athena", "dynamodb", "notifications", "storage_and_logs"):
        print(f"  {key:<18}: ${breakdown[key]:.4f}")
    print(f"  {'TOTAL':<18}: ${breakdown['total']:.4f} / month")
    print("Disclaimer: Approximate unit prices only - verify in AWS Pricing Calculator.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
