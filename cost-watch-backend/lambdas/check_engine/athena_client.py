"""Amazon Athena client for querying month-to-date CUR Parquet spend."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import boto3

SQL_PATH = Path(__file__).resolve().parent.parent.parent / "sql" / "monthly_project_spend.sql"


def build_monthly_spend_query(database: str, table: str, year: int, month: int) -> str:
    """Render the month-to-date CUR Parquet aggregation query."""
    if SQL_PATH.exists():
        template = SQL_PATH.read_text(encoding="utf-8")
        return template.format(database=database, table=table, year=f"{year:04d}", month=f"{month:02d}")
    return (
        "SELECT COALESCE(NULLIF(TRIM(resource_tags_user_project), ''), 'unassigned') AS project_id, "
        "line_item_product_code AS service, ROUND(SUM(line_item_unblended_cost), 4) AS spend "
        f'FROM "{database}"."{table}" '
        f"WHERE year = '{year:04d}' AND month = '{month:02d}' AND line_item_unblended_cost > 0 "
        "GROUP BY 1, 2;"
    )


def query_monthly_project_spend(
    database: str,
    table: str,
    output_s3: str,
    year: int,
    month: int,
    client: Any = None,
    poll_interval_seconds: float = 0.5,
) -> dict[str, dict[str, float]]:
    """Execute Athena SQL, poll until SUCCEEDED, and return `{project: {service: spend}}`."""
    athena = client or boto3.client("athena")
    sql = build_monthly_spend_query(database, table, year, month)

    start_resp = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": database},
        ResultConfiguration={"OutputLocation": output_s3},
    )
    execution_id = start_resp["QueryExecutionId"]

    while True:
        exec_resp = athena.get_query_execution(QueryExecutionId=execution_id)
        status = exec_resp["QueryExecution"]["Status"]
        state = status["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            reason = status.get("StateChangeReason", "Unknown Athena error")
            raise RuntimeError(f"Athena query {execution_id} {state}: {reason}")
        time.sleep(poll_interval_seconds)

    totals: dict[str, dict[str, float]] = defaultdict(dict)
    paginator = athena.get_paginator("get_query_results")
    for page_idx, page in enumerate(paginator.paginate(QueryExecutionId=execution_id)):
        rows = page.get("ResultSet", {}).get("Rows", [])
        start_row = 1 if page_idx == 0 else 0
        for row in rows[start_row:]:
            cols = [col.get("VarCharValue", "") for col in row.get("Data", [])]
            if len(cols) < 3:
                continue
            project = (cols[0] or "").strip() or "unassigned"
            service = (cols[1] or "").strip() or "Other"
            spend = float(cols[2] or 0.0)
            totals[project][service] = totals[project].get(service, 0.0) + spend

    return {proj: dict(svcs) for proj, svcs in totals.items()}
