"""Amazon Athena usage source adapter over CUR Parquet in S3."""

from __future__ import annotations

import math
import re
import time
from datetime import date
from typing import Any

from burnwatch.adapters.local.usage_csv import CREDIT_ADJUSTMENT_TYPES
from burnwatch.config import UNASSIGNED_PROJECT
from burnwatch.models import UsageRow
from burnwatch.ports import UsageSource

_BILLING_PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")


class AthenaUsageSource(UsageSource):
    """Query CUR Parquet in S3 via Amazon Athena and normalize into UsageRow records."""

    def __init__(
        self,
        database: str,
        table: str,
        output_s3: str,
        client: Any = None,
        allow_negative_adjustments: bool = False,
        include_cur_metadata: bool = True,
    ) -> None:
        self.database = database
        self.table = table
        self.output_s3 = output_s3
        if client is None:
            import boto3

            client = boto3.client("athena")
        self.client = client
        self.allow_negative_adjustments = allow_negative_adjustments
        self.include_cur_metadata = include_cur_metadata
        self.warnings: list[str] = []

    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        self.warnings = []
        if not _BILLING_PERIOD_RE.fullmatch(billing_period):
            raise ValueError(f"Invalid billing_period format '{billing_period}' (expected YYYY-MM)")

        if self.include_cur_metadata:
            query = (
                "SELECT bill_billing_period_start_date, line_item_usage_start_date, "
                "line_item_product_code, line_item_unblended_cost, "
                "COALESCE(NULLIF(TRIM(resource_tags_user_project), ''), 'unassigned') AS project_id, "
                "identity_line_item_id, identity_time_interval, "
                "line_item_line_item_type, line_item_currency_code "
                f"FROM {self.database}.{self.table} "
                f"WHERE substr(CAST(bill_billing_period_start_date AS varchar), 1, 7) = '{billing_period}' "
                f"AND date(line_item_usage_start_date) <= date('{as_of.isoformat()}')"
            )
        else:
            query = (
                "SELECT bill_billing_period_start_date, line_item_usage_start_date, "
                "line_item_product_code, SUM(line_item_unblended_cost) AS cost, "
                "COALESCE(NULLIF(TRIM(resource_tags_user_project), ''), 'unassigned') AS project_id "
                f"FROM {self.database}.{self.table} "
                f"WHERE substr(CAST(bill_billing_period_start_date AS varchar), 1, 7) = '{billing_period}' "
                f"AND date(line_item_usage_start_date) <= date('{as_of.isoformat()}') "
                "GROUP BY 1, 2, 3, 5"
            )

        exec_id = self.client.start_query_execution(
            QueryString=query,
            QueryExecutionContext={"Database": self.database},
            ResultConfiguration={"OutputLocation": self.output_s3},
        )["QueryExecutionId"]

        while True:
            status = self.client.get_query_execution(QueryExecutionId=exec_id)["QueryExecution"]["Status"]
            state = status["State"]
            if state == "SUCCEEDED":
                break
            if state in ("FAILED", "CANCELLED"):
                raise RuntimeError(f"Athena query {state}: {status.get('StateChangeReason', '')}")
            time.sleep(0.5)

        rows: list[UsageRow] = []
        seen_ids: set[tuple[str, str]] = set()
        paginator = self.client.get_paginator("get_query_results")
        for page_idx, page in enumerate(paginator.paginate(QueryExecutionId=exec_id)):
            result_rows = page["ResultSet"]["Rows"]
            start = 1 if page_idx == 0 else 0
            for raw in result_rows[start:]:
                cols = [c.get("VarCharValue", "") for c in raw["Data"]]
                line_item_id = cols[5].strip() or None if len(cols) > 5 else None
                time_interval = cols[6].strip() if len(cols) > 6 else ""
                if line_item_id is not None:
                    dedup_key = (line_item_id, time_interval)
                    if dedup_key in seen_ids:
                        self.warnings.append(f"Duplicate CUR record ({line_item_id})")
                        continue
                    seen_ids.add(dedup_key)

                currency = cols[8].strip().upper() or "USD" if len(cols) > 8 else "USD"
                if currency != "USD":
                    self.warnings.append(f"Unsupported currency '{currency}' (expected USD)")
                    continue

                cost = float(cols[3] or 0.0)
                if not math.isfinite(cost):
                    self.warnings.append(f"Non-finite cost ({cost})")
                    continue

                line_item_type = cols[7].strip() or None if len(cols) > 7 else None
                is_credit_type = (
                    line_item_type is not None
                    and line_item_type.lower() in CREDIT_ADJUSTMENT_TYPES
                )
                if cost < 0 and not (self.allow_negative_adjustments or is_credit_type):
                    self.warnings.append(f"Negative net cost ({cost})")
                    continue

                rows.append(
                    UsageRow(
                        billing_period=billing_period,
                        usage_date=date.fromisoformat(cols[1][:10]),
                        product_code=cols[2].strip(),
                        unblended_cost=cost,
                        project_id=(cols[4] or "").strip() or UNASSIGNED_PROJECT,
                        line_item_id=line_item_id,
                        line_item_type=line_item_type,
                        currency=currency,
                    )
                )
        return rows
