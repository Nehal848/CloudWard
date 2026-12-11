"""Amazon DynamoDB rule store adapter."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from burnwatch.adapters.local.rules_json import validate_budget_payload
from burnwatch.models import Budget
from burnwatch.ports import RuleStore


def _to_dynamo_value(val: Any) -> Any:
    if isinstance(val, float):
        return Decimal(str(val))
    if isinstance(val, list):
        return [_to_dynamo_value(v) for v in val]
    if isinstance(val, tuple):
        return [_to_dynamo_value(v) for v in val]
    if isinstance(val, dict):
        return {k: _to_dynamo_value(v) for k, v in val.items()}
    return val


def _from_dynamo_value(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, list):
        return [_from_dynamo_value(v) for v in val]
    if isinstance(val, dict):
        return {k: _from_dynamo_value(v) for k, v in val.items()}
    return val


def _default_boto_config() -> Any:
    try:
        from botocore.config import Config

        return Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"})
    except ImportError:
        return None


class DynamoRuleStore(RuleStore):
    """Amazon DynamoDB-backed project budget rule store with audit history."""

    def __init__(self, table_name: str, resource: Any = None) -> None:
        if resource is None:
            import boto3

            cfg = _default_boto_config()
            resource = (
                boto3.resource("dynamodb", config=cfg)
                if cfg is not None
                else boto3.resource("dynamodb")
            )
        self.table = resource.Table(table_name)

    def _scan_all(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        resp = self.table.scan()
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            resp = self.table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items.extend(resp.get("Items", []))
        return [_from_dynamo_value(item) for item in items]

    def list_budgets(self) -> list[Budget]:
        return [
            Budget.from_dict(item)
            for item in self._scan_all()
            if not str(item.get("project_id", "")).startswith("_")
        ]

    def get_budget(self, project_id: str) -> Budget | None:
        if str(project_id).startswith("_"):
            return None
        item = self.table.get_item(Key={"project_id": project_id}).get("Item")
        return Budget.from_dict(_from_dynamo_value(item)) if item else None

    def update_budget(self, project_id: str, updates: dict[str, Any], actor: str) -> Budget:
        validate_budget_payload(updates)
        current = self.get_budget(project_id)
        if current is None:
            raise KeyError(f"Budget not found for project: {project_id}")
        old_snapshot = current.to_dict()
        merged = dict(old_snapshot)
        for key in ("monthly_budget", "owner_name", "owner_email", "sms_enabled", "thresholds"):
            if key in updates:
                merged[key] = updates[key]
        new_budget = Budget.from_dict(merged)
        when_iso = datetime.now(timezone.utc).isoformat()
        self.table.put_item(Item=_to_dynamo_value(new_budget.to_dict()))
        history_item = {
            "project_id": f"_history#{when_iso}#{uuid.uuid4().hex[:8]}",
            "entry_type": "history",
            "target_project_id": project_id,
            "who": actor,
            "when": when_iso,
            "old": old_snapshot,
            "new": new_budget.to_dict(),
        }
        self.table.put_item(Item=_to_dynamo_value(history_item))
        return new_budget

    def get_history(self) -> list[dict[str, Any]]:
        records = [
            {
                "project_id": item.get("target_project_id", ""),
                "who": item.get("who", ""),
                "when": item.get("when", ""),
                "old": item.get("old", {}),
                "new": item.get("new", {}),
            }
            for item in self._scan_all()
            if str(item.get("project_id", "")).startswith("_history#")
        ]
        records.sort(key=lambda r: r.get("when", ""))
        return records

    def get_recommendation_statuses(self) -> dict[str, dict[str, Any]]:
        statuses: dict[str, dict[str, Any]] = {}
        for item in self._scan_all():
            pid = str(item.get("project_id", ""))
            if pid.startswith("_rec#"):
                rec_id = pid.removeprefix("_rec#")
                statuses[rec_id] = {
                    "recommendation_id": rec_id,
                    "status": item.get("status", "OPEN"),
                    "updated_by": item.get("updated_by"),
                    "updated_at": item.get("updated_at"),
                    "note": item.get("note", ""),
                }
        return statuses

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
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = {
            "recommendation_id": recommendation_id,
            "status": normalized,
            "updated_by": actor,
            "updated_at": now_iso,
            "note": note,
        }
        self.table.put_item(
            Item=_to_dynamo_value(
                {
                    "project_id": f"_rec#{recommendation_id}",
                    "entry_type": "recommendation_status",
                    **entry,
                }
            )
        )
        return entry
