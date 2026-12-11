"""Local outbox notifier adapter (AWS: SNS + SES)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from burnwatch.adapters.local.state_json import _get_lock
from burnwatch.models import Alert
from burnwatch.ports import NotificationDeliveryError, Notifier


def format_email_alert(alert: Alert) -> str:
    """Format a human-readable SES-style alert message."""
    pct_label = f"{alert.pct_used:.1f}%" if alert.pct_used is not None else "N/A (zero budget)"
    forecast_line = (
        f"Forecast: ${alert.forecast_spend:.2f} ({alert.forecast_pct:.0f}% of budget)"
        if alert.forecast_spend is not None and alert.forecast_pct is not None
        else "Forecast: unavailable (under minimum forecast days)"
    )
    driver_lines = "\n".join(
        f"  - {d.service}: ${d.amount:.2f} ({d.share_pct:.1f}%)" for d in alert.top_drivers
    )
    return (
        f"To: {alert.owner_name} <{alert.owner_email}>\n"
        f"Subject: [CloudWard] {alert.project_id} is {alert.display_tier} ({alert.billing_period})\n\n"
        f"Project: {alert.project_id}\n"
        f"As of: {alert.as_of} (Billing period: {alert.billing_period})\n"
        f"Tier: {alert.display_tier} (trigger: {alert.trigger})\n"
        f"Spend: ${alert.spend:.2f} / ${alert.monthly_budget:.2f} ({pct_label})\n"
        f"{forecast_line}\n\n"
        f"Top cost drivers:\n{driver_lines}\n\n"
        f"Fingerprint: {alert.fingerprint}\n"
    )


def format_sms_alert(alert: Alert) -> str:
    """Format a concise SNS-style SMS alert message."""
    top_driver = alert.top_drivers[0].service if alert.top_drivers else "N/A"
    pct_label = f"{alert.pct_used:.0f}%" if alert.pct_used is not None else "N/A"
    return (
        f"CloudWard {alert.display_tier}: {alert.project_id} at "
        f"${alert.spend:.0f}/${alert.monthly_budget:.0f} ({pct_label}). "
        f"Top driver: {top_driver}."
    )


class OutboxNotifier(Notifier):
    """Write alert files to local outbox/ and maintain an alerts.json index."""

    def __init__(self, outbox_dir: Path) -> None:
        self.outbox_dir = Path(outbox_dir)
        self._lock = _get_lock(self.outbox_dir / "alerts.json")

    def send(self, alert: Alert, skip_channels: set[str] | None = None) -> list[Path]:
        skip = set(skip_channels or ())
        delivered: set[str] = set()
        written: list[Path] = []
        with self._lock:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            try:
                if "email" not in skip:
                    email_path = self.outbox_dir / f"{alert.alert_id}.txt"
                    email_path.write_text(format_email_alert(alert), encoding="utf-8")
                    written.append(email_path)
                    delivered.add("email")

                if alert.sms_enabled and "sms" not in skip:
                    sms_path = self.outbox_dir / f"{alert.alert_id}.sms.txt"
                    sms_path.write_text(format_sms_alert(alert) + "\n", encoding="utf-8")
                    written.append(sms_path)
                    delivered.add("sms")

                index_path = self.outbox_dir / "alerts.json"
                existing: list[dict[str, Any]] = []
                if index_path.exists():
                    existing = json.loads(index_path.read_text(encoding="utf-8"))
                if not any(item.get("alert_id") == alert.alert_id for item in existing):
                    existing.append(alert.to_dict())
                    tmp_path = index_path.with_suffix(".tmp")
                    tmp_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
                    os.replace(tmp_path, index_path)
            except Exception as exc:
                raise NotificationDeliveryError(str(exc), delivered_channels=delivered) from exc
        return written

    def list_alerts(self) -> list[dict[str, Any]]:
        """Return all sent alerts from the outbox index."""
        index_path = self.outbox_dir / "alerts.json"
        if not index_path.exists():
            return []
        return json.loads(index_path.read_text(encoding="utf-8"))
