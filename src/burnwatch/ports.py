"""Port interfaces (ABCs) decoupling BurnWatch core from local and AWS adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from burnwatch.models import Alert, Budget, UsageRow


class UsageSource(ABC):
    """Abstract source of cloud usage line items."""

    warnings: list[str]

    @abstractmethod
    def load_usage(self, as_of: date, billing_period: str) -> list[UsageRow]:
        """Return validated usage rows for `billing_period` up to `as_of`."""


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


class Notifier(ABC):
    """Abstract alert delivery channel."""

    @abstractmethod
    def send(self, alert: Alert) -> list[Any]:
        """Deliver `alert` and return references/paths of emitted notifications."""


class SummaryWriter(ABC):
    """Abstract breach summary writer."""

    @abstractmethod
    def write(self, alert: Alert, forecast_method: str) -> tuple[Any, Any]:
        """Persist JSON and Markdown summaries for `alert`."""

    @abstractmethod
    def read(self, summary_id: str) -> dict[str, Any] | None:
        """Load a summary by ID, or return None if not found."""


class FailureQueue(ABC):
    """Abstract dead-letter queue for failed project checks."""

    @abstractmethod
    def push(self, event: dict[str, Any], error: str) -> Any:
        """Record a failed event and error message."""
