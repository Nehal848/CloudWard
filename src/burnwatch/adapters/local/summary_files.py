"""Local file-based breach summary writer (AWS: S3 summaries bucket)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from burnwatch.models import Alert
from burnwatch.ports import SummaryWriter


class FileSummaryWriter(SummaryWriter):
    """Write Markdown and JSON breach summaries per alert to summaries/."""

    def __init__(self, summaries_dir: Path) -> None:
        self.summaries_dir = Path(summaries_dir)
        self._lock = threading.Lock()

    def write(
        self,
        alert: Alert,
        forecast_method: str,
        freshness: dict[str, Any] | None = None,
    ) -> tuple[Path, Path]:
        payload: dict[str, Any] = {
            "id": alert.alert_id,
            "project_id": alert.project_id,
            "billing_period": alert.billing_period,
            "as_of": alert.as_of,
            "spend": round(alert.spend, 2),
            "monthly_budget": round(alert.monthly_budget, 2),
            "pct_used": round(alert.pct_used, 1) if alert.pct_used is not None else None,
            "forecast_spend": round(alert.forecast_spend, 2) if alert.forecast_spend is not None else None,
            "forecast_pct": round(alert.forecast_pct, 1) if alert.forecast_pct is not None else None,
            "forecast_method": forecast_method,
            "tier": alert.effective_tier,
            "display_tier": alert.display_tier,
            "trigger": alert.trigger,
            "top_drivers": [d.to_dict() for d in alert.top_drivers],
            "owner": {"name": alert.owner_name, "email": alert.owner_email},
            "fingerprint": alert.fingerprint,
            "created_at": alert.created_at,
        }
        if freshness is not None:
            payload["freshness"] = freshness
        drivers_md = "\n".join(
            f"- **{d.service}**: ${d.amount:.2f} ({d.share_pct:.1f}%)" for d in alert.top_drivers
        )
        pct_md = f"{alert.pct_used:.1f}%" if alert.pct_used is not None else "N/A (zero budget)"
        forecast_md = (
            f"${alert.forecast_spend:.2f} ({alert.forecast_pct:.1f}%)"
            if alert.forecast_spend is not None and alert.forecast_pct is not None
            else "N/A"
        )
        freshness_md = (
            f"- **Data Freshness**: {freshness.get('status')} (latest usage: {freshness.get('latest_usage_date') or 'N/A'})\n"
            if freshness is not None
            else ""
        )
        markdown = (
            f"# Breach Summary: {alert.project_id} ({alert.display_tier})\n\n"
            f"- **Summary ID**: `{alert.alert_id}`\n"
            f"- **Billing Period**: {alert.billing_period} (as of {alert.as_of})\n"
            f"- **Spend**: ${alert.spend:.2f} / ${alert.monthly_budget:.2f} ({pct_md})\n"
            f"- **Forecast**: {forecast_md} (`{forecast_method}`)\n"
            f"{freshness_md}"
            f"- **Trigger**: {alert.trigger}\n"
            f"- **Owner**: {alert.owner_name} ({alert.owner_email})\n"
            f"- **Fingerprint**: `{alert.fingerprint}`\n\n"
            f"## Top Cost Drivers\n{drivers_md}\n"
        )

        with self._lock:
            self.summaries_dir.mkdir(parents=True, exist_ok=True)
            json_path = self.summaries_dir / f"{alert.alert_id}.json"
            md_path = self.summaries_dir / f"{alert.alert_id}.md"
            json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            md_path.write_text(markdown, encoding="utf-8")
        return json_path, md_path

    def read(self, summary_id: str) -> dict[str, Any] | None:
        safe_id = Path(summary_id).name
        json_path = self.summaries_dir / f"{safe_id}.json"
        if not json_path.exists():
            return None
        return json.loads(json_path.read_text(encoding="utf-8"))

    def list_summaries(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.summaries_dir.exists():
            return []
        files = sorted(self.summaries_dir.glob("*.json"), reverse=True)[:limit]
        return [json.loads(p.read_text(encoding="utf-8")) for p in files]

    def read_anomaly_history(self) -> list[dict[str, Any]]:
        path = self.summaries_dir.parent / "anomalies.json"
        if not path.exists():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def append_anomalies(self, anomalies: list[dict[str, Any]]) -> None:
        if not anomalies:
            return
        path = self.summaries_dir.parent / "anomalies.json"
        with self._lock:
            existing: list[dict[str, Any]] = (
                json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            )
            seen_ids = {item.get("anomaly_id") for item in existing}
            for item in anomalies:
                if item.get("anomaly_id") not in seen_ids:
                    existing.append(item)
                    seen_ids.add(item.get("anomaly_id"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(existing[-500:], indent=2) + "\n", encoding="utf-8")
