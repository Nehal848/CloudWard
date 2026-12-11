"""Integration tests for the BurnWatch pipeline and Section 6 demo scenarios."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from burnwatch.config import get_project_root
from burnwatch.handlers import check_handler


def _setup_workspace(tmp_path: Path) -> Path:
    root = get_project_root()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "data" / "usage_sample.csv", data_dir / "usage_sample.csv")
    shutil.copy2(root / "data" / "budgets.json", data_dir / "budgets.json")
    return tmp_path


def test_section6_demo_sequence(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)

    # 1. Nov 18: initial run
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

    # 2. Re-run Nov 18 -> 0 new alerts, 3 suppressed
    res18_rerun = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": ws})
    assert res18_rerun["metrics"]["alerts_sent"] == 0
    assert res18_rerun["metrics"]["suppressed"] == 3

    # 3. Nov 19 -> lab-ml sends nothing (same tier & #1 driver)
    res19 = check_handler({"as_of": "2026-11-19", "period": "auto", "base_dir": ws})
    assert res19["metrics"]["alerts_sent"] == 0

    # 4. Nov 21 -> research-hpc #1 driver switches from EC2 to Data Transfer (tier stays WATCH)
    res21 = check_handler({"as_of": "2026-11-21", "period": "auto", "base_dir": ws})
    by_id_21 = {p["project_id"]: p for p in res21["projects"]}
    assert by_id_21["research-hpc"]["effective_tier"] == "WATCH"
    assert by_id_21["research-hpc"]["top_drivers"][0]["service"] == "Data Transfer"
    assert res21["metrics"]["alerts_sent"] == 1

    # 5. Nov 22 -> lab-ml actual spend crosses 100% -> CRIT, 1 new alert
    res22 = check_handler({"as_of": "2026-11-22", "period": "auto", "base_dir": ws})
    by_id_22 = {p["project_id"]: p for p in res22["projects"]}
    assert by_id_22["lab-ml"]["effective_tier"] == "CRIT"
    assert res22["metrics"]["alerts_sent"] == 1


def test_retry_and_dlq_on_injected_failure(tmp_path: Path) -> None:
    ws = _setup_workspace(tmp_path)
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
    assert res["metrics"]["alerts_sent"] == 2  # research-hpc and student-api still succeed
    dlq_files = list((ws / "dlq").glob("*.json"))
    assert len(dlq_files) == 1
