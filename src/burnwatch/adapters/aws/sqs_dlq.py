"""Amazon SQS dead-letter queue adapter."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from burnwatch.ports import FailureQueue


class SqsDeadLetterQueue(FailureQueue):
    """Send failed project check events to Amazon SQS DLQ."""

    def __init__(self, queue_url: str, client: Any = None) -> None:
        self.queue_url = queue_url
        if client is None:
            import boto3

            client = boto3.client("sqs")
        self.sqs = client

    def push(self, event: dict[str, Any], error: str) -> str:
        body = json.dumps(
            {"failed_at": datetime.now(timezone.utc).isoformat(), "event": event, "error": error}
        )
        resp = self.sqs.send_message(QueueUrl=self.queue_url, MessageBody=body)
        return str(resp.get("MessageId", ""))
