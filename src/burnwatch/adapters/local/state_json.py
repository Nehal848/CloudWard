"""JSON alert state store adapter with conditional put and lifecycle state (AWS: DynamoDB)."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from burnwatch.ports import StateStore

_REGISTRY_LOCK = threading.Lock()
_PATH_LOCKS: dict[Path, threading.Lock] = {}


def _get_lock(path: Path) -> threading.Lock:
    resolved = path.resolve()
    with _REGISTRY_LOCK:
        if resolved not in _PATH_LOCKS:
            _PATH_LOCKS[resolved] = threading.Lock()
        return _PATH_LOCKS[resolved]


class JsonStateStore(StateStore):
    """Thread-safe JSON file state store simulating DynamoDB conditional writes."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = Path(state_path)
        self._lock = _get_lock(self.state_path)

    def _read_raw(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {"fingerprints": {}, "breaches": {}, "last_alert_by_project": {}}
        data = json.loads(self.state_path.read_text(encoding="utf-8"))
        data.setdefault("fingerprints", {})
        data.setdefault("breaches", {})
        data.setdefault("last_alert_by_project", {})
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.state_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, self.state_path)

    def put_if_absent(self, fingerprint: str, metadata: dict[str, Any]) -> bool:
        with self._lock:
            data = self._read_raw()
            if fingerprint in data["fingerprints"]:
                return False
            data["fingerprints"][fingerprint] = metadata
            project_id = metadata.get("project_id")
            created_at = metadata.get("created_at")
            if project_id and created_at:
                data["last_alert_by_project"][project_id] = created_at
            self._write_raw(data)
            return True

    def exists(self, fingerprint: str) -> bool:
        with self._lock:
            raw = self._read_raw()
            return fingerprint in raw["fingerprints"] or fingerprint in raw["breaches"]

    def get_last_alert_at(self, project_id: str) -> str | None:
        with self._lock:
            return self._read_raw()["last_alert_by_project"].get(project_id)

    def get_breach_state(self, breach_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._read_raw()["breaches"].get(breach_id)
            return dict(record) if record is not None else None

    def begin_notification(
        self,
        breach_id: str,
        project_id: str,
        billing_period: str,
        effective_tier: str,
        severity: int,
        alert_id: str,
        now_iso: str,
        context: dict[str, Any],
        lease_seconds: int = 120,
    ) -> dict[str, Any]:
        with self._lock:
            data = self._read_raw()
            now_dt = datetime.fromisoformat(now_iso)
            lease_until = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
            record = data["breaches"].get(breach_id)

            if record is None:
                record = {
                    "breach_id": breach_id,
                    "project_id": project_id,
                    "billing_period": billing_period,
                    "status": "DETECTED",
                    "highest_sent_tier": "OK",
                    "highest_sent_severity": 0,
                    "pending_tier": None,
                    "pending_severity": 0,
                    "pending_alert_id": None,
                    "email_sent": False,
                    "sms_sent": False,
                    "last_error": None,
                    "lease_expires_at": "",
                    "last_alert_id": None,
                    "last_alert_at": None,
                    "created_at": now_iso,
                    "updated_at": now_iso,
                    "context": dict(context),
                }
                data["breaches"][breach_id] = record

            highest_sent = int(record.get("highest_sent_severity", 0))
            if severity <= highest_sent:
                record["context"] = dict(context)
                record["updated_at"] = now_iso
                self._write_raw(data)
                return {
                    "action": "suppress",
                    "reason": "severity_already_notified",
                    "alert_id": record.get("last_alert_id"),
                    "skip_channels": set(),
                    "state": dict(record),
                }

            status = record.get("status", "DETECTED")
            pending_sev = int(record.get("pending_severity", 0))
            has_error = bool(record.get("last_error"))
            lease_active = bool(record.get("lease_expires_at")) and record["lease_expires_at"] > now_iso

            if status == "PENDING" and not has_error and lease_active and severity <= pending_sev:
                return {
                    "action": "suppress",
                    "reason": "in_flight",
                    "alert_id": record.get("pending_alert_id"),
                    "skip_channels": set(),
                    "state": dict(record),
                }

            if status == "PENDING" and pending_sev == severity:
                skip: set[str] = set()
                if record.get("email_sent"):
                    skip.add("email")
                if record.get("sms_sent"):
                    skip.add("sms")
                record["last_error"] = None
                record["lease_expires_at"] = lease_until
                record["updated_at"] = now_iso
                record["context"] = dict(context)
                chosen_alert_id = str(record.get("pending_alert_id") or alert_id)
                record["pending_alert_id"] = chosen_alert_id
                self._write_raw(data)
                return {
                    "action": "send",
                    "alert_id": chosen_alert_id,
                    "skip_channels": skip,
                    "state": dict(record),
                }

            # Materialize DETECTED -> PENDING transition for new breach or escalation
            record["status"] = "PENDING"
            record["pending_tier"] = effective_tier
            record["pending_severity"] = severity
            record["pending_alert_id"] = alert_id
            record["email_sent"] = False
            record["sms_sent"] = False
            record["last_error"] = None
            record["lease_expires_at"] = lease_until
            record["updated_at"] = now_iso
            record["context"] = dict(context)
            self._write_raw(data)
            return {
                "action": "send",
                "alert_id": alert_id,
                "skip_channels": set(),
                "state": dict(record),
            }

    def mark_notification_failed(
        self,
        breach_id: str,
        error: str,
        now_iso: str,
        delivered_channels: set[str] | None = None,
    ) -> dict[str, Any]:
        delivered = set(delivered_channels or ())
        with self._lock:
            data = self._read_raw()
            record = data["breaches"].get(breach_id)
            if record is None:
                raise KeyError(f"Breach record not found: {breach_id}")
            record["status"] = "PENDING"
            record["last_error"] = error
            record["lease_expires_at"] = ""
            record["updated_at"] = now_iso
            if "email" in delivered:
                record["email_sent"] = True
            if "sms" in delivered:
                record["sms_sent"] = True
            self._write_raw(data)
            return dict(record)

    def mark_notification_sent(
        self,
        breach_id: str,
        alert_id: str,
        effective_tier: str,
        severity: int,
        now_iso: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            data = self._read_raw()
            record = data["breaches"].get(breach_id)
            if record is None:
                raise KeyError(f"Breach record not found: {breach_id}")
            record["status"] = "SENT"
            record["highest_sent_tier"] = effective_tier
            record["highest_sent_severity"] = severity
            record["pending_tier"] = None
            record["pending_severity"] = 0
            record["pending_alert_id"] = None
            record["email_sent"] = True
            record["sms_sent"] = True
            record["last_error"] = None
            record["lease_expires_at"] = ""
            record["last_alert_id"] = alert_id
            record["last_alert_at"] = now_iso
            record["updated_at"] = now_iso
            record["context"] = dict(context)
            data["last_alert_by_project"][record["project_id"]] = now_iso
            self._write_raw(data)
            return dict(record)

    def update_breach_context(
        self,
        breach_id: str,
        context: dict[str, Any],
        now_iso: str,
    ) -> None:
        with self._lock:
            data = self._read_raw()
            record = data["breaches"].get(breach_id)
            if record is None:
                return
            record["context"] = dict(context)
            record["updated_at"] = now_iso
            self._write_raw(data)
