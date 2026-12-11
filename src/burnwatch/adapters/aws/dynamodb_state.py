"""Amazon DynamoDB state store adapter with atomic lifecycle transitions."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from burnwatch.ports import StateStore


def _is_conditional_failure(exc: Exception) -> bool:
    return (
        "ConditionalCheckFailedException" in type(exc).__name__
        or "ConditionalCheckFailedException" in str(exc)
    )


def _decode_item(item: dict[str, Any]) -> dict[str, Any]:
    ctx_raw = item.get("context_json", {}).get("S")
    return {
        "breach_id": item.get("fingerprint", {}).get("S", ""),
        "project_id": item.get("project_id", {}).get("S", ""),
        "billing_period": item.get("billing_period", {}).get("S", ""),
        "status": item.get("status", {}).get("S", "DETECTED"),
        "highest_sent_tier": item.get("highest_sent_tier", {}).get("S", "OK"),
        "highest_sent_severity": int(item.get("highest_sent_severity", {}).get("N", "0")),
        "pending_tier": item.get("pending_tier", {}).get("S") or None,
        "pending_severity": int(item.get("pending_severity", {}).get("N", "0")),
        "pending_alert_id": item.get("pending_alert_id", {}).get("S") or None,
        "email_sent": bool(item.get("email_sent", {}).get("BOOL", False)),
        "sms_sent": bool(item.get("sms_sent", {}).get("BOOL", False)),
        "last_error": item.get("last_error", {}).get("S") or None,
        "lease_expires_at": item.get("lease_expires_at", {}).get("S", ""),
        "last_alert_id": item.get("last_alert_id", {}).get("S") or None,
        "last_alert_at": item.get("last_alert_at", {}).get("S") or None,
        "updated_at": item.get("updated_at", {}).get("S", ""),
        "context": json.loads(ctx_raw) if ctx_raw else {},
    }


class DynamoStateStore(StateStore):
    """Amazon DynamoDB state store using ConditionExpression for atomic transitions."""

    def __init__(self, table_name: str, client: Any = None) -> None:
        self.table_name = table_name
        if client is None:
            import boto3

            try:
                from botocore.config import Config

                cfg = Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"})
                client = boto3.client("dynamodb", config=cfg)
            except ImportError:
                client = boto3.client("dynamodb")
        self.client = client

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
            if _is_conditional_failure(exc):
                return False
            raise

    def exists(self, fingerprint: str) -> bool:
        resp = self.client.get_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": fingerprint}},
        )
        return "Item" in resp

    def get_last_alert_at(self, project_id: str) -> str | None:
        resp = self.client.get_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": f"LAST_ALERT#{project_id}"}},
        )
        item = resp.get("Item")
        if not item:
            return None
        return item.get("last_alert_at", {}).get("S") or None

    def get_breach_state(self, breach_id: str) -> dict[str, Any] | None:
        resp = self.client.get_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": breach_id}},
        )
        item = resp.get("Item")
        return _decode_item(item) if item else None

    def begin_notification(
        self,
        breach_id: str,
        project_id: str,
        billing_period: str,
        effective_tier: str,
        severity: int,
        alert_id: str,
        now_iso: str,
        context: dict[str, Any],
        lease_seconds: int = 120,
    ) -> dict[str, Any]:
        now_dt = datetime.fromisoformat(now_iso)
        lease_until = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        ctx_json = json.dumps(context)

        # Ensure initial DETECTED item exists if absent.
        initial_item = {
            "fingerprint": {"S": breach_id},
            "project_id": {"S": project_id},
            "billing_period": {"S": billing_period},
            "status": {"S": "DETECTED"},
            "highest_sent_tier": {"S": "OK"},
            "highest_sent_severity": {"N": "0"},
            "pending_tier": {"S": ""},
            "pending_severity": {"N": "0"},
            "pending_alert_id": {"S": ""},
            "email_sent": {"BOOL": False},
            "sms_sent": {"BOOL": False},
            "last_error": {"S": ""},
            "lease_expires_at": {"S": ""},
            "last_alert_id": {"S": ""},
            "last_alert_at": {"S": ""},
            "created_at": {"S": now_iso},
            "updated_at": {"S": now_iso},
            "context_json": {"S": ctx_json},
        }
        try:
            self.client.put_item(
                TableName=self.table_name,
                Item=initial_item,
                ConditionExpression="attribute_not_exists(fingerprint)",
            )
        except Exception as exc:
            if not _is_conditional_failure(exc):
                raise

        current = self.get_breach_state(breach_id)
        if current is None:
            raise RuntimeError(f"Failed to read breach record after insert: {breach_id}")

        if severity <= current["highest_sent_severity"]:
            self.update_breach_context(breach_id, context, now_iso)
            return {
                "action": "suppress",
                "reason": "severity_already_notified",
                "alert_id": current.get("last_alert_id"),
                "skip_channels": set(),
                "state": current,
            }

        # Retry path when PENDING at the same severity after error or lease expiry
        if current["status"] == "PENDING" and current["pending_severity"] == severity:
            try:
                self.client.update_item(
                    TableName=self.table_name,
                    Key={"fingerprint": {"S": breach_id}},
                    UpdateExpression=(
                        "SET #st = :pending, last_error = :empty, "
                        "lease_expires_at = :lease, updated_at = :now, context_json = :ctx"
                    ),
                    ConditionExpression=(
                        "highest_sent_severity < :sev AND #st = :pending AND pending_severity = :sev "
                        "AND (last_error <> :empty OR lease_expires_at <= :now)"
                    ),
                    ExpressionAttributeNames={"#st": "status"},
                    ExpressionAttributeValues={
                        ":pending": {"S": "PENDING"},
                        ":sev": {"N": str(severity)},
                        ":empty": {"S": ""},
                        ":lease": {"S": lease_until},
                        ":now": {"S": now_iso},
                        ":ctx": {"S": ctx_json},
                    },
                )
                skip: set[str] = set()
                if current.get("email_sent"):
                    skip.add("email")
                if current.get("sms_sent"):
                    skip.add("sms")
                updated = self.get_breach_state(breach_id) or current
                return {
                    "action": "send",
                    "alert_id": current.get("pending_alert_id") or alert_id,
                    "skip_channels": skip,
                    "state": updated,
                }
            except Exception as exc:
                if not _is_conditional_failure(exc):
                    raise
                return {
                    "action": "suppress",
                    "reason": "in_flight",
                    "alert_id": current.get("pending_alert_id"),
                    "skip_channels": set(),
                    "state": current,
                }

        # Escalation / initial DETECTED -> PENDING transition
        try:
            self.client.update_item(
                TableName=self.table_name,
                Key={"fingerprint": {"S": breach_id}},
                UpdateExpression=(
                    "SET #st = :pending, pending_tier = :tier, pending_severity = :sev, "
                    "pending_alert_id = :aid, email_sent = :false, sms_sent = :false, "
                    "last_error = :empty, lease_expires_at = :lease, updated_at = :now, context_json = :ctx"
                ),
                ConditionExpression=(
                    "highest_sent_severity < :sev AND "
                    "(#st = :detected OR #st = :sent OR (#st = :pending AND pending_severity < :sev))"
                ),
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":pending": {"S": "PENDING"},
                    ":detected": {"S": "DETECTED"},
                    ":sent": {"S": "SENT"},
                    ":tier": {"S": effective_tier},
                    ":sev": {"N": str(severity)},
                    ":aid": {"S": alert_id},
                    ":false": {"BOOL": False},
                    ":empty": {"S": ""},
                    ":lease": {"S": lease_until},
                    ":now": {"S": now_iso},
                    ":ctx": {"S": ctx_json},
                },
            )
            updated = self.get_breach_state(breach_id) or current
            return {
                "action": "send",
                "alert_id": alert_id,
                "skip_channels": set(),
                "state": updated,
            }
        except Exception as exc:
            if not _is_conditional_failure(exc):
                raise
            latest = self.get_breach_state(breach_id) or current
            return {
                "action": "suppress",
                "reason": "in_flight_or_notified",
                "alert_id": latest.get("last_alert_id") or latest.get("pending_alert_id"),
                "skip_channels": set(),
                "state": latest,
            }

    def mark_notification_failed(
        self,
        breach_id: str,
        error: str,
        now_iso: str,
        delivered_channels: set[str] | None = None,
    ) -> dict[str, Any]:
        delivered = set(delivered_channels or ())
        clauses = ["#st = :pending", "last_error = :err", "lease_expires_at = :empty", "updated_at = :now"]
        values: dict[str, Any] = {
            ":pending": {"S": "PENDING"},
            ":err": {"S": error},
            ":empty": {"S": ""},
            ":now": {"S": now_iso},
        }
        if "email" in delivered:
            clauses.append("email_sent = :true")
            values[":true"] = {"BOOL": True}
        if "sms" in delivered:
            clauses.append("sms_sent = :true")
            values[":true"] = {"BOOL": True}

        self.client.update_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": breach_id}},
            UpdateExpression="SET " + ", ".join(clauses),
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues=values,
        )
        return self.get_breach_state(breach_id) or {}

    def mark_notification_sent(
        self,
        breach_id: str,
        alert_id: str,
        effective_tier: str,
        severity: int,
        now_iso: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        self.client.update_item(
            TableName=self.table_name,
            Key={"fingerprint": {"S": breach_id}},
            UpdateExpression=(
                "SET #st = :sent, highest_sent_tier = :tier, highest_sent_severity = :sev, "
                "pending_tier = :empty, pending_severity = :zero, pending_alert_id = :empty, "
                "email_sent = :true, sms_sent = :true, last_error = :empty, lease_expires_at = :empty, "
                "last_alert_id = :aid, last_alert_at = :now, updated_at = :now, context_json = :ctx"
            ),
            ConditionExpression="#st = :pending AND pending_alert_id = :aid",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":sent": {"S": "SENT"},
                ":pending": {"S": "PENDING"},
                ":tier": {"S": effective_tier},
                ":sev": {"N": str(severity)},
                ":empty": {"S": ""},
                ":zero": {"N": "0"},
                ":true": {"BOOL": True},
                ":aid": {"S": alert_id},
                ":now": {"S": now_iso},
                ":ctx": {"S": json.dumps(context)},
            },
        )
        state = self.get_breach_state(breach_id) or {}
        project_id = state.get("project_id")
        if project_id:
            self.client.put_item(
                TableName=self.table_name,
                Item={
                    "fingerprint": {"S": f"LAST_ALERT#{project_id}"},
                    "project_id": {"S": project_id},
                    "last_alert_at": {"S": now_iso},
                },
            )
        return state

    def update_breach_context(
        self,
        breach_id: str,
        context: dict[str, Any],
        now_iso: str,
    ) -> None:
        try:
            self.client.update_item(
                TableName=self.table_name,
                Key={"fingerprint": {"S": breach_id}},
                UpdateExpression="SET context_json = :ctx, updated_at = :now",
                ConditionExpression="attribute_exists(fingerprint)",
                ExpressionAttributeValues={
                    ":ctx": {"S": json.dumps(context)},
                    ":now": {"S": now_iso},
                },
            )
        except Exception as exc:
            if not _is_conditional_failure(exc):
                raise
