"""Dead-letter queue writer for failed project checks (AWS: SQS DLQ)."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DeadLetterQueue:
    """Persist failed project check events and error details into dlq/."""

    def __init__(self, dlq_dir: Path) -> None:
        self.dlq_dir = Path(dlq_dir)
        self._lock = threading.Lock()

    def push(self, event: dict[str, Any], error: str) -> Path:
        """Write a DLQ JSON record and return its file path."""
        now = datetime.now(timezone.utc)
        project = str(event.get("project_id", "unknown"))
        filename = f"{now.strftime('%Y%m%dT%H%M%SZ')}_{project}.json"
        record = {
            "failed_at": now.isoformat(),
            "event": event,
            "error": error,
        }
        with self._lock:
            self.dlq_dir.mkdir(parents=True, exist_ok=True)
            out_path = self.dlq_dir / filename
            out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        return out_path
