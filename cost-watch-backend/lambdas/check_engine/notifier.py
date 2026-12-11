"""DynamoDB conditional deduplication, SES/SNS alerting, and S3 breach archiving."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import boto3

from evaluator import EvaluationResult

TTL_DAYS = 45


def format_alert_body(ev: EvaluationResult) -> str:
    """Build a plain-text alert body listing spend, budget, forecast, and top 3 drivers."""
    drivers_text = "\n".join(
        f"  {idx + 1}. {d['service']}: ${d['spend']:.2f}"
        for idx, d in enumerate(ev.top_drivers)
    )
    escalated_note = " (escalated from forecast)" if ev.escalated_by_forecast else ""
    return (
        f"Cloud Resource Cost Watch Alert\n"
        f"Project: {ev.project}\n"
        f"Period: {ev.period}\n"
        f"Tier: {ev.tier}{escalated_note}\n"
        f"Actual Spend: ${ev.total_spend:.2f} / ${ev.budget:.2f} ({ev.pct_used:.1f}%)\n"
        f"Month-End Forecast: ${ev.forecast_spend:.2f} ({ev.forecast_pct:.1f}%)\n\n"
        f"Top 3 Cost Drivers:\n{drivers_text or '  None'}\n\n"
        f"Breach Fingerprint: {ev.fingerprint}\n"
    )


def record_and_notify(
    evaluation: EvaluationResult,
    owner_email: str,
    alerts_table: str,
    archive_bucket: str,
    ses_sender: str,
    sns_topic_arn: str | None = None,
    ddb_client: Any = None,
    ses_client: Any = None,
    sns_client: Any = None,
    s3_client: Any = None,
) -> bool:
    """Write fingerprint conditionally to DynamoDB; send SES/SNS and archive to S3 if new."""
    ddb = ddb_client or boto3.client("dynamodb")
    ses = ses_client or boto3.client("ses")
    sns = sns_client or boto3.client("sns")
    s3 = s3_client or boto3.client("s3")

    now_ts = int(time.time())
    ttl_epoch = now_ts + TTL_DAYS * 86400

    try:
        ddb.put_item(
            TableName=alerts_table,
            Item={
                "fingerprint": {"S": evaluation.fingerprint},
                "project": {"S": evaluation.project},
                "period": {"S": evaluation.period},
                "tier": {"S": evaluation.tier},
                "top_driver": {"S": evaluation.top_driver_name},
                "created_at": {"S": datetime.now(timezone.utc).isoformat()},
                "ttl": {"N": str(ttl_epoch)},
            },
            ConditionExpression="attribute_not_exists(fingerprint)",
        )
    except Exception as exc:
        if "ConditionalCheckFailedException" in type(exc).__name__ or "ConditionalCheckFailedException" in str(exc):
            return False
        raise

    subject = (
        f"[Cost Watch {evaluation.tier}] {evaluation.project} at "
        f"${evaluation.total_spend:.2f} ({evaluation.forecast_pct:.0f}% forecast)"
    )
    body = format_alert_body(evaluation)

    ses.send_email(
        Source=ses_sender,
        Destination={"ToAddresses": [owner_email]},
        Message={
            "Subject": {"Data": subject},
            "Body": {"Text": {"Data": body}},
        },
    )

    if evaluation.tier == "CRIT" and sns_topic_arn:
        sns.publish(
            TopicArn=sns_topic_arn,
            Subject=subject[:100],
            Message=body,
        )

    archive_key = f"breaches/{evaluation.period}/{evaluation.project}/{evaluation.fingerprint[:12]}.json"
    archive_payload = evaluation.to_dict()
    archive_payload["owner_email"] = owner_email
    archive_payload["recorded_at"] = datetime.now(timezone.utc).isoformat()
    s3.put_object(
        Bucket=archive_bucket,
        Key=archive_key,
        Body=json.dumps(archive_payload, indent=2).encode("utf-8"),
        ContentType="application/json",
    )
    return True
