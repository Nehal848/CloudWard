"""CSV usage source adapter (AWS: Athena over CUR Parquet in S3)."""

from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path

from burnwatch.config import UNASSIGNED_PROJECT
from burnwatch.models import UsageRow
from burnwatch.ports import UsageSource

REQUIRED_COLUMNS = {
    "bill_billing_period_start_date",
    "line_item_usage_start_date",
    "line_item_product_code",
    "line_item_unblended_cost",
    "resource_tags_user_project",
}

CREDIT_ADJUSTMENT_TYPES = {
    "credit",
    "refund",
    "edpdiscount",
    "sppdiscount",
    "savingsplannegation",
    "bundleddiscount",
    "discount",
    "adjustment",
}


class CsvUsageSource(UsageSource):
    """Load CUR-style usage rows from a local CSV file with row-level validation."""

    def __init__(self, csv_path: Path, allow_negative_adjustments: bool = False) -> None:
        self.csv_path = Path(csv_path)
        self.allow_negative_adjustments = allow_negative_adjustments
        self.warnings: list[str] = []

    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        """Parse CSV, validate rows, deduplicate CUR IDs if present, and filter by period/date."""
        self.warnings = []
        if not self.csv_path.exists():
            raise FileNotFoundError(f"Usage CSV not found: {self.csv_path}")

        rows: list[UsageRow] = []
        seen_ids: set[tuple[str, str]] = set()
        with self.csv_path.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            fieldnames = set(reader.fieldnames or [])
            missing = sorted(REQUIRED_COLUMNS - fieldnames)
            if missing:
                raise ValueError(f"CSV missing required columns: {', '.join(missing)}")

            for line_num, raw in enumerate(reader, start=2):
                parsed = self._parse_row(raw, line_num, seen_ids)
                if parsed is None:
                    continue
                if parsed.billing_period == billing_period and parsed.usage_date <= as_of:
                    rows.append(parsed)
        return rows

    def _parse_row(
        self,
        raw: dict[str, str | None],
        line_num: int,
        seen_ids: set[tuple[str, str]],
    ) -> UsageRow | None:
        """Validate and convert one CSV dictionary row; return None on bad/duplicate data."""
        line_item_id = (raw.get("identity_line_item_id") or "").strip() or None
        time_interval = (raw.get("identity_time_interval") or "").strip()
        if line_item_id is not None:
            dedup_key = (line_item_id, time_interval)
            if dedup_key in seen_ids:
                self.warnings.append(f"Line {line_num}: duplicate CUR record ({line_item_id})")
                return None
            seen_ids.add(dedup_key)

        currency = (raw.get("line_item_currency_code") or "").strip().upper() or "USD"
        if currency != "USD":
            self.warnings.append(
                f"Line {line_num}: unsupported currency '{currency}' (expected USD)"
            )
            return None

        try:
            period_raw = (raw.get("bill_billing_period_start_date") or "").strip()
            period_date = date.fromisoformat(period_raw[:10])
            billing_period = f"{period_date.year:04d}-{period_date.month:02d}"
        except ValueError:
            self.warnings.append(f"Line {line_num}: malformed billing period date")
            return None

        try:
            usage_raw = (raw.get("line_item_usage_start_date") or "").strip()
            usage_date = date.fromisoformat(usage_raw[:10])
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

        if not math.isfinite(cost):
            self.warnings.append(f"Line {line_num}: non-finite cost ({cost})")
            return None

        line_item_type = (raw.get("line_item_line_item_type") or "").strip() or None
        is_credit_type = (
            line_item_type is not None and line_item_type.lower() in CREDIT_ADJUSTMENT_TYPES
        )
        if cost < 0 and not (self.allow_negative_adjustments or is_credit_type):
            self.warnings.append(f"Line {line_num}: negative cost ({cost})")
            return None

        project_id = (raw.get("resource_tags_user_project") or "").strip() or UNASSIGNED_PROJECT
        account_id = (raw.get("line_item_usage_account_id") or "").strip() or None
        return UsageRow(
            billing_period=billing_period,
            usage_date=usage_date,
            product_code=product_code,
            unblended_cost=cost,
            project_id=project_id,
            line_item_id=line_item_id,
            line_item_type=line_item_type,
            currency=currency,
            account_id=account_id,
        )
