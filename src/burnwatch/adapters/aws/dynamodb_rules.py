"""Amazon DynamoDB rule store adapter."""

from __future__ import annotations

from typing import Any

from burnwatch.adapters.local.rules_json import validate_budget_payload
from burnwatch.models import Budget
from burnwatch.ports import RuleStore


class DynamoRuleStore(RuleStore):
    """Amazon DynamoDB-backed project budget rule store."""

    def __init__(self, table_name: str, resource: Any = None) -> None:
        if resource is None:
            import boto3

            resource = boto3.resource("dynamodb")
        self.table = resource.Table(table_name)

    def list_budgets(self) -> list[Budget]:
        items = self.table.scan().get("Items", [])
        return [
            Budget.from_dict(item)
            for item in items
            if not str(item.get("project_id", "")).startswith("_")
        ]

    def get_budget(self, project_id: str) -> Budget | None:
        item = self.table.get_item(Key={"project_id": project_id}).get("Item")
        return Budget.from_dict(item) if item else None

    def update_budget(self, project_id: str, updates: dict[str, Any], actor: str) -> Budget:
        validate_budget_payload(updates)
        current = self.get_budget(project_id)
        if current is None:
            raise KeyError(f"Budget not found for project: {project_id}")
        merged = current.to_dict()
        for key in ("monthly_budget", "owner_name", "owner_email", "sms_enabled", "thresholds"):
            if key in updates:
                merged[key] = updates[key]
        new_budget = Budget.from_dict(merged)
        self.table.put_item(Item=new_budget.to_dict())
        return new_budget

    def get_history(self) -> list[dict[str, Any]]:
        return []
