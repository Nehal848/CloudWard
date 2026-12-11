"""Amazon SQS dead-letter queue adapter."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from burnwatch.ports import FailureQueue


def _default_boto_config() -> Any:
    try:
        from botocore.config import Config

        return Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"})
    except ImportError:
        return None


class SqsDeadLetterQueue(FailureQueue):
    """Send failed project check events to Amazon SQS DLQ."""

    def __init__(self, queue_url: str, client: Any = None) -> None:
        self.queue_url = queue_url
        if client is None:
            import boto3

            cfg = _default_boto_config()
            client = boto3.client("sqs", config=cfg) if cfg is not None else boto3.client("sqs")
        self.sqs = client

    def push(self, event: dict[str, Any], error: str) -> str:
        body = json.dumps(
            {
                "version": 1,
                "failed_at": datetime.now(timezone.utc).isoformat(),
                "event": event,
                "error": error,
                "retryable": True,
            }
        )
        resp = self.sqs.send_message(QueueUrl=self.queue_url, MessageBody=body)
        return str(resp.get("MessageId", ""))
