"""Top-N cost driver ranking with an 'Other' aggregation line."""

from __future__ import annotations

from burnwatch.config import TOP_DRIVERS_COUNT
from burnwatch.models import Driver


def compute_top_drivers(
    service_totals: dict[str, float],
    top_n: int = TOP_DRIVERS_COUNT,
) -> list[Driver]:
    """Return top `top_n` services by spend plus an 'Other' entry for the remainder."""
    total_spend = sum(service_totals.values())
    if total_spend <= 0:
        return []

    ranked = sorted(
        ((svc, amt) for svc, amt in service_totals.items() if amt > 0),
        key=lambda item: (-item[1], item[0]),
    )
    positive_total = sum(amt for _, amt in ranked)
    if positive_total <= 0:
        return []

    drivers: list[Driver] = []
    for svc, amt in ranked[:top_n]:
        drivers.append(Driver(service=svc, amount=amt, share_pct=(amt / positive_total) * 100.0))

    other_amount = sum(amt for _, amt in ranked[top_n:])
    if other_amount > 0:
        drivers.append(
            Driver(
                service="Other",
                amount=other_amount,
                share_pct=(other_amount / positive_total) * 100.0,
            )
        )
    return drivers
