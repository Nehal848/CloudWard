"""Pytest suite for the Cost Watch Phase 3 Core Check Engine evaluator."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parent.parent / "lambdas" / "check_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from evaluator import evaluate_project


def test_lab_ml_day18_breach_and_forecast_escalation() -> None:
    res = evaluate_project(
        project="lab-ml",
        service_spend={"EC2": 236.0, "RDS": 98.0, "S3": 41.0, "Other": 37.0},
        budget=500.0,
        day_of_month=18,
        days_in_month=30,
        period="2026-11",
    )

    assert res.total_spend == pytest.approx(412.0)
    assert res.pct_used == pytest.approx(82.4)
    assert res.base_tier == "WARN"
    assert res.forecast_spend == pytest.approx(686.67, rel=1e-3)
    assert res.forecast_pct == pytest.approx(137.33, rel=1e-2)
    assert res.tier == "CRIT"
    assert res.escalated_by_forecast is True
    assert [d["service"] for d in res.top_drivers] == ["EC2", "RDS", "S3"]
    assert res.top_driver_name == "EC2"

    expected_fp = hashlib.sha256(b"lab-ml|2026-11|CRIT|EC2").hexdigest()
    assert res.fingerprint == expected_fp


def test_day19_same_driver_same_fingerprint_and_rds_switch_new_fingerprint() -> None:
    day18 = evaluate_project(
        project="lab-ml",
        service_spend={"EC2": 236.0, "RDS": 98.0, "S3": 41.0, "Other": 37.0},
        budget=500.0,
        day_of_month=18,
        days_in_month=30,
        period="2026-11",
    )
    day19 = evaluate_project(
        project="lab-ml",
        service_spend={"EC2": 248.0, "RDS": 103.0, "S3": 44.0, "Other": 37.0},
        budget=500.0,
        day_of_month=19,
        days_in_month=30,
        period="2026-11",
    )
    assert day19.tier == "CRIT"
    assert day19.top_driver_name == "EC2"
    assert day19.fingerprint == day18.fingerprint

    day20_rds = evaluate_project(
        project="lab-ml",
        service_spend={"EC2": 172.0, "RDS": 248.0, "S3": 38.0, "Other": 37.0},
        budget=500.0,
        day_of_month=20,
        days_in_month=30,
        period="2026-11",
    )
    assert day20_rds.tier == "CRIT"
    assert day20_rds.top_driver_name == "RDS"
    assert day20_rds.fingerprint != day18.fingerprint
