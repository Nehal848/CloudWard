"""Alert notifier interface and local outbox implementation (AWS: SNS + SES)."""

from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from burnwatch.models import Alert


class Notifier(ABC):
    """Abstract alert delivery channel."""

    @abstractmethod
    def send(self, alert: Alert) -> list[Path]:
        """Deliver `alert` and return paths of written artifacts."""


def format_email_alert(alert: Alert) -> str:
    """Format a human-readable SES-style alert message."""
    forecast_line = (
        f"Forecast: ${alert.forecast_spend:.2f} ({alert.forecast_pct:.0f}% of budget)"
        if alert.forecast_spend is not None and alert.forecast_pct is not None
        else "Forecast: unavailable (under minimum forecast days)"
    )
    driver_lines = "\n".join(
        f"  - {d.service}: ${d.amount:.2f} ({d.share_pct:.1f}%)"
        for d in alert.top_drivers
    )
    return (
        f"To: {alert.owner_name} <{alert.owner_email}>\n"
        f"Subject: [BurnWatch] {alert.project_id} is {alert.display_tier} ({alert.billing_period})\n\n"
        f"Project: {alert.project_id}\n"
        f"As of: {alert.as_of} (Billing period: {alert.billing_period})\n"
        f"Tier: {alert.display_tier} (trigger: {alert.trigger})\n"
        f"Spend: ${alert.spend:.2f} / ${alert.monthly_budget:.2f} ({alert.pct_used:.1f}%)\n"
        f"{forecast_line}\n\n"
        f"Top cost drivers:\n{driver_lines}\n\n"
        f"Fingerprint: {alert.fingerprint}\n"
    )


def format_sms_alert(alert: Alert) -> str:
    """Format a concise SNS-style SMS alert message."""
    top_driver = alert.top_drivers[0].service if alert.top_drivers else "N/A"
    return (
        f"BurnWatch {alert.display_tier}: {alert.project_id} at "
        f"${alert.spend:.0f}/${alert.monthly_budget:.0f} ({alert.pct_used:.0f}%). "
        f"Top driver: {top_driver}."
    )


class OutboxNotifier(Notifier):
    """Write alert files to local outbox/ and maintain an alerts.json index."""

    def __init__(self, outbox_dir: Path) -> None:
        self.outbox_dir = Path(outbox_dir)
        self._lock = threading.Lock()

    def send(self, alert: Alert) -> list[Path]:
        written: list[Path] = []
        with self._lock:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            email_path = self.outbox_dir / f"{alert.alert_id}.txt"
            email_path.write_text(format_email_alert(alert), encoding="utf-8")
            written.append(email_path)

            if alert.sms_enabled:
                sms_path = self.outbox_dir / f"{alert.alert_id}.sms.txt"
                sms_path.write_text(format_sms_alert(alert) + "\n", encoding="utf-8")
                written.append(sms_path)

            index_path = self.outbox_dir / "alerts.json"
            existing: list[dict[str, Any]] = []
            if index_path.exists():
                existing = json.loads(index_path.read_text(encoding="utf-8"))
            existing.append(alert.to_dict())
            index_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
        return written

    def list_alerts(self) -> list[dict[str, Any]]:
        """Return all sent alerts from the outbox index."""
        index_path = self.outbox_dir / "alerts.json"
        if not index_path.exists():
            return []
        return json.loads(index_path.read_text(encoding="utf-8"))
