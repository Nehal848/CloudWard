"""Devil's-advocate audit regression tests for Phase 4 (Tasks A-E)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from burnwatch.adapters.aws.dynamodb_rules import DynamoRuleStore
from burnwatch.adapters.aws.s3_summary import S3SummaryWriter
from burnwatch.adapters.local.rules_json import JsonRuleStore
from burnwatch.app.handlers import check_handler
from burnwatch.core.anomaly import detect_anomalies
from burnwatch.core.forecast_eval import evaluate_forecast_models
from burnwatch.core.recommendations import generate_recommendations
from burnwatch.models import Budget, UsageRow


# ---------------------------------------------------------------------------
# Task A — Anomaly Detection Edge Cases
# ---------------------------------------------------------------------------


def test_anomaly_zero_baseline_constant_baseline_and_single_outlier() -> None:
    # 1. All-zero historical baseline followed by positive spike
    zero_rows = [
        UsageRow("2026-11", date(2026, 11, d), "EC2", 0.0, "lab-ml") for d in range(1, 11)
    ] + [UsageRow("2026-11", date(2026, 11, 11), "EC2", 50.0, "lab-ml")]
    r_zero = detect_anomalies(zero_rows, [], date(2026, 11, 11), "2026-11")
    assert len(r_zero["anomalies"]) == 2  # project + service
    assert r_zero["anomalies"][0]["baseline_median"] == 0.0

    # 2. Constant positive baseline followed by spike
    const_rows = [
        UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0, "lab-ml") for d in range(1, 11)
    ] + [UsageRow("2026-11", date(2026, 11, 11), "EC2", 40.0, "lab-ml")]
    r_const = detect_anomalies(const_rows, [], date(2026, 11, 11), "2026-11")
    assert len(r_const["anomalies"]) == 2
    assert r_const["anomalies"][0]["severity"] == "HIGH"

    # 3. Single extreme historical outlier ($500 on day 4) must NOT mask a $50 spike on day 11
    outlier_rows = [
        UsageRow("2026-11", date(2026, 11, d), "EC2", 500.0 if d == 4 else 10.0, "lab-ml")
        for d in range(1, 11)
    ] + [UsageRow("2026-11", date(2026, 11, 11), "EC2", 50.0, "lab-ml")]
    r_out = detect_anomalies(outlier_rows, [], date(2026, 11, 11), "2026-11")
    assert len(r_out["anomalies"]) == 2


def test_anomaly_negative_credits_multiple_rows_same_day_and_escalation_in_cooldown() -> None:
    # 4. Negative credits in baseline must NOT pull baseline down or create false spike on day 11
    # 8. Multiple rows on same entity+date are aggregated before baseline calculation
    rows = []
    for d in range(1, 11):
        rows.append(UsageRow("2026-11", date(2026, 11, d), "EC2", 5.0, "lab-ml"))
        rows.append(UsageRow("2026-11", date(2026, 11, d), "EC2", 5.0, "lab-ml"))
    rows.append(UsageRow("2026-11", date(2026, 11, 5), "EC2", -300.0, "lab-ml", line_item_type="Credit"))
    rows.append(UsageRow("2026-11", date(2026, 11, 11), "EC2", 10.0, "lab-ml"))
    # Include a future row on Nov 20 to verify zero future leakage into Nov 11 evaluation
    rows.append(UsageRow("2026-11", date(2026, 11, 20), "EC2", 999.0, "lab-ml"))
    r_clean = detect_anomalies(rows, [], date(2026, 11, 11), "2026-11")
    assert r_clean["anomalies"] == []

    # 6 & 7. Consecutive anomalies & severity escalation (MEDIUM -> HIGH) overrides cooldown
    med_rows = [UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0, "lab-ml") for d in range(1, 11)]
    med_rows.append(UsageRow("2026-11", date(2026, 11, 11), "EC2", 22.0, "lab-ml"))  # +120% -> MEDIUM
    r_med = detect_anomalies(med_rows, [], date(2026, 11, 11), "2026-11")
    assert len(r_med["active_alerts"]) == 2
    assert r_med["active_alerts"][0]["severity"] == "MEDIUM"

    # Next day (Nov 12): another MEDIUM (+130%) -> suppressed by 7d cooldown
    med2_rows = med_rows + [UsageRow("2026-11", date(2026, 11, 12), "EC2", 23.0, "lab-ml")]
    r_med2 = detect_anomalies(med2_rows, [], date(2026, 11, 12), "2026-11", prior_history=r_med["anomalies"])
    assert len(r_med2["anomalies"]) == 2
    assert r_med2["suppressed_by_cooldown"] == 2
    assert r_med2["active_alerts"] == []

    # Day 13 (Nov 13): severe HIGH spike ($90, +800%) within cooldown -> NOT suppressed!
    high_rows = med2_rows + [UsageRow("2026-11", date(2026, 11, 13), "EC2", 90.0, "lab-ml")]
    r_high = detect_anomalies(high_rows, [], date(2026, 11, 13), "2026-11", prior_history=r_med["anomalies"])
    assert len(r_high["active_alerts"]) == 2
    assert all(a["severity"] == "HIGH" and a.get("escalation_override") is True for a in r_high["active_alerts"])


# ---------------------------------------------------------------------------
# Task B — Forecast Evaluation & Backtesting Edge Cases
# ---------------------------------------------------------------------------


def test_forecast_eval_sparse_trends_zero_negative_and_month_lengths() -> None:
    # 1. Flat daily spending across leap Feb (29d) & Mar (31d) & Apr (30d)
    flat: list[UsageRow] = []
    for yr, mo, days in ((2024, 2, 29), (2024, 3, 31)):
        for d in range(1, days + 1):
            flat.append(UsageRow(f"{yr:04d}-{mo:02d}", date(yr, mo, d), "EC2", 10.0, "lab-ml"))
    for d in range(1, 15):
        flat.append(UsageRow("2024-04", date(2024, 4, d), "EC2", 10.0, "lab-ml"))
    res_flat = evaluate_forecast_models(flat, date(2024, 4, 14), "2024-04")
    assert res_flat["completed_periods_evaluated"] == ["2024-02", "2024-03"]
    # All 4 models have identical checkpoint count (all checkpoints >= 14 days once 2024-02-14+ is reached,
    # or paired on common 5 checkpoints)
    pts_set = {m["points"] for m in res_flat["models"].values()}
    assert len(pts_set) == 1
    assert res_flat["models"]["linear_run_rate"]["mae"] == 0.0
    assert res_flat["deployed_model"] == "linear_run_rate"
    assert len(res_flat["checkpoints"]) > 0
    for cp in res_flat["checkpoints"]:
        assert {"model", "cutoff_date", "actual_total", "predicted_total", "abs_error", "squared_error"} <= set(cp)

    # 2 & 3. Increasing trend + spike & 6. Incomplete historical period (stops on day 18 -> excluded!)
    inc: list[UsageRow] = []
    for d in range(1, 32):  # 2026-10 complete, increasing
        inc.append(UsageRow("2026-10", date(2026, 10, d), "EC2", 10.0 + d, "lab-ml"))
    for d in range(1, 19):  # 2026-09 incomplete (stops at day 18 -> MUST be excluded)
        inc.append(UsageRow("2026-09", date(2026, 9, d), "EC2", 50.0, "lab-ml"))
    for d in range(1, 15):
        inc.append(UsageRow("2026-11", date(2026, 11, d), "EC2", 40.0 if d != 10 else 200.0, "lab-ml"))
    res_inc = evaluate_forecast_models(inc, date(2026, 11, 14), "2026-11")
    assert res_inc["completed_periods_evaluated"] == ["2026-10"]

    # 4 & 8. Sparse Mondays-only usage ($70 every Monday, $0 other days = ~$300/month, NOT $2,100!)
    sparse: list[UsageRow] = []
    cur = date(2026, 9, 1)
    while cur <= date(2026, 11, 14):
        if cur.weekday() == 0:
            sparse.append(UsageRow(f"{cur.year:04d}-{cur.month:02d}", cur, "EC2", 70.0, "batch"))
        cur += timedelta(days=1)
    res_sparse = evaluate_forecast_models(sparse, date(2026, 11, 14), "2026-11")
    assert res_sparse["models"]["moving_average_7d"]["current_period_forecast"] <= 400.0

    # 5. Zero and negative actual period totals -> MAPE omitted safely (None)
    neg_period: list[UsageRow] = []
    for d in range(1, 31):
        neg_period.append(UsageRow("2026-10", date(2026, 10, d), "EC2", 5.0 if d != 15 else -500.0, "lab-ml"))
    for d in range(1, 15):
        neg_period.append(UsageRow("2026-11", date(2026, 11, d), "EC2", 10.0, "lab-ml"))
    res_neg = evaluate_forecast_models(neg_period, date(2026, 11, 14), "2026-11")
    assert res_neg["models"]["linear_run_rate"]["mape_pct"] is None


# ---------------------------------------------------------------------------
# Task C, D & E — Recommendation Lifecycle, Persistence Isolation & Config Toggle
# ---------------------------------------------------------------------------


def test_recommendation_lifecycle_refresh_and_resolution(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,"
        "line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,NAT Gateway,30.00,\n",
        encoding="utf-8",
    )
    budgets_path = tmp_path / "data" / "budgets.json"
    budgets_path.write_text(
        json.dumps({
            "budgets": [
                {"project_id": "lab-ml", "monthly_budget": 500.0, "owner_name": "M", "owner_email": "m@e.edu"}
            ],
            "history": [],
        }),
        encoding="utf-8",
    )

    res1 = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    assert len(res1["recommendations"]) == 1
    rec1 = res1["recommendations"][0]
    rid = rec1["recommendation_id"]
    assert rec1["status"] == "OPEN"

    # Dismiss recommendation & update budget -> neither corrupts the other!
    store = JsonRuleStore(budgets_path)
    store.update_recommendation_status(rid, "DISMISSED", "finops-admin", "Expected shared NAT")
    store.update_budget("lab-ml", {"monthly_budget": 600.0}, "finops-admin")
    assert len(store.list_budgets()) == 1
    assert store.list_budgets()[0].monthly_budget == 600.0
    assert store.get_recommendation_statuses()[rid]["status"] == "DISMISSED"

    # Materially changed unassigned spend ($30 -> $80) refreshes evidence while staying DISMISSED
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,"
        "line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,NAT Gateway,80.00,\n",
        encoding="utf-8",
    )
    res2 = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    rec2 = res2["recommendations"][0]
    assert rec2["recommendation_id"] == rid
    assert rec2["status"] == "DISMISSED"
    assert rec2["supporting_evidence"]["unassigned_positive_spend"] == pytest.approx(80.0)
    assert res2["metrics"]["recommendations_open"] == 0

    # Resolve condition (all spend tagged) -> stale recommendation disappears completely
    (tmp_path / "data" / "usage_sample.csv").write_text(
        "bill_billing_period_start_date,line_item_usage_start_date,line_item_product_code,"
        "line_item_unblended_cost,resource_tags_user_project\n"
        "2026-11-01,2026-11-18,NAT Gateway,80.00,lab-ml\n",
        encoding="utf-8",
    )
    res3 = check_handler({"as_of": "2026-11-18", "base_dir": tmp_path})
    assert res3["recommendations"] == []


def test_dynamo_rule_store_isolates_recommendations_and_s3_anomaly_etag() -> None:
    class _Tbl:
        def __init__(self) -> None:
            self.items: dict[str, dict[str, Any]] = {
                "lab-ml": Budget("lab-ml", 500.0, "M", "m@e.edu").to_dict()
            }

        def scan(self, **kwargs: Any) -> dict[str, Any]:
            return {"Items": list(self.items.values())}

        def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
            pid = Key["project_id"]
            return {"Item": self.items[pid]} if pid in self.items else {}

        def put_item(self, Item: dict[str, Any]) -> None:
            self.items[Item["project_id"]] = Item

    class _Res:
        def __init__(self) -> None:
            self.tbl = _Tbl()

        def Table(self, name: str) -> _Tbl:
            return self.tbl

    rules = DynamoRuleStore("Rules", resource=_Res())
    rules.update_recommendation_status("rec-1", "ACKNOWLEDGED", "finops@e.edu", "OK")
    assert len(rules.list_budgets()) == 1
    assert rules.get_budget("_rec#rec-1") is None
    rules.update_budget("lab-ml", {"monthly_budget": 650.0}, "finops@e.edu")
    assert rules.get_recommendation_statuses()["rec-1"]["status"] == "ACKNOWLEDGED"

    # S3 conditional ETag retry on PreconditionFailed
    class _FakeBody:
        def __init__(self, data: bytes) -> None:
            self._data = data

        def read(self) -> bytes:
            return self._data

    class _RaceS3:
        def __init__(self) -> None:
            self.data = json.dumps([{"anomaly_id": "a0"}]).encode("utf-8")
            self.calls = 0

        def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
            return {"Body": _FakeBody(self.data), "ETag": f"etag-{self.calls}"}

        def put_object(self, **kwargs: Any) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("PreconditionFailed")
            self.data = kwargs["Body"]

    race_s3 = _RaceS3()
    S3SummaryWriter("bkt", client=race_s3).append_anomalies([{"anomaly_id": "a1"}])
    assert race_s3.calls == 2
    assert len(json.loads(race_s3.data.decode("utf-8"))) == 2


def test_enable_cost_intelligence_false_and_no_extra_usage_queries(
    sample_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from burnwatch.bootstrap import build_container

    load_calls = 0
    orig_build = build_container

    def _counting_build(base_dir: Path, backend: str | None = None) -> Any:
        c = orig_build(base_dir, backend)
        orig_load = c.usage_source.load_usage

        def _wrapped(as_of: date, billing_period: str) -> list[UsageRow]:
            nonlocal load_calls
            load_calls += 1
            return orig_load(as_of, billing_period)

        c.usage_source.load_usage = _wrapped  # type: ignore[method-assign]
        return c

    monkeypatch.setattr("burnwatch.app.handlers.build_container", _counting_build)

    res_disabled = check_handler(
        {"as_of": "2026-11-18", "enable_cost_intelligence": False, "base_dir": sample_workspace}
    )
    assert res_disabled["anomalies"]["enabled"] is False
    assert res_disabled["recommendations"] == []
    assert res_disabled["forecast_comparison"]["models"] == {}
    assert load_calls == 2  # current + prior month only

    load_calls = 0
    res_enabled = check_handler(
        {"as_of": "2026-11-18", "enable_cost_intelligence": True, "base_dir": sample_workspace}
    )
    assert res_enabled["anomalies"]["enabled"] is True
    assert load_calls == 2  # Phase 4 reuses prior-month rows -> zero extra UsageSource queries!
