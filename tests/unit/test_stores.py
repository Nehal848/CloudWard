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
