"""AWS service adapters for deploying BurnWatch directly on AWS Lambda.

Loaded only when BURNWATCH_MODE=aws; local offline mode never imports boto3.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone
from typing import Any

from burnwatch.config import UNASSIGNED_PROJECT
from burnwatch.models import Alert, Budget, UsageRow
from burnwatch.notifier import Notifier, format_email_alert, format_sms_alert
from burnwatch.rule_store import RuleStore, validate_budget_payload
from burnwatch.state_store import StateStore
from burnwatch.usage_source import UsageSource


def _boto3():
    import boto3  # Imported lazily so local mode stays standard-library only

    return boto3


class AthenaUsageSource(UsageSource):
    """Query CUR Parquet in S3 via Amazon Athena."""

    def __init__(self, database: str, table: str, output_s3: str, client: Any = None) -> None:
        self.database = database
        self.table = table
        self.output_s3 = output_s3
        self.client = client or _boto3().client("athena")
        self.warnings: list[str] = []

    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        query = (
            "SELECT bill_billing_period_start_date, line_item_usage_start_date, "
            "line_item_product_code, SUM(line_item_unblended_cost) AS cost, "
            "COALESCE(NULLIF(TRIM(resource_tags_user_project), ''), 'unassigned') AS project_id "
            f"FROM {self.database}.{self.table} "
            f"WHERE substr(CAST(bill_billing_period_start_date AS varchar), 1, 7) = '{billing_period}' "
            f"AND date(line_item_usage_start_date) <= date('{as_of.isoformat()}') "
            "GROUP BY 1, 2, 3, 5"
        )
        exec_id = self.client.start_query_execution(
            QueryString=query,
            QueryExecutionContext={"Database": self.database},
            ResultConfiguration={"OutputLocation": self.output_s3},
        )["QueryExecutionId"]

        while True:
            status = self.client.get_query_execution(QueryExecutionId=exec_id)["QueryExecution"]["Status"]
            state = status["State"]
            if state == "SUCCEEDED":
                break
            if state in ("FAILED", "CANCELLED"):
                raise RuntimeError(f"Athena query {state}: {status.get('StateChangeReason', '')}")
            time.sleep(0.5)

        rows: list[UsageRow] = []
        paginator = self.client.get_paginator("get_query_results")
        for page_idx, page in enumerate(paginator.paginate(QueryExecutionId=exec_id)):
            result_rows = page["ResultSet"]["Rows"]
            start = 1 if page_idx == 0 else 0
            for raw in result_rows[start:]:
                cols = [c.get("VarCharValue", "") for c in raw["Data"]]
                cost = float(cols[3] or 0.0)
                if cost < 0:
                    continue
                rows.append(
                    UsageRow(
                        billing_period=billing_period,
                        usage_date=date.fromisoformat(cols[1][:10]),
                        product_code=cols[2],
                        unblended_cost=cost,
                        project_id=cols[4] or UNASSIGNED_PROJECT,
                    )
                )
        return rows


class DynamoRuleStore(RuleStore):
    """Amazon DynamoDB-backed project budget rule store."""

    def __init__(self, table_name: str, resource: Any = None) -> None:
        self.table = (resource or _boto3().resource("dynamodb")).Table(table_name)

    def list_budgets(self) -> list[Budget]:
        items = self.table.scan().get("Items", [])
        return [Budget.from_dict(item) for item in items if not str(item.get("project_id", "")).startswith("_")]

    def get_budget(self, project_id: str) -> Budget | None:
        item = self.table.get_item(Key={"project_id": project_id}).get("Item")
        return Budget.from_dict(item) if item else None

    def update_budget(self, project_id: str, updates: dict[str, Any], actor: str) -> Budget:
        validate_budget_payload(updates)
        current = self.get_budget(project_id)
        if current is None:
            raise KeyError(f"Budget not found for project: {project_id}")
        merged = current.to_dict()
        for key in ("monthly_budget", "owner_name", "owner_email", "sms_enabled", "thresholds"):
            if key in updates:
                merged[key] = updates[key]
        new_budget = Budget.from_dict(merged)
        self.table.put_item(Item=new_budget.to_dict())
        return new_budget

    def get_history(self) -> list[dict[str, Any]]:
        return []


class DynamoStateStore(StateStore):
    """Amazon DynamoDB state store using ConditionExpression attribute_not_exists."""

    def __init__(self, table_name: str, client: Any = None) -> None:
        self.table_name = table_name
        self.client = client or _boto3().client("dynamodb")

    def put_if_absent(self, fingerprint: str, metadata: dict[str, Any]) -> bool:
        item = {
            "fingerprint": {"S": fingerprint},
            "project_id": {"S": str(metadata.get("project_id", ""))},
            "created_at": {"S": str(metadata.get("created_at", ""))},
            "metadata_json": {"S": json.dumps(metadata)},
        }
        try:
            self.client.put_item(
                TableName=self.table_name,
                Item=item,
                ConditionExpression="attribute_not_exists(fingerprint)",
            )
            return True
        except Exception as exc:
            if "ConditionalCheckFailedException" in type(exc).__name__ or "ConditionalCheckFailedException" in str(exc):
                return False
            raise

    def exists(self, fingerprint: str) -> bool:
        resp = self.client.get_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": fingerprint}},
        )
        return "Item" in resp

    def get_last_alert_at(self, project_id: str) -> str | None:
        return None


class SnsSesNotifier(Notifier):
    """Deliver email via Amazon SES and optional SMS via Amazon SNS."""

    def __init__(
        self,
        sender_email: str,
        sns_topic_arn: str,
        ses_client: Any = None,
        sns_client: Any = None,
    ) -> None:
        self.sender_email = sender_email
        self.sns_topic_arn = sns_topic_arn
        self.ses = ses_client or _boto3().client("ses")
        self.sns = sns_client or _boto3().client("sns")

    def send(self, alert: Alert) -> list[Any]:
        subject = f"[BurnWatch] {alert.project_id} is {alert.display_tier} ({alert.billing_period})"
        self.ses.send_email(
            Source=self.sender_email,
            Destination={"ToAddresses": [alert.owner_email]},
            Message={
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": format_email_alert(alert)}},
            },
        )
        if alert.sms_enabled and self.sns_topic_arn:
            self.sns.publish(TopicArn=self.sns_topic_arn, Message=format_sms_alert(alert))
        return []


class S3SummaryWriter:
    """Write JSON and Markdown breach summaries to Amazon S3."""

    def __init__(self, bucket: str, client: Any = None) -> None:
        self.bucket = bucket
        self.s3 = client or _boto3().client("s3")

    def write(self, alert: Alert, forecast_method: str) -> tuple[str, str]:
        payload = alert.to_dict()
        payload["forecast_method"] = forecast_method
        json_key = f"summaries/{alert.alert_id}.json"
        md_key = f"summaries/{alert.alert_id}.md"
        self.s3.put_object(
            Bucket=self.bucket,
            Key=json_key,
            Body=json.dumps(payload, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=md_key,
            Body=f"# {alert.project_id} ({alert.display_tier})\nSpend: ${alert.spend:.2f}\n".encode("utf-8"),
            ContentType="text/markdown",
        )
        return json_key, md_key


class SqsDeadLetterQueue:
    """Send failed project check events to Amazon SQS DLQ."""

    def __init__(self, queue_url: str, client: Any = None) -> None:
        self.queue_url = queue_url
        self.sqs = client or _boto3().client("sqs")

    def push(self, event: dict[str, Any], error: str) -> str:
        body = json.dumps(
            {"failed_at": datetime.now(timezone.utc).isoformat(), "event": event, "error": error}
        )
        resp = self.sqs.send_message(QueueUrl=self.queue_url, MessageBody=body)
        return str(resp.get("MessageId", ""))
