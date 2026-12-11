"""Amazon S3 breach summary and status writer adapter."""

from __future__ import annotations

import json
from typing import Any

from burnwatch.models import Alert
from burnwatch.ports import SummaryWriter


def _default_boto_config() -> Any:
    try:
        from botocore.config import Config

        return Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"})
    except ImportError:
        return None


class S3SummaryWriter(SummaryWriter):
    """Write JSON/Markdown breach summaries and latest run status to Amazon S3."""

    def __init__(self, bucket: str, client: Any = None) -> None:
        self.bucket = bucket
        if client is None:
            import boto3

            cfg = _default_boto_config()
            client = boto3.client("s3", config=cfg) if cfg is not None else boto3.client("s3")
        self.s3 = client

    def write(
        self,
        alert: Alert,
        forecast_method: str,
        freshness: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        payload = alert.to_dict()
        payload["forecast_method"] = forecast_method
        payload["id"] = alert.alert_id
        if freshness is not None:
            payload["freshness"] = freshness
        json_key = f"summaries/{alert.alert_id}.json"
        md_key = f"summaries/{alert.alert_id}.md"
        drivers_md = "\n".join(
            f"- **{d.service}**: ${d.amount:.2f} ({d.share_pct:.1f}%)" for d in alert.top_drivers
        )
        pct_md = f"{alert.pct_used:.1f}%" if alert.pct_used is not None else "N/A (zero budget)"
        freshness_md = (
            f"- **Data Freshness**: {freshness.get('status')} (latest usage: {freshness.get('latest_usage_date') or 'N/A'})\n"
            if freshness is not None
            else ""
        )
        markdown = (
            f"# Breach Summary: {alert.project_id} ({alert.display_tier})\n\n"
            f"- **Summary ID**: `{alert.alert_id}`\n"
            f"- **Billing Period**: {alert.billing_period} (as of {alert.as_of})\n"
            f"- **Spend**: ${alert.spend:.2f} / ${alert.monthly_budget:.2f} ({pct_md})\n"
            f"{freshness_md}"
            f"- **Trigger**: {alert.trigger}\n\n"
            f"## Top Cost Drivers\n{drivers_md}\n"
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=json_key,
            Body=json.dumps(payload, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=md_key,
            Body=markdown.encode("utf-8"),
            ContentType="text/markdown",
        )
        return json_key, md_key

    def read(self, summary_id: str) -> dict[str, Any] | None:
        safe_id = summary_id.split("/")[-1]
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key=f"summaries/{safe_id}.json")
            return json.loads(resp["Body"].read().decode("utf-8"))
        except Exception:
            return None

    def list_summaries(self, limit: int = 50) -> list[dict[str, Any]]:
        """List recent JSON breach summaries stored under `summaries/`."""
        if not hasattr(self.s3, "list_objects_v2"):
            return []
        resp = self.s3.list_objects_v2(Bucket=self.bucket, Prefix="summaries/")
        keys = sorted(
            (obj["Key"] for obj in resp.get("Contents", []) if obj["Key"].endswith(".json")),
            reverse=True,
        )[:limit]
        items: list[dict[str, Any]] = []
        for key in keys:
            try:
                obj = self.s3.get_object(Bucket=self.bucket, Key=key)
                items.append(json.loads(obj["Body"].read().decode("utf-8")))
            except Exception:
                continue
        return items

    def write_latest_status(self, result: dict[str, Any]) -> str:
        """Persist latest check run status snapshot in S3 for API Gateway reads."""
        key = "status/latest_status.json"
        self.s3.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=(json.dumps(result, indent=2) + "\n").encode("utf-8"),
            ContentType="application/json",
        )
        return key

    def read_latest_status(self) -> dict[str, Any] | None:
        """Read latest check run status snapshot from S3."""
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key="status/latest_status.json")
            return json.loads(resp["Body"].read().decode("utf-8"))
        except Exception:
            return None

    def read_anomaly_history(self) -> list[dict[str, Any]]:
        """Read persisted anomaly history from S3."""
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key="anomalies/history.json")
            return json.loads(resp["Body"].read().decode("utf-8"))
        except Exception:
            return []

    def append_anomalies(self, anomalies: list[dict[str, Any]]) -> None:
        """Append unique anomaly records to S3 anomaly history.

        Operational assumption: CheckFunction runs with ReservedConcurrentExecutions=1
        (single-writer). When S3 returns an ETag on read, uses conditional IfMatch
        with one retry to protect against rare concurrent writers.
        """
        if not anomalies:
            return
        for attempt in range(2):
            etag: str | None = None
            try:
                resp = self.s3.get_object(Bucket=self.bucket, Key="anomalies/history.json")
                etag = resp.get("ETag")
                existing = json.loads(resp["Body"].read().decode("utf-8"))
            except Exception:
                existing = []

            seen_ids = {item.get("anomaly_id") for item in existing}
            for item in anomalies:
                if item.get("anomaly_id") not in seen_ids:
                    existing.append(item)
                    seen_ids.add(item.get("anomaly_id"))

            put_kwargs: dict[str, Any] = {
                "Bucket": self.bucket,
                "Key": "anomalies/history.json",
                "Body": (json.dumps(existing[-500:], indent=2) + "\n").encode("utf-8"),
                "ContentType": "application/json",
            }
            if etag:
                put_kwargs["IfMatch"] = etag
            try:
                self.s3.put_object(**put_kwargs)
                return
            except Exception as exc:
                if attempt == 0 and "PreconditionFailed" in str(exc):
                    continue
                if "IfMatch" in put_kwargs and "unexpected keyword" in str(exc):
                    put_kwargs.pop("IfMatch", None)
                    self.s3.put_object(**put_kwargs)
                    return
                raise
