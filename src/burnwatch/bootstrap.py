"""Single composition root switching between local offline and AWS adapters."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from burnwatch.observability.logger import JsonLinesLogger
from burnwatch.ports import (
    FailureQueue,
    Notifier,
    RuleStore,
    StateStore,
    SummaryWriter,
    UsageSource,
)


@dataclass
class Container:
    """Resolved runtime dependencies for CloudWard check handlers."""

    backend: str
    usage_source: UsageSource
    rule_store: RuleStore
    state_store: StateStore
    notifier: Notifier
    summary_writer: SummaryWriter
    failure_queue: FailureQueue
    logger: JsonLinesLogger


@dataclass
class ApiContainer:
    """Minimal runtime dependencies for least-privilege API Gateway handlers."""

    backend: str
    rule_store: RuleStore
    summary_writer: SummaryWriter


def build_api_container(base_dir: Path, backend: str | None = None) -> ApiContainer:
    """Instantiate only RuleStore and SummaryWriter for ApiFunction."""
    selected = (backend or os.environ.get("BURNWATCH_BACKEND", "local")).lower()
    if selected == "aws":
        from burnwatch.adapters.aws.dynamodb_rules import DynamoRuleStore
        from burnwatch.adapters.aws.s3_summary import S3SummaryWriter

        return ApiContainer(
            backend="aws",
            rule_store=DynamoRuleStore(os.environ["RULES_TABLE"]),
            summary_writer=S3SummaryWriter(os.environ["SUMMARIES_BUCKET"]),
        )

    from burnwatch.adapters.local.rules_json import JsonRuleStore
    from burnwatch.adapters.local.summary_files import FileSummaryWriter

    return ApiContainer(
        backend="local",
        rule_store=JsonRuleStore(base_dir / "data" / "budgets.json"),
        summary_writer=FileSummaryWriter(base_dir / "outputs" / "summaries"),
    )


def build_container(base_dir: Path, backend: str | None = None) -> Container:
    """Instantiate either local file-backed adapters or AWS adapters."""
    selected = (backend or os.environ.get("BURNWATCH_BACKEND", "local")).lower()
    if selected == "aws":
        from burnwatch.adapters.aws.athena_usage import AthenaUsageSource
        from burnwatch.adapters.aws.dynamodb_rules import DynamoRuleStore
        from burnwatch.adapters.aws.dynamodb_state import DynamoStateStore
        from burnwatch.adapters.aws.s3_summary import S3SummaryWriter
        from burnwatch.adapters.aws.sns_ses_notifier import SnsSesNotifier
        from burnwatch.adapters.aws.sqs_dlq import SqsDeadLetterQueue

        include_cur_metadata = (
            os.environ.get("ATHENA_INCLUDE_CUR_METADATA", "true").lower() not in ("0", "false", "no")
        )
        partition_column = os.environ.get("ATHENA_PARTITION_COLUMN") or None
        project_tag_expr = os.environ.get("ATHENA_PROJECT_TAG_EXPR", "resource_tags_user_project")
        query_timeout = float(os.environ.get("ATHENA_QUERY_TIMEOUT_SECONDS", "45"))
        return Container(
            backend="aws",
            usage_source=AthenaUsageSource(
                os.environ["ATHENA_DATABASE"],
                os.environ["ATHENA_TABLE"],
                os.environ["ATHENA_OUTPUT_S3"],
                include_cur_metadata=include_cur_metadata,
                query_timeout_seconds=query_timeout,
                partition_column=partition_column,
                project_tag_expr=project_tag_expr,
            ),
            rule_store=DynamoRuleStore(os.environ["RULES_TABLE"]),
            state_store=DynamoStateStore(os.environ["STATE_TABLE"]),
            notifier=SnsSesNotifier(
                os.environ.get("SES_SENDER_EMAIL", ""),
                os.environ.get("SNS_TOPIC_ARN", ""),
            ),
            summary_writer=S3SummaryWriter(os.environ["SUMMARIES_BUCKET"]),
            failure_queue=SqsDeadLetterQueue(os.environ["DLQ_URL"]),
            logger=JsonLinesLogger(Path("/tmp/burnwatch.jsonl"), stream_to_stdout=True),
        )

    from burnwatch.adapters.local.dlq_files import FileFailureQueue
    from burnwatch.adapters.local.notifier_outbox import OutboxNotifier
    from burnwatch.adapters.local.rules_json import JsonRuleStore
    from burnwatch.adapters.local.state_json import JsonStateStore
    from burnwatch.adapters.local.summary_files import FileSummaryWriter
    from burnwatch.adapters.local.usage_csv import CsvUsageSource

    outputs_dir = base_dir / "outputs"
    return Container(
        backend="local",
        usage_source=CsvUsageSource(base_dir / "data" / "usage_sample.csv"),
        rule_store=JsonRuleStore(base_dir / "data" / "budgets.json"),
        state_store=JsonStateStore(outputs_dir / "state.json"),
        notifier=OutboxNotifier(outputs_dir / "outbox"),
        summary_writer=FileSummaryWriter(outputs_dir / "summaries"),
        failure_queue=FileFailureQueue(outputs_dir / "dlq"),
        logger=JsonLinesLogger(outputs_dir / "logs" / "burnwatch.jsonl"),
    )
