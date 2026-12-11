"""Integration tests for AWS adapters using lightweight mocked AWS clients."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from burnwatch.adapters.aws.athena_usage import AthenaUsageSource
from burnwatch.adapters.aws.dynamodb_rules import DynamoRuleStore
from burnwatch.adapters.aws.dynamodb_state import DynamoStateStore
from burnwatch.adapters.aws.s3_summary import S3SummaryWriter
from burnwatch.adapters.aws.sns_ses_notifier import SnsSesNotifier
from burnwatch.adapters.aws.sqs_dlq import SqsDeadLetterQueue
from burnwatch.models import Alert, Budget
from burnwatch.ports import NotificationDeliveryError


class _ConditionalError(Exception):
    pass


_ConditionalError.__name__ = "ConditionalCheckFailedException"


class _FakeDynamoClient:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def put_item(
        self, TableName: str, Item: dict[str, Any], ConditionExpression: str | None = None
    ) -> None:
        fp = Item["fingerprint"]["S"]
        if ConditionExpression == "attribute_not_exists(fingerprint)" and fp in self.items:
            raise _ConditionalError("ConditionalCheckFailedException")
        self.items[fp] = dict(Item)

    def get_item(self, TableName: str, Key: dict[str, Any]) -> dict[str, Any]:
        fp = Key["fingerprint"]["S"]
        return {"Item": dict(self.items[fp])} if fp in self.items else {}

    def update_item(
        self,
        TableName: str,
        Key: dict[str, Any],
        UpdateExpression: str,
        ExpressionAttributeValues: dict[str, Any],
        ConditionExpression: str | None = None,
        ExpressionAttributeNames: dict[str, str] | None = None,
    ) -> None:
        fp = Key["fingerprint"]["S"]
        item = self.items.get(fp)
        if ConditionExpression and "attribute_exists(fingerprint)" in ConditionExpression and item is None:
            raise _ConditionalError("ConditionalCheckFailedException")
        if item is None:
            item = {"fingerprint": {"S": fp}}
            self.items[fp] = item

        # Evaluate lifecycle conditions faithfully for mocked tests
        if ConditionExpression:
            st = item.get("status", {}).get("S", "")
            highest = int(item.get("highest_sent_severity", {}).get("N", "0"))
            p_sev = int(item.get("pending_severity", {}).get("N", "0"))
            last_err = item.get("last_error", {}).get("S", "")
            lease = item.get("lease_expires_at", {}).get("S", "")

            if "highest_sent_severity < :sev" in ConditionExpression:
                target_sev = int(ExpressionAttributeValues[":sev"]["N"])
                if not (highest < target_sev):
                    raise _ConditionalError("ConditionalCheckFailedException")
                if "pending_severity = :sev" in ConditionExpression:
                    now_val = ExpressionAttributeValues[":now"]["S"]
                    if not (st == "PENDING" and p_sev == target_sev and (last_err != "" or lease <= now_val)):
                        raise _ConditionalError("ConditionalCheckFailedException")
                elif "#st = :detected" in ConditionExpression:
                    if not (st in ("DETECTED", "SENT") or (st == "PENDING" and p_sev < target_sev)):
                        raise _ConditionalError("ConditionalCheckFailedException")
            elif "#st = :pending AND pending_alert_id = :aid" in ConditionExpression:
                if not (st == "PENDING" and item.get("pending_alert_id", {}).get("S", "") == ExpressionAttributeValues[":aid"]["S"]):
                    raise _ConditionalError("ConditionalCheckFailedException")

        names = ExpressionAttributeNames or {}
        set_part = UpdateExpression.removeprefix("SET ").strip()
        for assignment in set_part.split(","):
            lhs, rhs = [x.strip() for x in assignment.split("=", 1)]
            attr = names.get(lhs, lhs)
            item[attr] = ExpressionAttributeValues[rhs]


class _FakeSes:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_email(self, **kwargs: Any) -> None:
        self.sent.append(kwargs)


class _FakeSns:
    def __init__(self, fail_first: bool = False) -> None:
        self.published: list[dict[str, Any]] = []
        self.fail_first = fail_first
        self.calls = 0

    def publish(self, **kwargs: Any) -> None:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise RuntimeError("SNS 503")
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
    writer = S3SummaryWriter("summaries-bucket", client=s3)
    k_json, k_md = writer.write(sample_alert, "linear_run_rate")
    assert k_json.endswith(".json") and k_md.endswith(".md")
    assert len(s3.objects) == 2
    status_key = writer.write_latest_status({"run_id": "r1", "projects": []})
    assert status_key == "status/latest_status.json"

    sqs = _FakeSqs()
    msg_id = SqsDeadLetterQueue("https://sqs.example/dlq", client=sqs).push({"project_id": "lab-ml"}, "boom")
    assert msg_id == "msg-1"
    assert len(sqs.messages) == 1


def test_dynamodb_lifecycle_and_sns_partial_retry(sample_alert: Alert) -> None:
    ddb = DynamoStateStore("BurnWatchState", client=_FakeDynamoClient())
    ctx = {"spend": 412.0}
    claim = ddb.begin_notification(
        "breach-ml", "lab-ml", "2026-11", "FORECAST_CRIT", 3, "a-fc", "2026-11-18T10:00:00+00:00", ctx
    )
    assert claim["action"] == "send"

    ses, sns = _FakeSes(), _FakeSns(fail_first=True)
    notifier = SnsSesNotifier("noreply@example.com", "arn:aws:sns:us-east-1:123:topic", ses, sns)

    with pytest.raises(NotificationDeliveryError) as exc_info:
        notifier.send(sample_alert, skip_channels=claim["skip_channels"])
    assert exc_info.value.delivered_channels == {"email"}

    ddb.mark_notification_failed(
        "breach-ml", str(exc_info.value), "2026-11-18T10:00:02+00:00", delivered_channels={"email"}
    )

    retry_claim = ddb.begin_notification(
        "breach-ml", "lab-ml", "2026-11", "FORECAST_CRIT", 3, "a-fc-new", "2026-11-18T10:00:05+00:00", ctx
    )
    assert retry_claim["action"] == "send"
    assert retry_claim["alert_id"] == "a-fc"
    assert retry_claim["skip_channels"] == {"email"}

    notifier.send(sample_alert, skip_channels=retry_claim["skip_channels"])
    ddb.mark_notification_sent("breach-ml", "a-fc", "FORECAST_CRIT", 3, "2026-11-18T10:00:06+00:00", ctx)
    assert len(ses.sent) == 1
    assert len(sns.published) == 1
    assert ddb.get_last_alert_at("lab-ml") == "2026-11-18T10:00:06+00:00"

    # Same severity suppressed; escalation to CRIT (4) allowed
    dup_claim = ddb.begin_notification(
        "breach-ml", "lab-ml", "2026-11", "FORECAST_CRIT", 3, "a-fc2", "2026-11-19T10:00:00+00:00", ctx
    )
    assert dup_claim["action"] == "suppress"

    esc_claim = ddb.begin_notification(
        "breach-ml", "lab-ml", "2026-11", "CRIT", 4, "a-crit", "2026-11-22T10:00:00+00:00", ctx
    )
    assert esc_claim["action"] == "send"


class _FakeAthena:
    def __init__(self, rows: list[dict[str, Any]] | None = None, never_finish: bool = False) -> None:
        self._rows = rows
        self.never_finish = never_finish
        self.last_query = ""
        self.stopped: list[str] = []

    def start_query_execution(self, **kwargs: Any) -> dict[str, str]:
        self.last_query = kwargs.get("QueryString", "")
        return {"QueryExecutionId": "q-1"}

    def get_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
        if self.never_finish:
            return {"QueryExecution": {"Status": {"State": "RUNNING"}}}
        return {"QueryExecution": {"Status": {"State": "SUCCEEDED"}}}

    def stop_query_execution(self, QueryExecutionId: str) -> None:
        self.stopped.append(QueryExecutionId)

    def get_paginator(self, name: str) -> Any:
        rows = self._rows or [
            {"Data": [{"VarCharValue": "h1"}, {"VarCharValue": "h2"}, {"VarCharValue": "h3"}, {"VarCharValue": "h4"}, {"VarCharValue": "h5"}]},
            {"Data": [{"VarCharValue": "2026-11-01"}, {"VarCharValue": "2026-11-18"}, {"VarCharValue": "EC2"}, {"VarCharValue": "42.50"}, {"VarCharValue": "lab-ml"}]},
        ]

        class _Pag:
            def paginate(self, QueryExecutionId: str) -> list[dict[str, Any]]:
                return [{"ResultSet": {"Rows": rows}}]

        return _Pag()


class _FakeDynamoResource:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {
            "lab-ml": Budget("lab-ml", 500.0, "Maya", "maya@example.edu").to_dict()
        }

    def Table(self, name: str) -> Any:
        store = self.items

        class _Tbl:
            def scan(self, **kwargs: Any) -> dict[str, Any]:
                return {"Items": list(store.values())}

            def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
                pid = Key["project_id"]
                return {"Item": store[pid]} if pid in store else {}

            def put_item(self, Item: dict[str, Any]) -> None:
                store[Item["project_id"]] = Item

        return _Tbl()


def test_athena_and_dynamo_rules_adapters() -> None:
    fake_athena = _FakeAthena()
    default_src = AthenaUsageSource(
        "cur_db",
        "cur_tbl",
        "s3://out/",
        client=fake_athena,
        partition_column="billing_period",
        project_tag_expr="element_at(resource_tags, 'user_project')",
    )
    assert default_src.include_cur_metadata is True
    rows = default_src.load_usage(date(2026, 11, 18), "2026-11")
    assert "billing_period = '2026-11'" in fake_athena.last_query
    assert "element_at(resource_tags, 'user_project')" in fake_athena.last_query
    assert len(rows) == 1
    assert rows[0].project_id == "lab-ml"
    assert rows[0].unblended_cost == 42.50

    # Timeout triggers stop_query_execution and raises TimeoutError
    timeout_athena = _FakeAthena(never_finish=True)
    timeout_src = AthenaUsageSource(
        "cur_db",
        "cur_tbl",
        "s3://out/",
        client=timeout_athena,
        query_timeout_seconds=0.01,
        poll_interval_seconds=0.01,
    )
    with pytest.raises(TimeoutError, match="exceeded timeout"):
        timeout_src.load_usage(date(2026, 11, 18), "2026-11")
    assert timeout_athena.stopped == ["q-1"]

    # Default metadata mode: deduplicates identity_line_item_id, allows Credit, rejects negative Usage, skips non-USD
    meta_rows = [
        {"Data": [{"VarCharValue": c} for c in range(10)]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "100.00", "lab-ml", "id-1", "t1", "Usage", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "100.00", "lab-ml", "id-1", "t1", "Usage", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "-25.00", "lab-ml", "id-2", "t2", "Credit", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "-15.00", "lab-ml", "id-4", "t4", "Usage", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "S3", "10.00", "lab-ml", "id-3", "t3", "Usage", "EUR", "111111111111"]]},
    ]
    src = AthenaUsageSource("db", "tbl", "s3://out/", client=_FakeAthena(meta_rows))
    parsed = src.load_usage(date(2026, 11, 18), "2026-11")
    assert len(parsed) == 2
    assert parsed[0].account_id == "111111111111"
    assert sum(r.unblended_cost for r in parsed) == pytest.approx(75.0)
    assert len(src.warnings) == 3

    rules = DynamoRuleStore("BurnWatchRules", resource=_FakeDynamoResource())
    assert len(rules.list_budgets()) == 1
    updated = rules.update_budget("lab-ml", {"monthly_budget": 750.0}, "finops@example.edu")
    assert updated.monthly_budget == 750.0
    history = rules.get_history()
    assert len(history) == 1
    assert history[0]["who"] == "finops@example.edu"
    assert history[0]["new"]["monthly_budget"] == 750.0


def test_csv_and_athena_parity_for_historical_and_credits(tmp_path: Any) -> None:
    from burnwatch.adapters.local.usage_csv import CsvUsageSource
    from burnwatch.core.finops import (
        compute_account_breakdown,
        compute_historical_comparison,
        compute_tag_coverage,
    )

    csv_file = tmp_path / "cur_multi.csv"
    csv_file.write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,"
        "line_item_unblended_cost,resource_tags_user_project,identity_line_item_id,"
        "identity_time_interval,line_item_line_item_type,line_item_currency_code,line_item_usage_account_id\n"
        "2026-10-01,2026-10-18,EC2,100.00,lab-ml,o1,t1,Usage,USD,111111111111\n"
        "2026-11-01,2026-11-18,EC2,150.00,lab-ml,n1,t1,Usage,USD,111111111111\n"
        "2026-11-01,2026-11-18,EC2,-30.00,lab-ml,n2,t1,Credit,USD,111111111111\n"
        "2026-11-01,2026-11-18,NAT Gateway,50.00,,n3,t1,Usage,USD,222222222222\n"
        "2026-11-01,2026-11-18,NAT Gateway,-10.00,,n4,t1,Refund,USD,222222222222\n",
        encoding="utf-8",
    )

    oct_rows = [
        {"Data": [{"VarCharValue": c} for c in range(10)]},
        {"Data": [{"VarCharValue": v} for v in ["2026-10-01", "2026-10-18", "EC2", "100.00", "lab-ml", "o1", "t1", "Usage", "USD", "111111111111"]]},
    ]
    nov_rows = [
        {"Data": [{"VarCharValue": c} for c in range(10)]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "150.00", "lab-ml", "n1", "t1", "Usage", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "EC2", "-30.00", "lab-ml", "n2", "t1", "Credit", "USD", "111111111111"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "NAT Gateway", "50.00", "", "n3", "t1", "Usage", "USD", "222222222222"]]},
        {"Data": [{"VarCharValue": v} for v in ["2026-11-01", "2026-11-18", "NAT Gateway", "-10.00", "", "n4", "t1", "Refund", "USD", "222222222222"]]},
    ]

    csv_src = CsvUsageSource(csv_file)
    csv_nov = csv_src.load_usage(date(2026, 11, 18), "2026-11")
    csv_oct = csv_src.load_usage(date(2026, 10, 18), "2026-10")

    ath_nov = AthenaUsageSource("db", "tbl", "s3://out/", client=_FakeAthena(nov_rows)).load_usage(date(2026, 11, 18), "2026-11")
    ath_oct = AthenaUsageSource("db", "tbl", "s3://out/", client=_FakeAthena(oct_rows)).load_usage(date(2026, 10, 18), "2026-10")

    assert csv_nov == ath_nov
    assert csv_oct == ath_oct

    budgets = {"lab-ml"}
    assert compute_tag_coverage(csv_nov, budgets) == compute_tag_coverage(ath_nov, budgets)
    assert compute_account_breakdown(csv_nov) == compute_account_breakdown(ath_nov)
    assert compute_historical_comparison(
        csv_nov, csv_oct, date(2026, 11, 18), "2026-11", "2026-10", date(2026, 10, 18), budgets
    ) == compute_historical_comparison(
        ath_nov, ath_oct, date(2026, 11, 18), "2026-11", "2026-10", date(2026, 10, 18), budgets
    )
