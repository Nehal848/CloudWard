"""End-to-end verification script covering Sections 3-6 of the BurnWatch QA audit."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.app.handlers import check_handler
from generate_sample_data import generate_all


def _clean_outputs() -> None:
    outputs = ROOT / "outputs"
    if outputs.exists():
        shutil.rmtree(outputs)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    start = time.perf_counter()
    failures: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        status = "PASS" if cond else "FAIL"
        suffix = f" ({detail})" if detail else ""
        print(f"[{status}] {name}{suffix}")
        if not cond:
            failures.append(name)

    try:
        # Section 3: Clean start and determinism
        _clean_outputs()
        csv1, _ = generate_all(ROOT / "data")
        h1 = _sha256(csv1)
        csv2, _ = generate_all(ROOT / "data")
        h2 = _sha256(csv2)
        check("Determinism: usage_sample.csv byte-identical", h1 == h2, h1[:12])

        # Section 4: Headline numbers (2026-11-18)
        r18 = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": ROOT})
        by_id = {p["project_id"]: p for p in r18["projects"]}
        lab = by_id["lab-ml"]
        check(
            "Headline: lab-ml $412 (82%), fc $687 (137%), CRIT (forecast), EC2 #1, SMS",
            round(lab["spend"]) == 412
            and round(lab["pct_used"]) == 82
            and round(lab["forecast_spend"]) == 687
            and round(lab["forecast_pct"]) == 137
            and lab["display_tier"] == "CRIT (forecast)"
            and lab["top_drivers"][0]["service"] == "EC2"
            and lab["sms_enabled"] is True,
            f"spend={lab['spend']}, tier={lab['display_tier']}",
        )
        check(
            "Headline: club-web OK (<50%)",
            by_id["club-web"]["effective_tier"] == "OK" and by_id["club-web"]["pct_used"] < 50.0,
        )
        check(
            "Headline: research-hpc WATCH (~56%), fc < 100%, EC2 #1",
            by_id["research-hpc"]["effective_tier"] == "WATCH"
            and round(by_id["research-hpc"]["pct_used"]) == 56
            and by_id["research-hpc"]["forecast_pct"] < 100.0
            and by_id["research-hpc"]["top_drivers"][0]["service"] == "EC2",
        )
        check(
            "Headline: student-api CRIT (~107%)",
            by_id["student-api"]["effective_tier"] == "CRIT"
            and round(by_id["student-api"]["pct_used"]) == 107,
        )
        check(
            "Headline: unassigned ~$48",
            round(r18["unassigned"]["spend"]) == 48,
            f"${r18['unassigned']['spend']:.2f}",
        )

        with (ROOT / "data" / "usage_sample.csv").open(encoding="utf-8") as fh:
            csv_total = round(
                sum(
                    float(r["line_item_unblended_cost"])
                    for r in csv.DictReader(fh)
                    if r["line_item_usage_start_date"] <= "2026-11-18"
                ),
                2,
            )
        reconciled = round(
            sum(p["spend"] for p in r18["projects"]) + r18["unassigned"]["spend"], 2
        )
        check(
            "Reconciliation: projects + unassigned == CSV total",
            csv_total == reconciled,
            f"csv={csv_total}, sum={reconciled}",
        )

        # Section 5: Alert-once sequence
        check("Alert-once step 1 (Nov 18): 3 alerts", r18["metrics"]["alerts_sent"] == 3)
        r18_re = check_handler({"as_of": "2026-11-18", "period": "auto", "base_dir": ROOT})
        log_text = (ROOT / "outputs" / "logs" / "burnwatch.jsonl").read_text(encoding="utf-8")
        check(
            "Alert-once step 2 (Nov 18 re-run): 0 alerts, suppressed_duplicate logged",
            r18_re["metrics"]["alerts_sent"] == 0 and "suppressed_duplicate" in log_text,
        )
        r19 = check_handler({"as_of": "2026-11-19", "period": "auto", "base_dir": ROOT})
        check("Alert-once step 3 (Nov 19): 0 alerts", r19["metrics"]["alerts_sent"] == 0)

        r21 = check_handler({"as_of": "2026-11-21", "period": "auto", "base_dir": ROOT})
        by_21 = {p["project_id"]: p for p in r21["projects"]}
        hpc_sum_files = list((ROOT / "outputs" / "summaries").glob("*research-hpc*.json"))
        hpc_sum_ok = (
            len(hpc_sum_files) == 1
            and json.loads(hpc_sum_files[0].read_text(encoding="utf-8"))["top_drivers"][0]["service"]
            == "Data Transfer"
        )
        check(
            "Alert-once step 4 (Nov 21): research-hpc Data Transfer #1, 0 alerts, summary updated",
            r21["metrics"]["alerts_sent"] == 0
            and by_21["research-hpc"]["top_drivers"][0]["service"] == "Data Transfer"
            and hpc_sum_ok,
        )

        r22 = check_handler({"as_of": "2026-11-22", "period": "auto", "base_dir": ROOT})
        by_22 = {p["project_id"]: p for p in r22["projects"]}
        check(
            "Alert-once step 5 (Nov 22): lab-ml CRIT, 1 alert",
            r22["metrics"]["alerts_sent"] == 1 and by_22["lab-ml"]["effective_tier"] == "CRIT",
        )

        # Section 6: Failure injection -> DLQ
        _clean_outputs()
        r_fail = check_handler(
            {
                "as_of": "2026-11-18",
                "period": "auto",
                "inject_failure": "lab-ml",
                "retry_base_delay": 0.0,
                "base_dir": ROOT,
            }
        )
        dlq_files = list((ROOT / "outputs" / "dlq").glob("*.json"))
        dlq_ok = len(dlq_files) == 1 and "Injected failure" in json.loads(dlq_files[0].read_text())["error"]
        check(
            "Reliability: failure injection -> DLQ, failed=1, others succeed",
            r_fail["metrics"]["failed"] == 1 and r_fail["metrics"]["alerts_sent"] == 2 and dlq_ok,
        )
    finally:
        _clean_outputs()

    elapsed = time.perf_counter() - start
    print(f"Completed in {elapsed:.2f}s with {len(failures)} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
