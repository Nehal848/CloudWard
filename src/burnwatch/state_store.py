"""Alert state store interface and JSON implementation with conditional put.

AWS mapping: DynamoDB table with ConditionExpression attribute_not_exists(fingerprint).
"""

from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class StateStore(ABC):
    """Abstract deduplication state store for Breach Fingerprints."""

    @abstractmethod
    def put_if_absent(self, fingerprint: str, metadata: dict[str, Any]) -> bool:
        """Atomically record `fingerprint` if absent; return True if written, False if duplicate."""

    @abstractmethod
    def exists(self, fingerprint: str) -> bool:
        """Return True if `fingerprint` has already been recorded."""

    @abstractmethod
    def get_last_alert_at(self, project_id: str) -> str | None:
        """Return ISO timestamp of the most recent alert for `project_id`, if any."""


class JsonStateStore(StateStore):
    """Thread-safe JSON file state store simulating DynamoDB conditional writes."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = Path(state_path)
        self._lock = threading.Lock()

    def _read_raw(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {"fingerprints": {}, "last_alert_by_project": {}}
        data = json.loads(self.state_path.read_text(encoding="utf-8"))
        data.setdefault("fingerprints", {})
        data.setdefault("last_alert_by_project", {})
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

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
            return fingerprint in self._read_raw()["fingerprints"]

    def get_last_alert_at(self, project_id: str) -> str | None:
        with self._lock:
            return self._read_raw()["last_alert_by_project"].get(project_id)
