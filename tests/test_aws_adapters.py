"""Unit tests for AWS adapters using lightweight mocked AWS clients."""

from __future__ import annotations

from typing import Any

from burnwatch.aws_adapters import DynamoStateStore, S3SummaryWriter, SnsSesNotifier, SqsDeadLetterQueue
from burnwatch.models import Alert, Driver


class _ConditionalError(Exception):
    pass


_ConditionalError.__name__ = "ConditionalCheckFailedException"


class _FakeDynamoClient:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def put_item(self, TableName: str, Item: dict[str, Any], ConditionExpression: str) -> None:
        fp = Item["fingerprint"]["S"]
        if fp in self.items:
            raise _ConditionalError("ConditionalCheckFailedException")
        self.items[fp] = Item

    def get_item(self, TableName: str, Key: dict[str, Any]) -> dict[str, Any]:
        fp = Key["fingerprint"]["S"]
        return {"Item": self.items[fp]} if fp in self.items else {}


class _FakeSes:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_email(self, **kwargs: Any) -> None:
        self.sent.append(kwargs)


class _FakeSns:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    def publish(self, **kwargs: Any) -> None:
        self.published.append(kwargs)


class _FakeS3:
    def __init__(self) -> None:
        self.objects: list[str] = []

    def put_object(self, **kwargs: Any) -> None:
        self.objects.append(kwargs["Key"])


class _FakeSqs:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(self, **kwargs: Any) -> dict[str, str]:
        self.messages.append(kwargs["MessageBody"])
        return {"MessageId": "msg-1"}


def test_aws_adapters_with_mocks() -> None:
    ddb = DynamoStateStore("BurnWatchState", client=_FakeDynamoClient())
    assert ddb.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18"})
    assert not ddb.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18"})
    assert ddb.exists("fp-1")

    alert = Alert(
        alert_id="a1",
        project_id="lab-ml",
        billing_period="2026-11",
        as_of="2026-11-18",
        effective_tier="FORECAST_CRIT",
        display_tier="CRIT (forecast)",
        trigger="forecast",
        spend=412.0,
        monthly_budget=500.0,
        pct_used=82.4,
        forecast_spend=687.0,
        forecast_pct=137.4,
        top_drivers=[Driver("EC2", 236.0, 57.3)],
        owner_name="Maya Lin",
        owner_email="maya.lin@example.edu",
        sms_enabled=True,
        fingerprint="fp-1",
        created_at="2026-11-18T00:00:00Z",
    )

    ses, sns = _FakeSes(), _FakeSns()
    notifier = SnsSesNotifier("noreply@example.com", "arn:aws:sns:us-east-1:123:topic", ses, sns)
    notifier.send(alert)
    assert len(ses.sent) == 1
    assert len(sns.published) == 1

    s3 = _FakeS3()
    k_json, k_md = S3SummaryWriter("summaries-bucket", client=s3).write(alert, "linear_run_rate")
    assert k_json.endswith(".json") and k_md.endswith(".md")
    assert len(s3.objects) == 2

    sqs = _FakeSqs()
    msg_id = SqsDeadLetterQueue("https://sqs.example/dlq", client=sqs).push({"project_id": "lab-ml"}, "boom")
    assert msg_id == "msg-1"
    assert len(sqs.messages) == 1
