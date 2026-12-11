"""AWS Lambda handler for the Cloud Resource Cost Watch Core Check Engine."""

from __future__ import annotations

import calendar
import os
from datetime import date, datetime, timezone
from typing import Any

import boto3

from athena_client import query_monthly_project_spend
from evaluator import evaluate_project
from notifier import record_and_notify


def _load_budget_rules(budgets_table: str, ddb_resource: Any = None) -> dict[str, dict[str, Any]]:
    """Scan DynamoDB Budgets table into `{project_id: rule}`."""
    ddb = ddb_resource or boto3.resource("dynamodb")
    table = ddb.Table(budgets_table)
    items = table.scan().get("Items", [])
    rules: dict[str, dict[str, Any]] = {}
    for item in items:
        pid = str(item.get("project_id", "")).strip()
        if pid:
            rules[pid] = item
    return rules


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Run Athena spend query, evaluate all projects, and dispatch deduplicated alerts."""
    as_of_raw = (event or {}).get("as_of")
    as_of = date.fromisoformat(as_of_raw) if as_of_raw else datetime.now(timezone.utc).date()
    period = f"{as_of.year:04d}-{as_of.month:02d}"
    days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]

    athena_db = os.environ["ATHENA_DATABASE"]
    athena_table = os.environ["ATHENA_TABLE"]
    athena_output_s3 = os.environ["ATHENA_OUTPUT_S3"]
    budgets_table = os.environ["BUDGETS_TABLE"]
    alerts_table = os.environ["ALERTS_TABLE"]
    archive_bucket = os.environ["ARCHIVE_BUCKET"]
    ses_sender = os.environ["SES_SENDER_EMAIL"]
    sns_topic_arn = os.environ.get("SNS_TOPIC_ARN")
    unassigned_budget = float(os.environ.get("UNASSIGNED_BUDGET", "100"))
    finops_email = os.environ.get("FINOPS_EMAIL", ses_sender)

    spend_by_project = query_monthly_project_spend(
        database=athena_db,
        table=athena_table,
        output_s3=athena_output_s3,
        year=as_of.year,
        month=as_of.month,
    )
    rules = _load_budget_rules(budgets_table)

    all_projects = sorted(set(rules.keys()) | set(spend_by_project.keys()))
    checked = 0
    alerts_sent = 0
    suppressed = 0

    for project in all_projects:
        rule = rules.get(project, {})
        budget = float(rule.get("monthly_budget", unassigned_budget))
        owner_email = str(rule.get("owner_email", finops_email))
        raw_t = rule.get("thresholds", [50, 80, 100])
        thresholds = (float(raw_t[0]), float(raw_t[1]), float(raw_t[2]))

        evaluation = evaluate_project(
            project=project,
            service_spend=spend_by_project.get(project, {}),
            budget=budget,
            day_of_month=as_of.day,
            days_in_month=days_in_month,
            period=period,
            thresholds=thresholds,
        )
        checked += 1

        if evaluation.tier == "OK":
            continue

        sent = record_and_notify(
            evaluation=evaluation,
            owner_email=owner_email,
            alerts_table=alerts_table,
            archive_bucket=archive_bucket,
            ses_sender=ses_sender,
            sns_topic_arn=sns_topic_arn,
        )
        if sent:
            alerts_sent += 1
        else:
            suppressed += 1

    return {
        "period": period,
        "as_of": as_of.isoformat(),
        "checked": checked,
        "alerts_sent": alerts_sent,
        "suppressed": suppressed,
    }
