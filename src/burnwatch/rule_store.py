"""Budget rule store interface and JSON implementation (AWS: DynamoDB rules table)."""

from __future__ import annotations

import json
import re
import threading
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from burnwatch.models import Budget

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_budget_payload(payload: dict[str, Any]) -> None:
    """Validate budget fields; raise ValueError on invalid input."""
    if "monthly_budget" in payload:
        try:
            amount = float(payload["monthly_budget"])
        except (TypeError, ValueError) as exc:
            raise ValueError("monthly_budget must be a number") from exc
        if amount <= 0:
            raise ValueError("monthly_budget must be positive")

    if "thresholds" in payload:
        raw = payload["thresholds"]
        if not isinstance(raw, (list, tuple)) or len(raw) != 3:
            raise ValueError("thresholds must have exactly 3 values: [watch, warn, crit]")
        try:
            t0, t1, t2 = (float(raw[0]), float(raw[1]), float(raw[2]))
        except (TypeError, ValueError) as exc:
            raise ValueError("thresholds must be numeric") from exc
        if not (0 < t0 < t1 < t2):
            raise ValueError("thresholds must be strictly ascending and positive")

    if "owner_email" in payload:
        email = str(payload["owner_email"]).strip()
        if not EMAIL_PATTERN.match(email):
            raise ValueError("owner_email must be a valid email address")


class RuleStore(ABC):
    """Abstract store for project budgets and change history."""

    @abstractmethod
    def list_budgets(self) -> list[Budget]:
        """Return all configured project budgets."""

    @abstractmethod
    def get_budget(self, project_id: str) -> Budget | None:
        """Return budget for `project_id`, or None if not found."""

    @abstractmethod
    def update_budget(self, project_id: str, updates: dict[str, Any], actor: str) -> Budget:
        """Validate and apply updates to `project_id`, recording change history."""

    @abstractmethod
    def get_history(self) -> list[dict[str, Any]]:
        """Return budget change history records."""


class JsonRuleStore(RuleStore):
    """JSON-backed rule store with validation and audit history."""

    def __init__(self, json_path: Path) -> None:
        self.json_path = Path(json_path)
        self._lock = threading.Lock()

    def _read_raw(self) -> dict[str, Any]:
        if not self.json_path.exists():
            return {"budgets": [], "history": []}
        data = json.loads(self.json_path.read_text(encoding="utf-8"))
        if "budgets" not in data:
            data["budgets"] = []
        if "history" not in data:
            data["history"] = []
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        self.json_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def list_budgets(self) -> list[Budget]:
        with self._lock:
            data = self._read_raw()
            return [Budget.from_dict(item) for item in data["budgets"]]

    def get_budget(self, project_id: str) -> Budget | None:
        with self._lock:
            data = self._read_raw()
            for item in data["budgets"]:
                if item.get("project_id") == project_id:
                    return Budget.from_dict(item)
            return None

    def update_budget(self, project_id: str, updates: dict[str, Any], actor: str) -> Budget:
        validate_budget_payload(updates)
        with self._lock:
            data = self._read_raw()
            for idx, item in enumerate(data["budgets"]):
                if item.get("project_id") == project_id:
                    old_snapshot = dict(item)
                    updated = dict(item)
                    for key in ("monthly_budget", "owner_name", "owner_email", "sms_enabled", "thresholds"):
                        if key in updates:
                            updated[key] = updates[key]
                    new_budget = Budget.from_dict(updated)
                    data["budgets"][idx] = new_budget.to_dict()
                    data["history"].append(
                        {
                            "project_id": project_id,
                            "who": actor,
                            "when": datetime.now(timezone.utc).isoformat(),
                            "old": old_snapshot,
                            "new": new_budget.to_dict(),
                        }
                    )
                    self._write_raw(data)
                    return new_budget
        raise KeyError(f"Budget not found for project: {project_id}")

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._read_raw()["history"])
