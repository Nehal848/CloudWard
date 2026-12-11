"""Breach Fingerprint generation for alert deduplication."""

from __future__ import annotations

import hashlib


def compute_fingerprint(
    project_id: str,
    billing_period: str,
    effective_tier: str,
    top_driver_name: str,
) -> str:
    """Return SHA-256 hex digest of 'project_id|billing_period|effective_tier|top_driver_name'.

    Uses the #1 driver NAME only (never amounts) so rising spend in the same tier
    with the same #1 driver does not emit duplicate alerts.
    """
    payload = f"{project_id}|{billing_period}|{effective_tier}|{top_driver_name}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
