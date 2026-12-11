"""Amazon S3 breach summary writer adapter."""

from __future__ import annotations

import json
from typing import Any

from burnwatch.models import Alert
from burnwatch.ports import SummaryWriter


class S3SummaryWriter(SummaryWriter):
    """Write JSON and Markdown breach summaries to Amazon S3."""

    def __init__(self, bucket: str, client: Any = None) -> None:
        self.bucket = bucket
        if client is None:
            import boto3

            client = boto3.client("s3")
        self.s3 = client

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

    def read(self, summary_id: str) -> dict[str, Any] | None:
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key=f"summaries/{summary_id}.json")
            return json.loads(resp["Body"].read().decode("utf-8"))
        except Exception:
            return None
