"""Generate deterministic CUR-style sample data and budgets for BurnWatch."""

from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from burnwatch.models import Budget

SEED = 42
BILLING_PERIOD_START = "2026-11-01"


def _split_amount(rng: random.Random, total: float, days: int) -> list[float]:
    """Split a total dollar amount deterministically across `days` to exact cents."""
    total_cents = round(total * 100)
    if days <= 0:
        return []
    weights = [rng.uniform(0.6, 1.4) for _ in range(days)]
    weight_sum = sum(weights)
    cents = [int(total_cents * w / weight_sum) for w in weights]
    remainder = total_cents - sum(cents)
    for i in range(remainder):
        cents[i % days] += 1
    return [c / 100.0 for c in cents]


def build_budgets() -> list[Budget]:
    """Return the sample project budgets."""
    return [
        Budget(
            project_id="lab-ml",
            monthly_budget=500.0,
            owner_name="Maya Lin",
            owner_email="maya.lin@example.edu",
            sms_enabled=True,
            thresholds=(50.0, 80.0, 100.0),
        ),
        Budget(
            project_id="club-web",
            monthly_budget=200.0,
            owner_name="Devon Patel",
            owner_email="devon.patel@example.edu",
            sms_enabled=False,
            thresholds=(50.0, 80.0, 100.0),
        ),
        Budget(
            project_id="research-hpc",
            monthly_budget=1000.0,
            owner_name="Dr. Priya Nair",
            owner_email="priya.nair@example.edu",
            sms_enabled=False,
            thresholds=(50.0, 80.0, 100.0),
        ),
        Budget(
            project_id="student-api",
            monthly_budget=150.0,
            owner_name="Sam Rivera",
            owner_email="sam.rivera@example.edu",
            sms_enabled=False,
            thresholds=(50.0, 80.0, 100.0),
        ),
    ]


def generate_rows(seed: int = SEED) -> list[dict[str, str]]:
    """Generate deterministic CUR-style usage rows for 2026-11-01 through 2026-11-25."""
    rng = random.Random(seed)
    rows: list[dict[str, str]] = []

    def add_span(project_id: str, service: str, start_day: int, end_day: int, total: float) -> None:
        days = end_day - start_day + 1
        daily = _split_amount(rng, total, days)
        for offset, amount in enumerate(daily):
            day = start_day + offset
            rows.append(
                {
                    "bill_billing_period_start_date": BILLING_PERIOD_START,
                    "line_item_usage_start_date": f"2026-11-{day:02d}",
                    "line_item_product_code": service,
                    "line_item_unblended_cost": f"{amount:.2f}",
                    "resource_tags_user_project": project_id,
                }
            )

    # lab-ml: $412 by Nov 18 (EC2 236, RDS 98, S3 41, Other 37), crosses 100% on Nov 22
    add_span("lab-ml", "EC2", 1, 18, 236.0)
    add_span("lab-ml", "RDS", 1, 18, 98.0)
    add_span("lab-ml", "S3", 1, 18, 41.0)
    add_span("lab-ml", "CloudWatch", 1, 18, 22.0)
    add_span("lab-ml", "Lambda", 1, 18, 15.0)
    add_span("lab-ml", "EC2", 19, 19, 12.0)
    add_span("lab-ml", "RDS", 19, 19, 5.0)
    add_span("lab-ml", "S3", 19, 19, 3.0)
    add_span("lab-ml", "EC2", 20, 22, 45.0)
    add_span("lab-ml", "RDS", 20, 22, 18.0)
    add_span("lab-ml", "S3", 20, 22, 12.0)
    add_span("lab-ml", "EC2", 23, 25, 30.0)
    add_span("lab-ml", "RDS", 23, 25, 12.0)
    add_span("lab-ml", "S3", 23, 25, 6.0)

    # club-web: OK (<50%) throughout
    add_span("club-web", "EC2", 1, 18, 36.0)
    add_span("club-web", "S3", 1, 18, 18.0)
    add_span("club-web", "CloudWatch", 1, 18, 14.0)
    add_span("club-web", "EC2", 19, 25, 14.0)
    add_span("club-web", "S3", 19, 25, 7.0)

    # research-hpc: WATCH (56%) on Nov 18 with EC2 #1; switches to Data Transfer #1 on Nov 21 while staying WATCH
    add_span("research-hpc", "EC2", 1, 18, 260.0)
    add_span("research-hpc", "Data Transfer", 1, 18, 210.0)
    add_span("research-hpc", "S3", 1, 18, 60.0)
    add_span("research-hpc", "FSx", 1, 18, 30.0)
    add_span("research-hpc", "EC2", 19, 20, 10.0)
    add_span("research-hpc", "Data Transfer", 19, 20, 20.0)
    add_span("research-hpc", "Data Transfer", 21, 21, 60.0)
    add_span("research-hpc", "EC2", 22, 25, 20.0)
    add_span("research-hpc", "Data Transfer", 22, 25, 40.0)

    # student-api: CRIT (~107%) already on Nov 18
    add_span("student-api", "EC2", 1, 18, 90.0)
    add_span("student-api", "RDS", 1, 18, 45.0)
    add_span("student-api", "S3", 1, 18, 25.0)
    add_span("student-api", "EC2", 19, 25, 21.0)
    add_span("student-api", "RDS", 19, 25, 14.0)

    # untagged spend (~$48 by Nov 18)
    add_span("", "EC2", 1, 18, 24.0)
    add_span("", "NAT Gateway", 1, 18, 15.0)
    add_span("", "S3", 1, 18, 9.0)
    add_span("", "NAT Gateway", 19, 25, 14.0)

    rows.sort(
        key=lambda r: (
            r["line_item_usage_start_date"],
            r["resource_tags_user_project"],
            r["line_item_product_code"],
        )
    )
    return rows


def generate_all(data_dir: Path | None = None) -> tuple[Path, Path]:
    """Write usage_sample.csv and budgets.json into data_dir."""
    target_dir = data_dir or (ROOT / "data")
    target_dir.mkdir(parents=True, exist_ok=True)

    csv_path = target_dir / "usage_sample.csv"
    fieldnames = [
        "bill_billing_period_start_date",
        "line_item_usage_start_date",
        "line_item_product_code",
        "line_item_unblended_cost",
        "resource_tags_user_project",
    ]
    rows = generate_rows(SEED)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    budgets_path = target_dir / "budgets.json"
    budgets_payload = {
        "budgets": [b.to_dict() for b in build_budgets()],
        "history": [],
    }
    budgets_path.write_text(json.dumps(budgets_payload, indent=2) + "\n", encoding="utf-8")
    return csv_path, budgets_path


if __name__ == "__main__":
    csv_out, budgets_out = generate_all()
    print(f"Generated {csv_out} and {budgets_out}")
