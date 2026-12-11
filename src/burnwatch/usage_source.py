"""Usage data source interface and CSV implementation (AWS: Athena over CUR Parquet in S3)."""

from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path

from burnwatch.config import UNASSIGNED_PROJECT
from burnwatch.models import UsageRow

REQUIRED_COLUMNS = {
    "bill_billing_period_start_date",
    "line_item_usage_start_date",
    "line_item_product_code",
    "line_item_unblended_cost",
    "resource_tags_user_project",
}


class UsageSource(ABC):
    """Abstract source of cloud usage line items."""

    @abstractmethod
    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        """Return validated usage rows for `billing_period` up to `as_of`."""


class CsvUsageSource(UsageSource):
    """Load CUR-style usage rows from a local CSV file with row-level validation."""

    def __init__(self, csv_path: Path) -> None:
        self.csv_path = Path(csv_path)
        self.warnings: list[str] = []

    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        """Parse CSV, validate rows, and filter to `billing_period` and `usage_date <= as_of`."""
        self.warnings = []
        if not self.csv_path.exists():
            raise FileNotFoundError(f"Usage CSV not found: {self.csv_path}")

        rows: list[UsageRow] = []
        with self.csv_path.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            fieldnames = set(reader.fieldnames or [])
            missing = sorted(REQUIRED_COLUMNS - fieldnames)
            if missing:
                raise ValueError(f"CSV missing required columns: {', '.join(missing)}")

            for line_num, raw in enumerate(reader, start=2):
                parsed = self._parse_row(raw, line_num)
                if parsed is None:
                    continue
                if parsed.billing_period == billing_period and parsed.usage_date <= as_of:
                    rows.append(parsed)

        return rows

    def _parse_row(self, raw: dict[str, str | None], line_num: int) -> UsageRow | None:
        """Validate and convert one CSV dictionary row; return None on bad data."""
        try:
            period_raw = (raw.get("bill_billing_period_start_date") or "").strip()
            period_date = date.fromisoformat(period_raw)
            billing_period = f"{period_date.year:04d}-{period_date.month:02d}"
        except ValueError:
            self.warnings.append(f"Line {line_num}: malformed billing period date")
            return None

        try:
            usage_raw = (raw.get("line_item_usage_start_date") or "").strip()
            usage_date = date.fromisoformat(usage_raw)
        except ValueError:
            self.warnings.append(f"Line {line_num}: malformed usage date")
            return None

        product_code = (raw.get("line_item_product_code") or "").strip()
        if not product_code:
            self.warnings.append(f"Line {line_num}: missing product code")
            return None

        try:
            cost = float((raw.get("line_item_unblended_cost") or "").strip())
        except ValueError:
            self.warnings.append(f"Line {line_num}: non-numeric cost")
            return None

        if cost < 0:
            self.warnings.append(f"Line {line_num}: negative cost ({cost})")
            return None

        project_id = (raw.get("resource_tags_user_project") or "").strip() or UNASSIGNED_PROJECT
        return UsageRow(
            billing_period=billing_period,
            usage_date=usage_date,
            product_code=product_code,
            unblended_cost=cost,
            project_id=project_id,
        )
