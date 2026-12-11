"""Amazon DynamoDB state store adapter with conditional put."""

from __future__ import annotations

import json
from typing import Any

from burnwatch.ports import StateStore


class DynamoStateStore(StateStore):
    """Amazon DynamoDB state store using ConditionExpression attribute_not_exists."""

    def __init__(self, table_name: str, client: Any = None) -> None:
        self.table_name = table_name
        if client is None:
            import boto3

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
