"""Aggregate usage rows into per-project and per-service spend totals."""

from __future__ import annotations

from collections import defaultdict

from burnwatch.models import UsageRow


def aggregate_spend(rows: list[UsageRow]) -> dict[str, dict[str, float]]:
    """Return nested mapping `{project_id: {product_code: total_cost}}`."""
    totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in rows:
        totals[row.project_id][row.product_code] += row.unblended_cost
    return {project: dict(services) for project, services in totals.items()}


def sum_services(service_totals: dict[str, float]) -> float:
    """Return total spend across all services for one project."""
    return round(sum(service_totals.values()), 6)
