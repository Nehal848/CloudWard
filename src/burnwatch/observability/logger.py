"""Structured JSON-lines logger (AWS: CloudWatch Logs)."""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class JsonLinesLogger:
    """Thread-safe JSON-lines logger recording run_id, project, event, and duration_ms."""

    def __init__(self, log_path: Path, stream_to_stdout: bool = False) -> None:
        self.log_path = Path(log_path)
        self.stream_to_stdout = stream_to_stdout
        self._lock = threading.Lock()

    def log(
        self,
        run_id: str,
        project: str,
        event: str,
        duration_ms: float,
        **extra: Any,
    ) -> None:
        """Emit one structured JSON log entry (and write to stdout for CloudWatch when enabled)."""
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "project": project,
            "event": event,
            "duration_ms": round(duration_ms, 2),
        }
        if extra:
            record.update(extra)
        line = json.dumps(record)
        with self._lock:
            if self.stream_to_stdout:
                sys.stdout.write(line + "\n")
                sys.stdout.flush()
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
