"""Amazon Athena usage source adapter over CUR Parquet in S3."""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from burnwatch.config import UNASSIGNED_PROJECT
from burnwatch.models import UsageRow
from burnwatch.ports import UsageSource


class AthenaUsageSource(UsageSource):
    """Query CUR Parquet in S3 via Amazon Athena."""

    def __init__(self, database: str, table: str, output_s3: str, client: Any = None) -> None:
        self.database = database
        self.table = table
        self.output_s3 = output_s3
        if client is None:
            import boto3

            client = boto3.client("athena")
        self.client = client
        self.warnings: list[str] = []

    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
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
        paginator = self.client.get_paginator("get_query_results")
        for page_idx, page in enumerate(paginator.paginate(QueryExecutionId=exec_id)):
            result_rows = page["ResultSet"]["Rows"]
            start = 1 if page_idx == 0 else 0
            for raw in result_rows[start:]:
                cols = [c.get("VarCharValue", "") for c in raw["Data"]]
                cost = float(cols[3] or 0.0)
                if cost < 0:
                    continue
                rows.append(
                    UsageRow(
                        billing_period=billing_period,
                        usage_date=date.fromisoformat(cols[1][:10]),
                        product_code=cols[2],
                        unblended_cost=cost,
                        project_id=cols[4] or UNASSIGNED_PROJECT,
                    )
                )
        return rows
