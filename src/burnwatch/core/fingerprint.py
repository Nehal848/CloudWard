"""Breach identity and notification fingerprinting for BurnWatch."""

from __future__ import annotations

import hashlib


def compute_breach_id(project_id: str, billing_period: str) -> str:
    """Return SHA-256 hex digest of 'project_id|billing_period'.

    Separates stable breach identity (per project and billing period) from
    notification severity and cost drivers.
    """
    payload = f"{project_id}|{billing_period}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_fingerprint(
    project_id: str,
    billing_period: str,
    effective_tier: str | None = None,
    top_driver_name: str | None = None,
) -> str:
    """Return SHA-256 hex digest for breach/notification identity.

    Intentionally excludes `top_driver_name` and dollar amounts so rising spend
    or driver shifts at the same or lower severity do not trigger duplicate alerts.
    When `effective_tier` is provided, distinguishes tier identities (such as
    `FORECAST_CRIT` vs `CRIT`); otherwise returns the project+period breach ID.
    """
    _ = top_driver_name  # Ignored by design to decouple driver changes from alert identity.
    if effective_tier:
        payload = f"{project_id}|{billing_period}|{effective_tier}"
    else:
        payload = f"{project_id}|{billing_period}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
