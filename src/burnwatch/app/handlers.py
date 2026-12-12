"""Lambda-style handlers for cost checking, budget configuration, and API Gateway routes."""

from __future__ import annotations

import calendar
import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from burnwatch.bootstrap import build_api_container, build_container
from burnwatch.config import (
    ANOMALY_COOLDOWN_DAYS,
    ANOMALY_MIN_BASELINE_DAYS,
    ANOMALY_MIN_DOLLAR_DELTA,
    ANOMALY_MIN_PCT_DEVIATION,
    ANOMALY_Z_THRESHOLD,
    FORECAST_MIN_BACKTEST_POINTS,
    FRESHNESS_CURRENT_MAX_LAG_DAYS,
    FRESHNESS_DELAYED_MAX_LAG_DAYS,
    MAX_RETRIES,
    MAX_WORKERS,
    RETRY_BASE_DELAY_SECONDS,
    UNASSIGNED_PROJECT,
    get_project_root,
)
from burnwatch.core.aggregator import aggregate_spend, sum_services
from burnwatch.core.anomaly import detect_anomalies
from burnwatch.core.drivers import compute_top_drivers
from burnwatch.core.finops import (
    compute_account_breakdown,
    compute_forecast_details,
    compute_freshness,
    compute_historical_comparison,
    compute_tag_coverage,
    previous_billing_period_and_cutoff,
)
from burnwatch.core.fingerprint import compute_breach_id
from burnwatch.core.forecast_eval import evaluate_forecast_models
from burnwatch.core.recommendations import generate_recommendations
from burnwatch.core.forecast import compute_forecast
from burnwatch.core.tiers import (
    TIER_SEVERITY,
    compute_actual_tier,
    compute_effective_tier,
    compute_pct_used,
    format_display_tier,
    is_alertable_tier,
)
from burnwatch.models import Alert, Budget, ProjectStatus


def _resolve_period(as_of: date, period: str) -> str:
    if not period or period == "auto":
        return f"{as_of.year:04d}-{as_of.month:02d}"
    return period


def _bounded_workers() -> int:
    raw = os.environ.get("BURNWATCH_MAX_WORKERS")
    if not raw:
        return MAX_WORKERS
    try:
        return max(1, min(8, int(raw)))
    except ValueError:
        return MAX_WORKERS


def _parse_cognito_groups(raw_groups: Any) -> set[str]:
    if isinstance(raw_groups, list):
        return {str(g).strip() for g in raw_groups if str(g).strip()}
    if isinstance(raw_groups, str):
        cleaned = raw_groups.strip().strip("[]")
        return {g.strip().strip("'\"") for g in re.split(r"[\s,]+", cleaned) if g.strip()}
    return set()


def _authorize_api_request(
    event: dict[str, Any], backend: str, require_write: bool
) -> tuple[str | None, int, str]:
    """Enforce Cognito JWT group RBAC when invoked via API Gateway or AWS backend."""
    req_ctx = event.get("requestContext") or {}
    authorizer = req_ctx.get("authorizer") or {}
    jwt_ctx = authorizer.get("jwt") or {}
    claims = jwt_ctx.get("claims") or authorizer.get("claims")

    if claims is None:
        if backend == "aws":
            return None, 401, "Unauthorized: Cognito JWT claims required"
        return str(event.get("actor") or "finops-admin"), 200, ""

    groups = _parse_cognito_groups(claims.get("cognito:groups"))
    actor = str(
        claims.get("email")
        or claims.get("cognito:username")
        or claims.get("username")
        or claims.get("sub")
        or "cognito-user"
    )
    if require_write:
        if "FinOps" not in groups:
            return None, 403, "Forbidden: FinOps Cognito group required"
        return actor, 200, ""

    if "FinOps" not in groups and "Viewer" not in groups:
        return None, 403, "Forbidden: Viewer or FinOps Cognito group required"
    return actor, 200, ""


