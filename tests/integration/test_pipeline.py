"""Integration tests for the CloudWard pipeline, lifecycle, and edge cases."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from burnwatch.adapters.local.notifier_outbox import OutboxNotifier
from burnwatch.adapters.local.rules_json import JsonRuleStore
from burnwatch.app.handlers import check_handler
from burnwatch.bootstrap import Container, build_container
from burnwatch.ports import NotificationDeliveryError, Notifier


def test_section6_demo_sequence(sample_workspace: Path) -> None:
    ws = sample_workspace

    res18 = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": ws})
    by_id = {p["project_id"]: p for p in res18["projects"]}

    lab = by_id["lab-ml"]
    assert lab["spend"] == pytest.approx(412.0)
    assert round(lab["pct_used"]) == 82
    assert round(lab["forecast_spend"]) == 687
    assert round(lab["forecast_pct"]) == 137
    assert lab["effective_tier"] == "FORECAST_CRIT"
    assert lab["display_tier"] == "CRIT (forecast)"
    assert [(d["service"], round(d["amount"])) for d in lab["top_drivers"]] == [
        ("EC2", 236),
        ("RDS", 98),
        ("S3", 41),
        ("Other", 37),
    ]

    assert by_id["club-web"]["effective_tier"] == "OK"
    assert by_id["research-hpc"]["effective_tier"] == "WATCH"
    assert by_id["research-hpc"]["forecast_pct"] < 100.0
    assert by_id["research-hpc"]["top_drivers"][0]["service"] == "EC2"
    assert by_id["student-api"]["effective_tier"] == "CRIT"
    assert round(by_id["student-api"]["pct_used"]) == 107
    assert res18["unassigned"]["spend"] == pytest.approx(48.0)
    assert res18["metrics"]["alerts_sent"] == 3

    res18_rerun = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": ws})
    assert res18_rerun["metrics"]["alerts_sent"] == 0
    assert res18_rerun["metrics"]["suppressed"] == 3

    res19 = check_handler({"as_of": "2026-11-19", "period": "auto", "base_dir": ws})
    assert res19["metrics"]["alerts_sent"] == 0

    # Driver shift without severity escalation: NO new alert, but breach summary updates
    res21 = check_handler({"as_of": "2026-11-21", "period": "auto", "base_dir": ws})
    by_id_21 = {p["project_id"]: p for p in res21["projects"]}
    assert by_id_21["research-hpc"]["effective_tier"] == "WATCH"
    assert by_id_21["research-hpc"]["top_drivers"][0]["service"] == "Data Transfer"
    assert res21["metrics"]["alerts_sent"] == 0
    hpc_summary_files = list((ws / "outputs" / "summaries").glob("*research-hpc*.json"))
    assert len(hpc_summary_files) == 1
    hpc_summary = json.loads(hpc_summary_files[0].read_text(encoding="utf-8"))
    assert hpc_summary["top_drivers"][0]["service"] == "Data Transfer"

    # Severity escalation FORECAST_CRIT -> CRIT fires a new alert
    res22 = check_handler({"as_of": "2026-11-22", "period": "auto", "base_dir": ws})
    by_id_22 = {p["project_id"]: p for p in res22["projects"]}
    assert by_id_22["lab-ml"]["effective_tier"] == "CRIT"
    assert res22["metrics"]["alerts_sent"] == 1


def test_retry_and_dlq_on_injected_failure(sample_workspace: Path) -> None:
    ws = sample_workspace
    res = check_handler(
        {
            "as_of": "2026-11-18",
            "period": "auto",
            "inject_failure": "lab-ml",
            "retry_base_delay": 0.0,
            "base_dir": ws,
        }
    )
    assert res["metrics"]["checked"] == 4
    assert res["metrics"]["failed"] == 1
    assert res["metrics"]["alerts_sent"] == 2
    dlq_files = list((ws / "outputs" / "dlq").glob("*.json"))
    assert len(dlq_files) == 1


def test_parallel_runs_no_duplicate_alerts(sample_workspace: Path) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(check_handler, {"as_of": "2026-11-18", "period": "auto", "base_dir": sample_workspace})
        f2 = pool.submit(check_handler, {"as_of": "2026-11-18", "period": "auto", "base_dir": sample_workspace})
        r1, r2 = f1.result(), f2.result()
    assert r1["metrics"]["alerts_sent"] + r2["metrics"]["alerts_sent"] == 3
    alerts = json.loads((sample_workspace / "outputs" / "outbox" / "alerts.json").read_text(encoding="utf-8"))
    assert len(alerts) == 3


def test_unbudgeted_tagged_project_folds_into_unassigned(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,EC2,75.00,rogue-proj\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "budgets.json").write_text(
        json.dumps({"budgets": [{"project_id": "zero-proj", "monthly_budget": 100, "owner_name": "A", "owner_email": "a@b.com"}], "history": []}),
        encoding="utf-8",
    )
    res = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    assert res["projects"][0]["spend"] == 0.0
    assert res["projects"][0]["effective_tier"] == "OK"
    assert res["unassigned"]["spend"] == pytest.approx(75.0)


def test_notification_failure_is_retryable_and_recovers(sample_workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = sample_workspace
    base_container = build_container(ws)

    class _FlakyNotifier(Notifier):
        def __init__(self, inner: OutboxNotifier) -> None:
            self.inner = inner
            self.fail_lab_attempts = 3

        def send(self, alert: Any, skip_channels: set[str] | None = None) -> list[Any]:
            if alert.project_id == "lab-ml" and self.fail_lab_attempts > 0:
                self.fail_lab_attempts -= 1
                raise NotificationDeliveryError("SES transient error", delivered_channels=set())
            return self.inner.send(alert, skip_channels=skip_channels)

    flaky = _FlakyNotifier(base_container.notifier)  # type: ignore[arg-type]

    def _patched_container(base_dir: Path, backend: str | None = None) -> Container:
        c = build_container(base_dir, backend)
        c.notifier = flaky
        return c

    monkeypatch.setattr("burnwatch.app.handlers.build_container", _patched_container)

    # First run exhausts 3 retries for lab-ml -> DLQ, state stays PENDING with last_error
    res1 = check_handler({"as_of": "2026-11-18", "retry_base_delay": 0.0, "base_dir": ws})
    assert res1["metrics"]["failed"] == 1
    assert res1["metrics"]["alerts_sent"] == 2

    # Second run recovers PENDING lab-ml notification and delivers it once
    res2 = check_handler({"as_of": "2026-11-18", "retry_base_delay": 0.0, "base_dir": ws})
    assert res2["metrics"]["failed"] == 0
    assert res2["metrics"]["alerts_sent"] == 1
    assert res2["metrics"]["suppressed"] == 2

    alerts = json.loads((ws / "outputs" / "outbox" / "alerts.json").read_text(encoding="utf-8"))
    assert len(alerts) == 3


def test_partial_notification_failure_no_duplicate_email(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,EC2,450.00,lab-ml\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "budgets.json").write_text(
        json.dumps({
            "budgets": [{
                "project_id": "lab-ml",
                "monthly_budget": 500.0,
                "owner_name": "Maya",
                "owner_email": "maya@example.edu",
                "sms_enabled": True,
            }],
            "history": [],
        }),
        encoding="utf-8",
    )

    email_calls = 0
    sms_calls = 0

    class _PartialNotifier(Notifier):
        def __init__(self, inner: OutboxNotifier) -> None:
            self.inner = inner

        def send(self, alert: Any, skip_channels: set[str] | None = None) -> list[Any]:
            nonlocal email_calls, sms_calls
            skip = set(skip_channels or ())
            if "email" not in skip:
                email_calls += 1
            if "sms" not in skip:
                sms_calls += 1
                if sms_calls == 1:
                    # Email succeeded, SMS failed on first attempt!
                    raise NotificationDeliveryError("SNS failed", delivered_channels={"email"})
            return self.inner.send(alert, skip_channels=skip_channels)

    def _patched_container(base_dir: Path, backend: str | None = None) -> Container:
        c = build_container(base_dir, backend)
        c.notifier = _PartialNotifier(c.notifier)  # type: ignore[arg-type]
        return c

    monkeypatch.setattr("burnwatch.app.handlers.build_container", _patched_container)

    res = check_handler({"as_of": "2026-11-18", "retry_base_delay": 0.0, "base_dir": tmp_path})
    assert res["metrics"]["alerts_sent"] == 1
    assert email_calls == 1  # Email was NOT duplicated on retry
    assert sms_calls == 2    # SMS was retried and succeeded on attempt 2

    # Subsequent execution is suppressed
    res_again = check_handler({"as_of": "2026-11-18", "retry_base_delay": 0.0, "base_dir": tmp_path})
    assert res_again["metrics"]["alerts_sent"] == 0
    assert email_calls == 1
    assert sms_calls == 2


def test_budget_reduction_triggers_escalation_and_zero_budget_breach(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,EC2,120.00,club-web\n"
        "2026-11-01,2026-11-18,S3,15.00,zero-proj\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "budgets.json").write_text(
        json.dumps({
            "budgets": [
                {
                    "project_id": "club-web",
                    "monthly_budget": 400.0,
                    "owner_name": "Devon",
                    "owner_email": "devon@example.edu",
                    "thresholds": [50.0, 80.0, 100.0],
                },
                {
                    "project_id": "zero-proj",
                    "monthly_budget": 0.0,
                    "owner_name": "Zero",
                    "owner_email": "zero@example.edu",
                },
            ],
            "history": [],
        }),
        encoding="utf-8",
    )

    res1 = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    by_id1 = {p["project_id"]: p for p in res1["projects"]}
    assert by_id1["club-web"]["effective_tier"] == "OK"
    assert by_id1["zero-proj"]["effective_tier"] == "CRIT"
    assert res1["metrics"]["alerts_sent"] == 1

    # Reduce club-web budget mid-period from 400 to 100 -> spend $120 becomes 120% CRIT
    store = JsonRuleStore(tmp_path / "data" / "budgets.json")
    store.update_budget("club-web", {"monthly_budget": 100.0}, "finops-admin")

    res2 = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    by_id2 = {p["project_id"]: p for p in res2["projects"]}
    assert by_id2["club-web"]["effective_tier"] == "CRIT"
    assert res2["metrics"]["alerts_sent"] == 1


def test_invalid_budget_isolated_to_dlq(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,EC2,60.00,bad-proj\n"
        "2026-11-01,2026-11-18,EC2,60.00,good-proj\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "budgets.json").write_text(
        json.dumps({
            "budgets": [
                {
                    "project_id": "bad-proj",
                    "monthly_budget": -50.0,
                    "owner_name": "Bad",
                    "owner_email": "bad@example.edu",
                },
                {
                    "project_id": "good-proj",
                    "monthly_budget": 100.0,
                    "owner_name": "Good",
                    "owner_email": "good@example.edu",
                    "thresholds": [40.0, 60.0, 90.0],
                },
            ],
            "history": [],
        }),
        encoding="utf-8",
    )

    res = check_handler({"as_of": "2026-11-18", "retry_base_delay": 0.0, "base_dir": tmp_path})
    assert res["metrics"]["failed"] == 1
    assert res["metrics"]["alerts_sent"] == 1
    assert res["projects"][0]["project_id"] == "good-proj"
    assert res["projects"][0]["actual_tier"] == "WARN"
    dlq_files = list((tmp_path / "outputs" / "dlq").glob("*.json"))
    assert len(dlq_files) == 1


def test_phase3_finops_pipeline_parity_multi_account_and_mom(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,"
        "line_item_unblended_cost,resource_tags_user_project,line_item_usage_account_id\n"
        "2026-10-01,2026-10-18,EC2,100.00,lab-ml,111111111111\n"
        "2026-11-01,2026-11-18,EC2,150.00,lab-ml,111111111111\n"
        "2026-11-01,2026-11-18,S3,50.00,lab-ml,222222222222\n"
        "2026-11-01,2026-11-18,NAT Gateway,25.00,,222222222222\n",
        encoding="utf-8",
    )
    (tmp_path / "data" / "budgets.json").write_text(
        json.dumps({
            "budgets": [{
                "project_id": "lab-ml",
                "monthly_budget": 200.0,
                "owner_name": "Maya",
                "owner_email": "maya@example.edu",
            }],
            "history": [],
        }),
        encoding="utf-8",
    )

    res = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    assert res["allocation"]["total_spend"] == pytest.approx(225.0)
    assert res["allocation"]["tagged_spend"] == pytest.approx(200.0)
    assert res["allocation"]["unassigned_spend"] == pytest.approx(25.0)
    assert res["allocation"]["tag_coverage_pct"] == pytest.approx(88.89)

    assert res["freshness"]["status"] == "CURRENT"
    assert res["freshness"]["latest_usage_date"] == "2026-11-18"
    assert res["freshness"]["is_provisional"] is True

    assert res["historical"]["previous_spend"] == pytest.approx(100.0)
    assert res["historical"]["current_spend"] == pytest.approx(225.0)
    assert res["historical"]["mom_change_pct"] == pytest.approx(125.0)

    assert res["account_breakdown"]["available"] is True
    accts = {a["account_id"]: a for a in res["account_breakdown"]["accounts"]}
    assert accts["111111111111"]["total_spend"] == pytest.approx(150.0)
    assert accts["222222222222"]["total_spend"] == pytest.approx(75.0)
    assert accts["222222222222"]["unassigned_spend"] == pytest.approx(25.0)

    # Breach summary includes freshness info
    summaries = list((tmp_path / "outputs" / "summaries").glob("*.json"))
    assert len(summaries) == 1
    summary_data = json.loads(summaries[0].read_text(encoding="utf-8"))
    assert summary_data["freshness"]["status"] == "CURRENT"

    # Forecast details populated on project status
    proj = res["projects"][0]
    assert proj["forecast_details"]["methodology"] == "linear_run_rate"
    assert proj["forecast_details"]["data_quality"] == "PROVISIONAL"  # 1 active day < 7
    assert proj["forecast_details"]["historical_mtd_delta_pct"] == pytest.approx(100.0)


def test_phase4_intelligence_failure_isolated_from_core_pipeline(
    sample_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("Synthetic intelligence error")

    monkeypatch.setattr("burnwatch.app.handlers.detect_anomalies", _boom)
    res = check_handler({"as_of": "2026-11-18", "base_dir": sample_workspace})
    # Core budget alerts & metrics still succeed cleanly despite intelligence failure
    assert res["metrics"]["failed"] == 0
    assert res["metrics"]["alerts_sent"] == 3
    assert res["anomalies"]["enabled"] is False
    assert "Synthetic intelligence error" in res["anomalies"]["error"]
