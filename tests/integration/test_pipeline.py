"""Integration tests for the BurnWatch pipeline and Section 6 demo scenarios."""

from __future__ import annotations

from pathlib import Path

import pytest

from burnwatch.app.handlers import check_handler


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

    res21 = check_handler({"as_of": "2026-11-21", "period": "auto", "base_dir": ws})
    by_id_21 = {p["project_id"]: p for p in res21["projects"]}
    assert by_id_21["research-hpc"]["effective_tier"] == "WATCH"
    assert by_id_21["research-hpc"]["top_drivers"][0]["service"] == "Data Transfer"
    assert res21["metrics"]["alerts_sent"] == 1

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
