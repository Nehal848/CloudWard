"""Lambda-style handlers for cost checking and budget configuration."""

from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from burnwatch.aggregator import aggregate_spend, sum_services
from burnwatch.config import (
    MAX_RETRIES,
    MAX_WORKERS,
    RETRY_BASE_DELAY_SECONDS,
    UNASSIGNED_PROJECT,
    get_project_root,
)
from burnwatch.dlq import DeadLetterQueue
from burnwatch.drivers import compute_top_drivers
from burnwatch.fingerprint import compute_fingerprint
from burnwatch.forecast import compute_forecast
from burnwatch.logger import JsonLinesLogger
from burnwatch.models import Alert, Budget, ProjectStatus
from burnwatch.notifier import OutboxNotifier
from burnwatch.rule_store import JsonRuleStore
from burnwatch.state_store import JsonStateStore
from burnwatch.summary import SummaryWriter
from burnwatch.tiers import (
    compute_actual_tier,
    compute_effective_tier,
    format_display_tier,
    is_alertable_tier,
)
from burnwatch.usage_source import CsvUsageSource


def _resolve_period(as_of: date, period: str) -> str:
    if not period or period == "auto":
        return f"{as_of.year:04d}-{as_of.month:02d}"
    return period


def _evaluate_single_project(
    budget: Budget,
    service_totals: dict[str, float],
    as_of: date,
    billing_period: str,
    state_store: JsonStateStore,
    notifier: OutboxNotifier,
    summary_writer: SummaryWriter,
    inject_failure: str | None,
) -> tuple[ProjectStatus, str]:
    """Evaluate one project and emit alert/summary if new breach."""
    if inject_failure == budget.project_id:
        raise RuntimeError(f"Injected failure for project '{budget.project_id}'")

    spend = sum_services(service_totals)
    pct_used = (spend / budget.monthly_budget) * 100.0 if budget.monthly_budget > 0 else 0.0
    actual_tier = compute_actual_tier(pct_used, budget.thresholds)
    forecast_spend, forecast_pct, forecast_method = compute_forecast(
        spend, budget.monthly_budget, as_of
    )
    crit_threshold = budget.thresholds[2]
    effective_tier = compute_effective_tier(actual_tier, forecast_pct, crit_threshold)
    display_tier = format_display_tier(effective_tier)
    trigger = "forecast" if effective_tier == "FORECAST_CRIT" else "actual"
    top_drivers = compute_top_drivers(service_totals)

    fingerprint: str | None = None
    outcome = "ok"
    if is_alertable_tier(effective_tier) and top_drivers:
        top_driver_name = top_drivers[0].service
        fingerprint = compute_fingerprint(
            budget.project_id, billing_period, effective_tier, top_driver_name
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        alert_id = f"{as_of.isoformat()}_{budget.project_id}_{effective_tier}_{fingerprint[:8]}"
        written = state_store.put_if_absent(
            fingerprint,
            {
                "project_id": budget.project_id,
                "billing_period": billing_period,
                "effective_tier": effective_tier,
                "top_driver": top_driver_name,
                "created_at": now_iso,
            },
        )
        if written:
            alert = Alert(
                alert_id=alert_id,
                project_id=budget.project_id,
                billing_period=billing_period,
                as_of=as_of.isoformat(),
                effective_tier=effective_tier,
                display_tier=display_tier,
                trigger=trigger,
                spend=spend,
                monthly_budget=budget.monthly_budget,
                pct_used=pct_used,
                forecast_spend=forecast_spend,
                forecast_pct=forecast_pct,
                top_drivers=top_drivers,
                owner_name=budget.owner_name,
                owner_email=budget.owner_email,
                sms_enabled=budget.sms_enabled,
                fingerprint=fingerprint,
                created_at=now_iso,
            )
            notifier.send(alert)
            summary_writer.write(alert, forecast_method)
            outcome = "alert_sent"
        else:
            outcome = "suppressed_duplicate"

    status = ProjectStatus(
        project_id=budget.project_id,
        billing_period=billing_period,
        as_of=as_of.isoformat(),
        spend=spend,
        monthly_budget=budget.monthly_budget,
        pct_used=pct_used,
        actual_tier=actual_tier,
        effective_tier=effective_tier,
        display_tier=display_tier,
        forecast_spend=forecast_spend,
        forecast_pct=forecast_pct,
        forecast_method=forecast_method,
        trigger=trigger,
        top_drivers=top_drivers,
        owner_name=budget.owner_name,
        owner_email=budget.owner_email,
        sms_enabled=budget.sms_enabled,
        fingerprint=fingerprint,
        last_alert_at=state_store.get_last_alert_at(budget.project_id),
        is_unassigned=False,
    )
    return status, outcome


def _run_with_retries(
    budget: Budget,
    service_totals: dict[str, float],
    as_of: date,
    billing_period: str,
    state_store: JsonStateStore,
    notifier: OutboxNotifier,
    summary_writer: SummaryWriter,
    dlq: DeadLetterQueue,
    logger: JsonLinesLogger,
    run_id: str,
    inject_failure: str | None,
    max_retries: int,
    base_delay: float,
) -> tuple[ProjectStatus | None, str]:
    """Run one project evaluation with exponential backoff; push to DLQ on final failure."""
    start = time.perf_counter()
    last_error = ""
    for attempt in range(max_retries):
        try:
            status, outcome = _evaluate_single_project(
                budget,
                service_totals,
                as_of,
                billing_period,
                state_store,
                notifier,
                summary_writer,
                inject_failure,
            )
            duration_ms = (time.perf_counter() - start) * 1000.0
            logger.log(run_id, budget.project_id, outcome, duration_ms)
            return status, outcome
        except Exception as exc:
            last_error = str(exc)
            if attempt < max_retries - 1 and base_delay > 0:
                time.sleep(base_delay * (2**attempt))

    dlq.push(
        {
            "run_id": run_id,
            "project_id": budget.project_id,
            "as_of": as_of.isoformat(),
            "billing_period": billing_period,
        },
        last_error,
    )
    duration_ms = (time.perf_counter() - start) * 1000.0
    logger.log(run_id, budget.project_id, "failed_dlq", duration_ms, error=last_error)
    return None, "failed"


def check_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Lambda-style handler that runs the daily cost check across all projects."""
    base_dir = Path(event.get("base_dir") or get_project_root())
    as_of = date.fromisoformat(str(event["as_of"]))
    billing_period = _resolve_period(as_of, str(event.get("period", "auto")))
    inject_failure = event.get("inject_failure")
    max_retries = int(event.get("max_retries", MAX_RETRIES))
    base_delay = float(event.get("retry_base_delay", RETRY_BASE_DELAY_SECONDS))
    run_id = str(event.get("run_id") or uuid.uuid4().hex[:12])

    usage_source = CsvUsageSource(base_dir / "data" / "usage_sample.csv")
    rule_store = JsonRuleStore(base_dir / "data" / "budgets.json")
    state_store = JsonStateStore(base_dir / "state" / "state.json")
    notifier = OutboxNotifier(base_dir / "outbox")
    summary_writer = SummaryWriter(base_dir / "summaries")
    dlq = DeadLetterQueue(base_dir / "dlq")
    logger = JsonLinesLogger(base_dir / "logs" / "burnwatch.jsonl")

    rows = usage_source.load_usage(as_of, billing_period)
    aggregated = aggregate_spend(rows)
    budgets = rule_store.list_budgets()

    statuses: list[ProjectStatus] = []
    alerts_sent = 0
    suppressed = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(
                _run_with_retries,
                budget,
                aggregated.get(budget.project_id, {}),
                as_of,
                billing_period,
                state_store,
                notifier,
                summary_writer,
                dlq,
                logger,
                run_id,
                inject_failure,
                max_retries,
                base_delay,
            ): budget.project_id
            for budget in budgets
        }
        for future in as_completed(futures):
            status, outcome = future.result()
            if status is not None:
                statuses.append(status)
            if outcome == "alert_sent":
                alerts_sent += 1
            elif outcome == "suppressed_duplicate":
                suppressed += 1
            elif outcome == "failed":
                failed += 1

    budget_order = {b.project_id: idx for idx, b in enumerate(budgets)}
    statuses.sort(key=lambda s: budget_order.get(s.project_id, 999))

    unassigned_services = aggregated.get(UNASSIGNED_PROJECT, {})
    unassigned_cost = sum_services(unassigned_services)
    unassigned_status = ProjectStatus(
        project_id=UNASSIGNED_PROJECT,
        billing_period=billing_period,
        as_of=as_of.isoformat(),
        spend=unassigned_cost,
        monthly_budget=None,
        pct_used=None,
        actual_tier="UNASSIGNED",
        effective_tier="UNASSIGNED",
        display_tier="UNASSIGNED",
        forecast_spend=None,
        forecast_pct=None,
        forecast_method="none",
        trigger="none",
        top_drivers=compute_top_drivers(unassigned_services),
        owner_name="Unassigned",
        owner_email="",
        sms_enabled=False,
        fingerprint=None,
        last_alert_at=None,
        is_unassigned=True,
    )

    result = {
        "run_id": run_id,
        "as_of": as_of.isoformat(),
        "billing_period": billing_period,
        "projects": [s.to_dict() for s in statuses],
        "unassigned": unassigned_status.to_dict(),
        "warnings": list(usage_source.warnings),
        "metrics": {
            "checked": len(budgets),
            "alerts_sent": alerts_sent,
            "suppressed": suppressed,
            "failed": failed,
            "unassigned_cost": round(unassigned_cost, 2),
        },
    }

    latest_path = base_dir / "state" / "latest_status.json"
    latest_path.parent.mkdir(parents=True, exist_ok=True)
    latest_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def config_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Lambda-style handler for reading and updating project budgets."""
    base_dir = Path(event.get("base_dir") or get_project_root())
    rule_store = JsonRuleStore(base_dir / "data" / "budgets.json")
    method = str(event.get("method", "GET")).upper()
    project_id = event.get("project_id")

    if method == "GET":
        return {
            "statusCode": 200,
            "body": {
                "budgets": [b.to_dict() for b in rule_store.list_budgets()],
                "history": rule_store.get_history(),
            },
        }

    if method == "PUT":
        if not project_id:
            return {"statusCode": 400, "body": {"error": "project_id is required"}}
        try:
            updated = rule_store.update_budget(
                str(project_id),
                dict(event.get("body") or {}),
                str(event.get("actor") or "finops-admin"),
            )
            return {"statusCode": 200, "body": updated.to_dict()}
        except KeyError as exc:
            return {"statusCode": 404, "body": {"error": str(exc)}}
        except ValueError as exc:
            return {"statusCode": 400, "body": {"error": str(exc)}}

    return {"statusCode": 405, "body": {"error": f"Unsupported method: {method}"}}
