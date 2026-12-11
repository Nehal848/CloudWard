"""Unit tests for local rule store, state store, notifier, summary, DLQ, and logger."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from burnwatch.adapters.local.dlq_files import FileFailureQueue
from burnwatch.adapters.local.notifier_outbox import OutboxNotifier
from burnwatch.adapters.local.rules_json import JsonRuleStore
from burnwatch.adapters.local.state_json import JsonStateStore
from burnwatch.adapters.local.summary_files import FileSummaryWriter
from burnwatch.models import Alert, Budget
from burnwatch.observability.logger import JsonLinesLogger


def test_rule_store_validation_and_history(tmp_path: Path) -> None:
    budgets_file = tmp_path / "budgets.json"
    budgets_file.write_text(
        json.dumps(
            {
                "budgets": [
                    Budget("lab-ml", 500.0, "Maya Lin", "maya.lin@example.edu", True).to_dict()
                ],
                "history": [],
            }
        ),
        encoding="utf-8",
    )
    store = JsonRuleStore(budgets_file)

    with pytest.raises(ValueError, match="positive"):
        store.update_budget("lab-ml", {"monthly_budget": -10}, "finops-admin")
    with pytest.raises(ValueError, match="ascending"):
        store.update_budget("lab-ml", {"thresholds": [80, 50, 100]}, "finops-admin")
    with pytest.raises(ValueError, match="email"):
        store.update_budget("lab-ml", {"owner_email": "not-an-email"}, "finops-admin")

    updated = store.update_budget("lab-ml", {"monthly_budget": 600.0}, "finops-admin")
    assert updated.monthly_budget == 600.0
    history = store.get_history()
    assert len(history) == 1
    assert history[0]["who"] == "finops-admin"
    assert history[0]["old"]["monthly_budget"] == 500.0
    assert history[0]["new"]["monthly_budget"] == 600.0


def test_state_store_conditional_put(tmp_path: Path) -> None:
    store = JsonStateStore(tmp_path / "state.json")
    assert store.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18T00:00:00Z"})
    assert not store.put_if_absent("fp-1", {"project_id": "lab-ml", "created_at": "2026-11-18T00:01:00Z"})
    assert store.exists("fp-1")
    assert store.get_last_alert_at("lab-ml") == "2026-11-18T00:00:00Z"


def test_state_store_lifecycle_and_partial_retry(tmp_path: Path) -> None:
    store = JsonStateStore(tmp_path / "state.json")
    ctx = {"spend": 280.0, "top_drivers": [{"service": "EC2", "amount": 280.0, "share_pct": 100.0}]}

    # Claim WATCH (severity 1) -> PENDING
    c1 = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "WATCH", 1, "a1", "2026-11-18T10:00:00+00:00", ctx
    )
    assert c1["action"] == "send"
    assert c1["skip_channels"] == set()
    assert c1["state"]["status"] == "PENDING"

    # Concurrent worker while lease active -> suppressed (in_flight)
    c_concurrent = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "WATCH", 1, "a1b", "2026-11-18T10:00:10+00:00", ctx
    )
    assert c_concurrent["action"] == "suppress"
    assert c_concurrent["reason"] == "in_flight"

    # Partial failure: email delivered, sms failed -> stays PENDING and retryable
    failed = store.mark_notification_failed(
        "breach-1", "SNS timeout", "2026-11-18T10:00:15+00:00", delivered_channels={"email"}
    )
    assert failed["status"] == "PENDING"
    assert failed["email_sent"] is True
    assert failed["sms_sent"] is False

    # Retry preserves alert_id and skips email
    c_retry = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "WATCH", 1, "a1-new", "2026-11-18T10:00:20+00:00", ctx
    )
    assert c_retry["action"] == "send"
    assert c_retry["alert_id"] == "a1"
    assert c_retry["skip_channels"] == {"email"}

    # Complete delivery -> SENT
    sent = store.mark_notification_sent(
        "breach-1", "a1", "WATCH", 1, "2026-11-18T10:00:25+00:00", ctx
    )
    assert sent["status"] == "SENT"
    assert sent["highest_sent_severity"] == 1
    assert store.get_last_alert_at("lab-ml") == "2026-11-18T10:00:25+00:00"

    # Same or lower severity suppressed
    c_same = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "WATCH", 1, "a2", "2026-11-18T11:00:00+00:00", ctx
    )
    assert c_same["action"] == "suppress"

    # Escalation to FORECAST_CRIT (3) and then CRIT (4) both send
    c_fc = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "FORECAST_CRIT", 3, "a3", "2026-11-19T10:00:00+00:00", ctx
    )
    assert c_fc["action"] == "send"
    store.mark_notification_sent("breach-1", "a3", "FORECAST_CRIT", 3, "2026-11-19T10:00:05+00:00", ctx)

    c_crit = store.begin_notification(
        "breach-1", "lab-ml", "2026-11", "CRIT", 4, "a4", "2026-11-22T10:00:00+00:00", ctx
    )
    assert c_crit["action"] == "send"


def test_notifier_summary_dlq_and_logger(tmp_path: Path, sample_alert: Alert) -> None:
    outbox = OutboxNotifier(tmp_path / "outbox")
    files = outbox.send(sample_alert)
    assert len(files) == 2
    assert any(p.name.endswith(".sms.txt") for p in files)
    assert len(outbox.list_alerts()) == 1

    writer = FileSummaryWriter(tmp_path / "summaries")
    j_path, m_path = writer.write(sample_alert, "linear_run_rate")
    assert j_path.exists() and m_path.exists()
    loaded = writer.read("2026-11-18_lab-ml_FORECAST_CRIT")
    assert loaded is not None
    assert loaded["trigger"] == "forecast"

    dlq = FileFailureQueue(tmp_path / "dlq")
    dlq_path = dlq.push({"project_id": "lab-ml"}, "boom")
    assert dlq_path.exists()

    logger = JsonLinesLogger(tmp_path / "logs" / "burnwatch.jsonl")
    logger.log("run-1", "lab-ml", "alert_sent", 12.5)
    lines = (tmp_path / "logs" / "burnwatch.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event"] == "alert_sent"
