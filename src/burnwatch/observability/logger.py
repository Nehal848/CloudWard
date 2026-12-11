"""Structured JSON-lines logger (AWS: CloudWatch Logs)."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class JsonLinesLogger:
    """Thread-safe JSON-lines logger recording run_id, project, event, and duration_ms."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = Path(log_path)
        self._lock = threading.Lock()

    def log(
        self,
        run_id: str,
        project: str,
        event: str,
        duration_ms: float,
        **extra: Any,
    ) -> None:
        """Append one structured JSON log entry."""
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "project": project,
            "event": event,
            "duration_ms": round(duration_ms, 2),
        }
        if extra:
            record.update(extra)
        with self._lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