def _evaluate_single_project(
    budget: Budget,
    service_totals: dict[str, float],
    as_of: date,
    billing_period: str,
    container: Any,
    run_id: str,
    inject_failure: str | None,
    freshness: dict[str, Any] | None = None,
    proj_mom: dict[str, Any] | None = None,
) -> tuple[ProjectStatus, str]:
    """Evaluate one project and emit alert/summary if new breach."""
    if inject_failure == budget.project_id:
        raise RuntimeError(f"Injected failure for project '{budget.project_id}'")

    spend = sum_services(service_totals)
    pct_used = compute_pct_used(spend, budget.monthly_budget)
    actual_tier = compute_actual_tier(pct_used, budget.thresholds, spend=spend)
    forecast_spend, forecast_pct, forecast_method = compute_forecast(
        spend, budget.monthly_budget, as_of
    )
    f_status = (freshness or {}).get("status", "CURRENT")
    f_days = (freshness or {}).get("active_usage_days")
    f_gen_at = (freshness or {}).get("ingested_at") or datetime.now(timezone.utc).isoformat()
    prev_mtd = proj_mom.get("previous_spend") if proj_mom and proj_mom.get("previous_spend", 0) > 0 else None
    forecast_details = compute_forecast_details(
        spend,
        budget.monthly_budget,
        as_of,
        generated_at=f_gen_at,
        freshness_status=f_status,
        active_usage_days=f_days,
        previous_mtd_spend=prev_mtd,
    )
    effective_tier = compute_effective_tier(actual_tier, forecast_pct, budget.thresholds[2])
    display_tier = format_display_tier(effective_tier)
    trigger = "forecast" if effective_tier == "FORECAST_CRIT" else "actual"
    top_drivers = compute_top_drivers(service_totals)

    breach_id = compute_breach_id(budget.project_id, billing_period)
    fingerprint: str | None = None
    outcome = "ok"
    context = {
        "current_tier": effective_tier,
        "spend": round(spend, 2),
        "pct_used": round(pct_used, 1) if pct_used is not None else None,
        "top_drivers": [d.to_dict() for d in top_drivers],
        "as_of": as_of.isoformat(),
    }

    if is_alertable_tier(effective_tier) and top_drivers:
        fingerprint = breach_id
        severity = TIER_SEVERITY[effective_tier]
        now_iso = datetime.now(timezone.utc).isoformat()
        proposed_alert_id = f"{as_of.isoformat()}_{budget.project_id}_{effective_tier}_{breach_id[:8]}"
        claim = container.state_store.begin_notification(
            breach_id=breach_id,
            project_id=budget.project_id,
            billing_period=billing_period,
            effective_tier=effective_tier,
            severity=severity,
            alert_id=proposed_alert_id,
            now_iso=now_iso,
            context=context,
        )
        if claim["action"] == "send":
            alert_id = str(claim["alert_id"])
            skip_channels = set(claim.get("skip_channels") or ())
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
                fingerprint=breach_id,
                created_at=now_iso,
            )
            try:
                container.notifier.send(alert, skip_channels=skip_channels)
            except Exception as exc:
                delivered = set(getattr(exc, "delivered_channels", ()))
                container.state_store.mark_notification_failed(
                    breach_id,
                    str(exc),
                    datetime.now(timezone.utc).isoformat(),
                    delivered_channels=delivered,
                )
                container.logger.log(
                    run_id,
                    budget.project_id,
                    "notification_delivery_failed",
                    0.0,
                    error=str(exc),
                )
                raise

            sent_iso = datetime.now(timezone.utc).isoformat()
            container.state_store.mark_notification_sent(
                breach_id=breach_id,
                alert_id=alert_id,
                effective_tier=effective_tier,
                severity=severity,
                now_iso=sent_iso,
                context=context,
            )
            container.summary_writer.write(alert, forecast_method, freshness=freshness)
            outcome = "alert_sent"
        else:
            outcome = "suppressed_duplicate"
            state_data = claim.get("state") or {}
            last_alert_id = claim.get("alert_id") or state_data.get("last_alert_id")
            if last_alert_id and claim.get("reason") == "severity_already_notified":
                summary_snapshot = Alert(
                    alert_id=str(last_alert_id),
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
                    fingerprint=breach_id,
                    created_at=str(state_data.get("last_alert_at") or now_iso),
                )
                container.summary_writer.write(summary_snapshot, forecast_method, freshness=freshness)
    else:
        container.state_store.update_breach_context(
            breach_id, context, datetime.now(timezone.utc).isoformat()
        )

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
        last_alert_at=container.state_store.get_last_alert_at(budget.project_id),
        is_unassigned=False,
        forecast_details=forecast_details,
        mom_comparison=proj_mom,
    )
    return status, outcome


