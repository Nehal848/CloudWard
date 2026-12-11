"""Integration tests for AWS adapters using lightweight mocked AWS clients."""

from __future__ import annotations

from datetime import date
from typing import Any

from burnwatch.adapters.aws.athena_usage import AthenaUsageSource
from burnwatch.adapters.aws.dynamodb_rules import DynamoRuleStore
from burnwatch.adapters.aws.dynamodb_state import DynamoStateStore
from burnwatch.adapters.aws.s3_summary import S3SummaryWriter
from burnwatch.adapters.aws.sns_ses_notifier import SnsSesNotifier
from burnwatch.adapters.aws.sqs_dlq import SqsDeadLetterQueue
from burnwatch.models import Alert, Budget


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


def test_aws_adapters_with_mocks(sample_alert: Alert) -> None:
    ddb = DynamoStateStore("BurnWatchState", client=_FakeDynamoClient())
    assert ddb.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18"})
    assert not ddb.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18"})
    assert ddb.exists("fp-1")

    ses, sns = _FakeSes(), _FakeSns()
    notifier = SnsSesNotifier("noreply@example.com", "arn:aws:sns:us-east-1:123:topic", ses, sns)
    notifier.send(sample_alert)
    assert len(ses.sent) == 1
    assert len(sns.published) == 1

    s3 = _FakeS3()
    k_json, k_md = S3SummaryWriter("summaries-bucket", client=s3).write(sample_alert, "linear_run_rate")
    assert k_json.endswith(".json") and k_md.endswith(".md")
    assert len(s3.objects) == 2

    sqs = _FakeSqs()
    msg_id = SqsDeadLetterQueue("https://sqs.example/dlq", client=sqs).push({"project_id": "lab-ml"}, "boom")
    assert msg_id == "msg-1"
    assert len(sqs.messages) == 1


class _FakeAthena:
    def start_query_execution(self, **kwargs: Any) -> dict[str, str]:
        return {"QueryExecutionId": "q-1"}

    def get_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
        return {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}}

    def get_paginator(self, name: str) -> Any:
        class _Pag:
            def paginate(self, QueryExecutionId: str) -> list[dict[str, Any]]:
                return [{
                    "ResultSet": {
                        "Rows": [
                            {"Data": [{"VarCharValue": "h1"}, {"VarCharValue": "h2"}, {"VarCharValue": "h3"}, {"VarCharValue": "h4"}, {"VarCharValue": "h5"}]},
                            {"Data": [{"VarCharValue": "2026-11-01"}, {"VarCharValue": "2026-11-18"}, {"VarCharValue": "EC2"}, {"VarCharValue": "42.50"}, {"VarCharValue": "lab-ml"}]},
                        ]
                    }
                }]
        return _Pag()


class _FakeDynamoResource:
    def __init__(self) -> None:
        self.items = {"lab-ml": Budget("lab-ml", 500.0, "Maya", "maya@example.edu").to_dict()}

    def Table(self, name: str) -> Any:
        store = self.items

        class _Tbl:
            def scan(self) -> dict[str, Any]:
                return {"Items": list(store.values())}

            def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
                pid = Key["project_id"]
                return {"Item": store[pid]} if pid in store else {}

            def put_item(self, Item: dict[str, Any]) -> None:
                store[Item["project_id"]] = Item

        return _Tbl()


def test_athena_and_dynamo_rules_adapters() -> None:
    rows = AthenaUsageSource("db", "tbl", "s3://out/", client=_FakeAthena()).load_usage(date(2026, 11, 18), "2026-11")
    assert len(rows) == 1
    assert rows[0].project_id == "lab-ml"
    assert rows[0].unblended_cost == 42.50

    rules = DynamoRuleStore("BurnWatchRules", resource=_FakeDynamoResource())
    assert len(rules.list_budgets()) == 1
    updated = rules.update_budget("lab-ml", {"monthly_budget": 750.0}, "finops")
    assert updated.monthly_budget == 750.0
