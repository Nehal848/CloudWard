"""JSON alert state store adapter with conditional put (AWS: DynamoDB)."""

from __future__ import annotations

import json
import os
import threading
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
            return {"fingerprints": {}, "last_alert_by_project": {}}
        data = json.loads(self.state_path.read_text(encoding="utf-8"))
        data.setdefault("fingerprints", {})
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
            return fingerprint in self._read_raw()["fingerprints"]

    def get_last_alert_at(self, project_id: str) -> str | None:
        with self._lock:
            return self._read_raw()["last_alert_by_project"].get(project_id)
