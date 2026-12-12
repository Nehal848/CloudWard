"""JSON budget rule store adapter (AWS: DynamoDB rules table)."""

from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from burnwatch.adapters.local.state_json import _get_lock
from burnwatch.core.tiers import validate_thresholds
from burnwatch.models import Budget
from burnwatch.ports import RuleStore

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_budget_payload(payload: dict[str, Any]) -> None:
    """Validate budget fields; raise ValueError on invalid input."""
    if "monthly_budget" in payload:
        try:
            amount = float(payload["monthly_budget"])
        except (TypeError, ValueError) as exc:
            raise ValueError("monthly_budget must be a number") from exc
        if not math.isfinite(amount) or amount <= 0:
            raise ValueError("monthly_budget must be positive")

    if "thresholds" in payload:
        raw = payload["thresholds"]
        if not isinstance(raw, (list, tuple)) or len(raw) != 3:
            raise ValueError("thresholds must have exactly 3 values: [watch, warn, crit]")
        try:
            t0, t1, t2 = (float(raw[0]), float(raw[1]), float(raw[2]))
        except (TypeError, ValueError) as exc:
            raise ValueError("thresholds must be numeric") from exc
        validate_thresholds((t0, t1, t2))

    if "owner_email" in payload:
        email = str(payload["owner_email"]).strip()
        if not EMAIL_PATTERN.match(email):
            raise ValueError("owner_email must be a valid email address")


class JsonRuleStore(RuleStore):
    """JSON-backed rule store with validation and audit history."""

    def __init__(self, json_path: Path) -> None:
        self.json_path = Path(json_path)
        self._lock = _get_lock(self.json_path)

    def _read_raw(self) -> dict[str, Any]:
        if not self.json_path.exists():
            return {"budgets": [], "history": []}
        data = json.loads(self.json_path.read_text(encoding="utf-8"))
        data.setdefault("budgets", [])
        data.setdefault("history", [])
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.json_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_path, self.json_path)

    def list_budgets(self) -> list[Budget]:
        with self._lock:
            return [Budget.from_dict(item) for item in self._read_raw()["budgets"]]

    def get_budget(self, project_id: str) -> Budget | None:
        with self._lock:
            for item in self._read_raw()["budgets"]:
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

    def create_budget(self, payload: dict[str, Any], actor: str) -> Budget:
        project_id = str(payload.get("project_id") or "").strip()
        if not project_id:
            raise ValueError("project_id is required")
        if "monthly_budget" not in payload:
            raise ValueError("monthly_budget is required")
        validate_budget_payload(payload)
        with self._lock:
            data = self._read_raw()
            for item in data["budgets"]:
                if item.get("project_id") == project_id:
                    raise FileExistsError(f"Budget rule already exists for project: {project_id}")
            new_budget = Budget.from_dict(
                {
                    "project_id": project_id,
                    "monthly_budget": payload["monthly_budget"],
                    "owner_name": payload.get("owner_name", ""),
                    "owner_email": payload.get("owner_email", ""),
                    "sms_enabled": bool(payload.get("sms_enabled", False)),
                    "thresholds": payload.get("thresholds", [50, 80, 100]),
                }
            )
            data["budgets"].append(new_budget.to_dict())
            data["history"].append(
                {
                    "project_id": project_id,
                    "who": actor,
                    "when": datetime.now(timezone.utc).isoformat(),
                    "old": None,
                    "new": new_budget.to_dict(),
                }
            )
            self._write_raw(data)
            return new_budget

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._read_raw()["history"])

    def get_recommendation_statuses(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(self._read_raw().get("recommendation_statuses") or {})

    def update_recommendation_status(
        self,
        recommendation_id: str,
        status: str,
        actor: str,
        note: str = "",
    ) -> dict[str, Any]:
        normalized = str(status).upper().strip()
        if normalized not in ("OPEN", "ACKNOWLEDGED", "DISMISSED"):
            raise ValueError("status must be one of: OPEN, ACKNOWLEDGED, DISMISSED")
        with self._lock:
            data = self._read_raw()
            statuses = data.setdefault("recommendation_statuses", {})
            entry = {
                "recommendation_id": recommendation_id,
                "status": normalized,
                "updated_by": actor,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "note": note,
            }
            statuses[recommendation_id] = entry
            self._write_raw(data)
            return dict(entry)
