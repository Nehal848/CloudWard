"""Central configuration constants for CloudWard."""

from pathlib import Path

# Default tier thresholds (percent of monthly budget)
DEFAULT_THRESHOLDS: tuple[float, float, float] = (50.0, 80.0, 100.0)

# Minimum elapsed days in the billing period before computing a linear forecast
MIN_FORECAST_DAYS: int = 7

# Number of top cost drivers to show before grouping the rest into "Other"
TOP_DRIVERS_COUNT: int = 3

# Project ID used for untagged CUR rows
UNASSIGNED_PROJECT: str = "unassigned"

# Billing data freshness lag thresholds (days between as_of and latest usage_date)
FRESHNESS_CURRENT_MAX_LAG_DAYS: int = 1
FRESHNESS_DELAYED_MAX_LAG_DAYS: int = 3

# Phase 4 Cost Intelligence defaults (all optional / non-breaking)
ANOMALY_MIN_BASELINE_DAYS: int = 7
ANOMALY_Z_THRESHOLD: float = 2.5
ANOMALY_MIN_PCT_DEVIATION: float = 50.0
ANOMALY_MIN_DOLLAR_DELTA: float = 10.0
ANOMALY_COOLDOWN_DAYS: int = 7
FORECAST_MIN_BACKTEST_POINTS: int = 2

# Retry settings for per-project check resilience
MAX_RETRIES: int = 3
RETRY_BASE_DELAY_SECONDS: float = 0.01

# Thread pool size for parallel per-project checks
MAX_WORKERS: int = 4

# Local Cognito-style Bearer tokens -> role & user identity
API_TOKENS: dict[str, dict[str, str]] = {
    "finops-token": {"role": "FinOps", "user": "finops-admin"},
    "viewer-token": {"role": "Viewer", "user": "viewer-user"},
}


def get_project_root() -> Path:
    """Return the repository root directory using relative path traversal."""
    return Path(__file__).resolve().parent.parent.parent
