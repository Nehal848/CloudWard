"""Port interfaces (ABCs) decoupling CloudWard core from local and AWS adapters."""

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

    def get_recommendation_statuses(self) -> dict[str, dict[str, Any]]:
        """Return persisted recommendation status overrides keyed by recommendation_id."""
        return {}

    def update_recommendation_status(
        self,
        recommendation_id: str,
        status: str,
        actor: str,
        note: str = "",
    ) -> dict[str, Any]:
        """Persist recommendation status (`OPEN`, `ACKNOWLEDGED`, `DISMISSED`)."""
        raise NotImplementedError


class NotificationDeliveryError(RuntimeError):
    """Raised when one or more notification channels fail during delivery."""

    def __init__(self, message: str, delivered_channels: set[str] | None = None) -> None:
        super().__init__(message)
        self.delivered_channels: set[str] = set(delivered_channels or ())


class StateStore(ABC):
    """Abstract deduplication and notification-lifecycle state store."""

    @abstractmethod
    def put_if_absent(self, fingerprint: str, metadata: dict[str, Any]) -> bool:
        """Atomically record `fingerprint` if absent; return True if written, False if duplicate."""

    @abstractmethod
    def exists(self, fingerprint: str) -> bool:
        """Return True if `fingerprint` has already been recorded."""

    @abstractmethod
    def get_last_alert_at(self, project_id: str) -> str | None:
        """Return ISO timestamp of the most recent alert for `project_id`, if any."""

    @abstractmethod
    def get_breach_state(self, breach_id: str) -> dict[str, Any] | None:
        """Return persisted breach/notification lifecycle state for `breach_id`, if any."""

    @abstractmethod
    def begin_notification(
        self,
        breach_id: str,
        project_id: str,
        billing_period: str,
        effective_tier: str,
        severity: int,
        alert_id: str,
        now_iso: str,
        context: dict[str, Any],
        lease_seconds: int = 120,
    ) -> dict[str, Any]:
        """Atomically transition DETECTED -> PENDING if severity > highest_sent_severity or retryable."""

    @abstractmethod
    def mark_notification_failed(
        self,
        breach_id: str,
        error: str,
        now_iso: str,
        delivered_channels: set[str] | None = None,
    ) -> dict[str, Any]:
        """Record delivery failure while keeping notification state PENDING and retryable."""

    @abstractmethod
    def mark_notification_sent(
        self,
        breach_id: str,
        alert_id: str,
        effective_tier: str,
        severity: int,
        now_iso: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Atomically transition PENDING -> SENT and advance highest_sent_severity."""

    @abstractmethod
    def update_breach_context(
        self,
        breach_id: str,
        context: dict[str, Any],
        now_iso: str,
    ) -> None:
        """Update latest spend/drivers context without altering notification severity."""


class Notifier(ABC):
    """Abstract alert delivery channel."""

    @abstractmethod
    def send(self, alert: Alert, skip_channels: set[str] | None = None) -> list[Any]:
        """Deliver `alert` (skipping already-delivered channels) and return references/paths."""


class SummaryWriter(ABC):
    """Abstract breach summary writer."""

    @abstractmethod
    def write(
        self,
        alert: Alert,
        forecast_method: str,
        freshness: dict[str, Any] | None = None,
    ) -> tuple[Any, Any]:
        """Persist JSON and Markdown summaries for `alert`."""

    @abstractmethod
    def read(self, summary_id: str) -> dict[str, Any] | None:
        """Load a summary by ID, or return None if not found."""


class FailureQueue(ABC):
    """Abstract dead-letter queue for failed project checks."""

    @abstractmethod
    def push(self, event: dict[str, Any], error: str) -> Any:
        """Record a failed event and error message."""