def _run_with_retries(
    budget: Budget,
    service_totals: dict[str, float],
    as_of: date,
    billing_period: str,
    container: Any,
    run_id: str,
    inject_failure: str | None,
    max_retries: int,
    base_delay: float,
    freshness: dict[str, Any] | None = None,
    proj_mom: dict[str, Any] | None = None,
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
                container,
                run_id,
                inject_failure,
                freshness=freshness,
                proj_mom=proj_mom,
            )
            duration_ms = (time.perf_counter() - start) * 1000.0
            container.logger.log(run_id, budget.project_id, outcome, duration_ms)
            return status, outcome
        except Exception as exc:
            last_error = str(exc)
            if attempt < max_retries - 1 and base_delay > 0:
                time.sleep(base_delay * (2**attempt))

    container.failure_queue.push(
        {
            "run_id": run_id,
            "project_id": budget.project_id,
            "as_of": as_of.isoformat(),
            "billing_period": billing_period,
        },
        last_error,
    )
    duration_ms = (time.perf_counter() - start) * 1000.0
    container.logger.log(run_id, budget.project_id, "failed_dlq", duration_ms, error=last_error)
    return None, "failed"


def check_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Lambda-style handler that runs the daily cost check across all projects."""
    run_start = time.perf_counter()
    base_dir = Path(event.get("base_dir") or get_project_root())
    as_of_raw = event.get("as_of") or datetime.now(timezone.utc).date().isoformat()
    as_of = date.fromisoformat(str(as_of_raw))
    billing_period = _resolve_period(as_of, str(event.get("period", "auto")))
    inject_failure = event.get("inject_failure")
    max_retries = int(event.get("max_retries", MAX_RETRIES))
    base_delay = float(event.get("retry_base_delay", RETRY_BASE_DELAY_SECONDS))
    run_id = str(event.get("run_id") or getattr(context, "aws_request_id", None) or uuid.uuid4().hex[:12])

    container = build_container(base_dir)
    usage_start = time.perf_counter()
    try:
        rows = container.usage_source.load_usage(as_of, billing_period)
    except Exception as exc:
        container.logger.log(
            run_id,
            "_usage",
            "athena_query_failed" if container.backend == "aws" else "usage_load_failed",
            (time.perf_counter() - usage_start) * 1000.0,
            error=str(exc),
        )
        raise

    ingested_at = datetime.now(timezone.utc).isoformat()
    current_warnings = list(getattr(container.usage_source, "warnings", []))

    prev_period, prev_cutoff = previous_billing_period_and_cutoff(as_of, billing_period)
    prev_y, prev_m = (int(x) for x in prev_period.split("-", 1))
    prev_month_end = date(prev_y, prev_m, calendar.monthrange(prev_y, prev_m)[1])
    try:
        prev_full_rows = container.usage_source.load_usage(prev_month_end, prev_period)
    except Exception:
        prev_full_rows = []
    finally:
        if hasattr(container.usage_source, "warnings"):
            container.usage_source.warnings = current_warnings
    prev_rows = [r for r in prev_full_rows if r.usage_date <= prev_cutoff]

    aggregated = aggregate_spend(rows)
    budgets = container.rule_store.list_budgets()
    budgeted_ids = {b.project_id for b in budgets}

    freshness_current_lag = int(
        event.get("freshness_current_max_lag_days")
        or os.environ.get("FRESHNESS_CURRENT_MAX_LAG_DAYS")
        or FRESHNESS_CURRENT_MAX_LAG_DAYS
    )
    freshness_delayed_lag = int(
        event.get("freshness_delayed_max_lag_days")
        or os.environ.get("FRESHNESS_DELAYED_MAX_LAG_DAYS")
        or FRESHNESS_DELAYED_MAX_LAG_DAYS
    )
    execution_at = datetime.now(timezone.utc).isoformat()
    freshness = compute_freshness(
        rows,
        as_of,
        billing_period,
        ingested_at=ingested_at,
        last_execution_at=execution_at,
        current_max_lag_days=freshness_current_lag,
        delayed_max_lag_days=freshness_delayed_lag,
    )
    allocation = compute_tag_coverage(rows, budgeted_projects=budgeted_ids)
    historical = compute_historical_comparison(
        rows,
        prev_rows,
        as_of,
        billing_period,
        prev_period,
        prev_cutoff,
        budgeted_projects=budgeted_ids,
    )
    account_breakdown = compute_account_breakdown(rows)
    mom_by_project = {p["project_id"]: p for p in historical["projects"]}

    statuses: list[ProjectStatus] = []
    alerts_sent = 0
    suppressed = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=_bounded_workers()) as pool:
        futures = {
            pool.submit(
                _run_with_retries,
                budget,
                aggregated.get(budget.project_id, {}),
                as_of,
                billing_period,
                container,
                run_id,
                inject_failure,
                max_retries,
                base_delay,
                freshness,
                mom_by_project.get(budget.project_id),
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

    unassigned_services: dict[str, float] = {}
    for proj_id, svc_map in aggregated.items():
        if proj_id not in budgeted_ids:
            for svc, amt in svc_map.items():
                unassigned_services[svc] = unassigned_services.get(svc, 0.0) + amt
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
        mom_comparison=mom_by_project.get(UNASSIGNED_PROJECT),
    )

    warnings = current_warnings
    project_dicts = [s.to_dict() for s in statuses]

    # Phase 4: Optional & fault-isolated cost intelligence (never breaks core budget checks)
    enable_intel_raw = event.get("enable_cost_intelligence")
    enable_intel = (
        bool(enable_intel_raw)
        if enable_intel_raw is not None
        else os.environ.get("ENABLE_COST_INTELLIGENCE", "true").lower() not in ("0", "false", "no")
    )
    anomalies_result: dict[str, Any] = {
        "enabled": False,
        "anomalies": [],
        "active_alerts": [],
        "summary": "Cost intelligence disabled.",
    }
    forecast_comparison: dict[str, Any] = {
        "baseline_model": "linear_run_rate",
        "deployed_model": "linear_run_rate",
        "improvement_justified": False,
        "selection_reason": "Using linear_run_rate baseline.",
        "models": {},
    }
    recommendations: list[dict[str, Any]] = []

    if enable_intel:
        intel_start = time.perf_counter()
        try:
            prior_anomaly_history = (
                container.summary_writer.read_anomaly_history()
                if hasattr(container.summary_writer, "read_anomaly_history")
                else []
            )
            anomalies_result = detect_anomalies(
                current_rows=rows,
                historical_rows=prev_full_rows,
                as_of=as_of,
                billing_period=billing_period,
                prior_history=prior_anomaly_history,
                min_baseline_days=int(event.get("anomaly_min_baseline_days", ANOMALY_MIN_BASELINE_DAYS)),
                z_threshold=float(event.get("anomaly_z_threshold", ANOMALY_Z_THRESHOLD)),
                min_pct_deviation=float(event.get("anomaly_min_pct_deviation", ANOMALY_MIN_PCT_DEVIATION)),
                min_dollar_delta=float(event.get("anomaly_min_dollar_delta", ANOMALY_MIN_DOLLAR_DELTA)),
                cooldown_days=int(event.get("anomaly_cooldown_days", ANOMALY_COOLDOWN_DAYS)),
            )
            if hasattr(container.summary_writer, "append_anomalies") and anomalies_result.get("anomalies"):
                container.summary_writer.append_anomalies(anomalies_result["anomalies"])

            forecast_comparison = evaluate_forecast_models(
                all_rows=list(prev_full_rows) + list(rows),
                as_of=as_of,
                current_billing_period=billing_period,
                min_backtest_points=int(event.get("forecast_min_backtest_points", FORECAST_MIN_BACKTEST_POINTS)),
            )
            rec_statuses = container.rule_store.get_recommendation_statuses()
            recommendations = generate_recommendations(
                billing_period=billing_period,
                projects=project_dicts,
                allocation=allocation,
                historical=historical,
                anomalies_result=anomalies_result,
                status_overrides=rec_statuses,
            )
        except Exception as exc:
            container.logger.log(
                run_id,
                "_intelligence",
                "cost_intelligence_failed",
                (time.perf_counter() - intel_start) * 1000.0,
                error=str(exc),
            )
            anomalies_result = {
                "enabled": False,
                "error": str(exc),
                "anomalies": [],
                "active_alerts": [],
                "summary": f"Cost intelligence skipped due to error: {exc}",
            }

    result = {
        "run_id": run_id,
        "as_of": as_of.isoformat(),
        "billing_period": billing_period,
        "projects": project_dicts,
        "unassigned": unassigned_status.to_dict(),
        "allocation": allocation,
        "freshness": freshness,
        "historical": historical,
        "account_breakdown": account_breakdown,
        "anomalies": anomalies_result,
        "forecast_comparison": forecast_comparison,
        "recommendations": recommendations,
        "warnings": warnings,
        "metrics": {
            "checked": len(budgets),
            "alerts_sent": alerts_sent,
            "suppressed": suppressed,
            "failed": failed,
            "unassigned_cost": round(unassigned_cost, 2),
            "total_spend": allocation["total_spend"],
            "tag_coverage_pct": allocation["tag_coverage_pct"],
            "anomalies_detected": len(anomalies_result.get("anomalies") or []),
            "recommendations_open": sum(1 for r in recommendations if r.get("status") == "OPEN"),
        },
    }

    if container.backend == "aws" and hasattr(container.summary_writer, "write_latest_status"):
        container.summary_writer.write_latest_status(result)
    elif container.backend != "aws":
        latest_path = base_dir / "outputs" / "latest_status.json"
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        latest_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    container.logger.log(
        run_id,
        "_run",
        "check_run_completed",
        (time.perf_counter() - run_start) * 1000.0,
        checked=len(budgets),
        alerts_sent=alerts_sent,
        suppressed=suppressed,
        failed=failed,
        unassigned_cost=round(unassigned_cost, 2),
        warnings_count=len(warnings),
    )
    return result


def _json_response(status_code: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, indent=2),
    }


def _invoke_check_for_api(as_of: str, base_dir: Path) -> dict[str, Any]:
    check_fn = os.environ.get("CHECK_FUNCTION_NAME")
    if check_fn:
        import boto3

        client = boto3.client("lambda")
        resp = client.invoke(
            FunctionName=check_fn,
            InvocationType="RequestResponse",
            Payload=json.dumps({"as_of": as_of, "period": "auto"}).encode("utf-8"),
        )
        raw_payload = resp["Payload"].read().decode("utf-8")
        if resp.get("FunctionError"):
            raise RuntimeError(f"CheckFunction failed: {raw_payload}")
        return json.loads(raw_payload)
    return check_handler({"as_of": as_of, "period": "auto", "base_dir": base_dir})


def _apply_live_rec_statuses(data: dict[str, Any], rule_store: Any) -> dict[str, Any]:
    """Overlay latest persisted recommendation statuses onto a status payload."""
    recs = data.get("recommendations")
    if not recs:
        return data
    overrides = rule_store.get_recommendation_statuses()
    for rec in recs:
        ov = overrides.get(rec.get("recommendation_id"))
        if ov:
            rec["status"] = ov.get("status", rec.get("status", "OPEN"))
            rec["status_updated_by"] = ov.get("updated_by")
            rec["status_updated_at"] = ov.get("updated_at")
            rec["status_note"] = ov.get("note")
    return data


def api_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """API Gateway HTTP API v2 handler enforcing Cognito group RBAC across all routes."""
    http_ctx = (event.get("requestContext") or {}).get("http") or {}
    method = str(event.get("method") or http_ctx.get("method") or "GET").upper()
    raw_path = str(event.get("rawPath") or event.get("path") or http_ctx.get("path") or "/api/budgets")
    if raw_path == "/api/health" and method == "GET":
        return _json_response(200, {"status": "ok"})

    backend = os.environ.get("BURNWATCH_BACKEND", "local").lower()
    require_write = method in ("PUT", "POST")
    actor, status_code, err_msg = _authorize_api_request(event, backend, require_write)
    if actor is None:
        return _json_response(status_code, {"error": err_msg})

    base_dir = Path(event.get("base_dir") or get_project_root())
    container = build_api_container(base_dir, backend=backend)

    path_params = event.get("pathParameters") or {}
    query_params = event.get("queryStringParameters") or {}

    if method == "GET" and raw_path == "/api/projects":
        if container.backend == "aws" and hasattr(container.summary_writer, "read_latest_status"):
            data = container.summary_writer.read_latest_status()
            if data is None:
                today_iso = datetime.now(timezone.utc).date().isoformat()
                data = _invoke_check_for_api(today_iso, base_dir)
            return _json_response(200, _apply_live_rec_statuses(data, container.rule_store))
        latest_path = base_dir / "outputs" / "latest_status.json"
        if latest_path.exists():
            data = json.loads(latest_path.read_text(encoding="utf-8"))
            return _json_response(200, _apply_live_rec_statuses(data, container.rule_store))
        return _json_response(200, check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": base_dir}))

    if method == "GET" and raw_path == "/api/anomalies":
        history = (
            container.summary_writer.read_anomaly_history()
            if hasattr(container.summary_writer, "read_anomaly_history")
            else []
        )
        latest = None
        if container.backend == "aws" and hasattr(container.summary_writer, "read_latest_status"):
            latest = container.summary_writer.read_latest_status()
        elif (base_dir / "outputs" / "latest_status.json").exists():
            latest = json.loads((base_dir / "outputs" / "latest_status.json").read_text(encoding="utf-8"))
        current = (latest or {}).get("anomalies", {"enabled": True, "anomalies": []})
        return _json_response(200, {"current": current, "history": history})

    if method == "GET" and raw_path == "/api/recommendations":
        latest = None
        if container.backend == "aws" and hasattr(container.summary_writer, "read_latest_status"):
            latest = container.summary_writer.read_latest_status()
        elif (base_dir / "outputs" / "latest_status.json").exists():
            latest = json.loads((base_dir / "outputs" / "latest_status.json").read_text(encoding="utf-8"))
        if latest is None:
            return _json_response(200, {"recommendations": []})
        _apply_live_rec_statuses(latest, container.rule_store)
        return _json_response(200, {"recommendations": latest.get("recommendations", [])})

    if method == "PUT" and raw_path.startswith("/api/recommendations/"):
        rec_id = path_params.get("id") or raw_path.removeprefix("/api/recommendations/")
        if not rec_id:
            return _json_response(400, {"error": "recommendation_id is required"})
        raw_body = event.get("body")
        try:
            body = json.loads(raw_body) if isinstance(raw_body, str) else dict(raw_body or {})
        except json.JSONDecodeError:
            return _json_response(400, {"error": "Invalid JSON body"})
        try:
            updated_rec = container.rule_store.update_recommendation_status(
                str(rec_id),
                str(body.get("status", "")),
                actor,
                str(body.get("note", "")),
            )
            return _json_response(200, updated_rec)
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

    if method == "GET" and raw_path == "/api/alerts":
        if container.backend == "aws" and hasattr(container.summary_writer, "list_summaries"):
            return _json_response(200, {"alerts": container.summary_writer.list_summaries()})
        from burnwatch.adapters.local.notifier_outbox import OutboxNotifier

        return _json_response(200, {"alerts": OutboxNotifier(base_dir / "outputs" / "outbox").list_alerts()})

    if method == "GET" and raw_path.startswith("/api/summaries/"):
        summary_id = path_params.get("id") or raw_path.removeprefix("/api/summaries/")
        summary = container.summary_writer.read(str(summary_id))
        if summary is None:
            return _json_response(404, {"error": f"Summary not found: {summary_id}"})
        return _json_response(200, summary)

    if method == "GET" and raw_path == "/api/budgets":
        return _json_response(
            200,
            {
                "budgets": [b.to_dict() for b in container.rule_store.list_budgets()],
                "history": container.rule_store.get_history(),
            },
        )

    if method == "PUT" and raw_path.startswith("/api/budgets"):
        project_id = event.get("project_id") or path_params.get("project")
        if not project_id and raw_path.startswith("/api/budgets/"):
            project_id = raw_path.removeprefix("/api/budgets/")
        if not project_id:
            return _json_response(400, {"error": "project_id is required"})
        raw_body = event.get("body")
        try:
            body = json.loads(raw_body) if isinstance(raw_body, str) else dict(raw_body or {})
        except json.JSONDecodeError:
            return _json_response(400, {"error": "Invalid JSON body"})
        try:
            updated = container.rule_store.update_budget(str(project_id), body, actor)
            return _json_response(200, updated.to_dict())
        except KeyError as exc:
            return _json_response(404, {"error": str(exc)})
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

    if method == "POST" and raw_path == "/api/run-check":
        as_of = str(query_params.get("as_of") or datetime.now(timezone.utc).date().isoformat())
        try:
            date.fromisoformat(as_of)
            result = _invoke_check_for_api(as_of, base_dir)
            return _json_response(200, result)
        except ValueError as exc:
            return _json_response(400, {"error": str(exc)})

    return _json_response(404, {"error": f"Not found: {method} {raw_path}"})


def config_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Lambda-style handler for reading and updating project budgets (backward-compatible)."""
    backend = os.environ.get("BURNWATCH_BACKEND", "local").lower()
    http_ctx = (event.get("requestContext") or {}).get("http") or {}
    method = str(event.get("method") or http_ctx.get("method") or "GET").upper()
    require_write = method in ("PUT", "POST")
    actor, status_code, err_msg = _authorize_api_request(event, backend, require_write)
    if actor is None:
        return {"statusCode": status_code, "body": {"error": err_msg}}

    base_dir = Path(event.get("base_dir") or get_project_root())
    container = build_api_container(base_dir, backend=backend)

    path_params = event.get("pathParameters") or {}
    project_id = event.get("project_id") or path_params.get("project")
    raw_body = event.get("body")
    body = json.loads(raw_body) if isinstance(raw_body, str) else dict(raw_body or {})

    if method == "GET":
        return {
            "statusCode": 200,
            "body": {
                "budgets": [b.to_dict() for b in container.rule_store.list_budgets()],
                "history": container.rule_store.get_history(),
            },
        }

    if method == "POST":
        try:
            created = container.rule_store.create_budget(body, actor)
            return {"statusCode": 201, "body": created.to_dict()}
        except FileExistsError as exc:
            return {"statusCode": 409, "body": {"error": str(exc)}}
        except ValueError as exc:
            return {"statusCode": 400, "body": {"error": str(exc)}}

    if method == "PUT":
        if not project_id:
            return {"statusCode": 400, "body": {"error": "project_id is required"}}
        try:
            updated = container.rule_store.update_budget(str(project_id), body, actor)
            return {"statusCode": 200, "body": updated.to_dict()}
        except KeyError as exc:
            return {"statusCode": 404, "body": {"error": str(exc)}}
        except ValueError as exc:
            return {"statusCode": 400, "body": {"error": str(exc)}}

    return {"statusCode": 405, "body": {"error": f"Unsupported method: {method}"}}
