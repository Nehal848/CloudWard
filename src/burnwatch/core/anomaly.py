"""Explainable, statistical cost anomaly detection separate from budget alerts."""

from __future__ import annotations

import hashlib
import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from burnwatch.config import (
    ANOMALY_COOLDOWN_DAYS,
    ANOMALY_MIN_BASELINE_DAYS,
    ANOMALY_MIN_DOLLAR_DELTA,
    ANOMALY_MIN_PCT_DEVIATION,
    ANOMALY_Z_THRESHOLD,
    UNASSIGNED_PROJECT,
)
from burnwatch.core.finops import is_credit_or_adjustment
from burnwatch.models import UsageRow

_SEVERITY_RANK = {"MEDIUM": 1, "HIGH": 2}


def _build_daily_series(
    rows: list[UsageRow],
    max_date: date,
) -> dict[str, dict[str, dict[date, float]]]:
    """Aggregate positive daily consumption up to `max_date` per project, service, and account.

    Excludes credits/refunds (`is_credit_or_adjustment`) so negative adjustments cannot
    distort consumption baselines or trigger false spikes on subsequent normal days.
    """
    series: dict[str, dict[str, dict[date, float]]] = {
        "project": defaultdict(lambda: defaultdict(float)),
        "service": defaultdict(lambda: defaultdict(float)),
        "account": defaultdict(lambda: defaultdict(float)),
    }
    for row in rows:
        if row.usage_date > max_date:
            continue
        if is_credit_or_adjustment(row) or row.unblended_cost < 0:
            continue
        if row.project_id != UNASSIGNED_PROJECT:
            series["project"][row.project_id][row.usage_date] += row.unblended_cost
        series["service"][row.product_code][row.usage_date] += row.unblended_cost
        if row.account_id:
            series["account"][row.account_id][row.usage_date] += row.unblended_cost
    return series


def _anomaly_id(scope: str, entity_id: str, billing_period: str, target_date: date) -> str:
    payload = f"{scope}|{entity_id}|{billing_period}|{target_date.isoformat()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _robust_scale(baseline_vals: list[float], baseline_median: float) -> float:
    """Compute robust dispersion scale: 1.4826*MAD, or trimmed stdev + median floor when MAD==0."""
    mad = statistics.median([abs(v - baseline_median) for v in baseline_vals])
    scaled_mad = 1.4826 * mad
    if scaled_mad > 0:
        return scaled_mad
    # When >50% of baseline values tie at the median (MAD == 0), a single extreme
    # historical outlier must not inflate stdev and mask future spikes.
    if len(baseline_vals) >= 5:
        trimmed = sorted(baseline_vals)[1:-1]
        trimmed_std = statistics.stdev(trimmed) if len(trimmed) > 1 else 0.0
        if trimmed_std > 0:
            return trimmed_std
        # If trimmed values are all identical (e.g. single historical outlier), treat as constant baseline
        return 0.0
    return statistics.stdev(baseline_vals) if len(baseline_vals) > 1 else 0.0


def _evaluate_entity_series(
    scope: str,
    entity_id: str,
    daily_map: dict[date, float],
    target_date: date,
    billing_period: str,
    min_baseline_days: int,
    z_threshold: float,
    min_pct_deviation: float,
    min_dollar_delta: float,
) -> tuple[dict[str, Any] | None, str]:
    """Evaluate one entity on `target_date` using strictly prior observations (`d < target_date`)."""
    if target_date not in daily_map:
        return None, "no_observation_on_target_date"

    observed = daily_map[target_date]
    if observed <= 0:
        return None, "non_positive_observation"

    prior_dates = sorted(d for d in daily_map if d < target_date)
    if len(prior_dates) < min_baseline_days:
        return None, "insufficient_baseline"

    window_dates = prior_dates[-30:]
    baseline_vals = [daily_map[d] for d in window_dates]
    baseline_median = statistics.median(baseline_vals)
    baseline_mean = statistics.mean(baseline_vals)
    moving_avg_7d = statistics.mean([daily_map[d] for d in prior_dates[-7:]])

    dow = target_date.weekday()
    same_dow_vals = [daily_map[d] for d in prior_dates if d.weekday() == dow]
    dow_median = statistics.median(same_dow_vals) if len(same_dow_vals) >= 2 else None
    if dow_median is not None and dow_median > 0 and observed <= dow_median * 1.25:
        return None, "expected_recurring_weekday_pattern"

    delta = observed - baseline_median
    if delta < min_dollar_delta:
        return None, "below_min_dollar_delta"

    pct_dev = ((observed - baseline_median) / baseline_median * 100.0) if baseline_median > 0 else None
    if pct_dev is not None and pct_dev < min_pct_deviation:
        return None, "below_min_pct_deviation"

    scale = _robust_scale(baseline_vals, baseline_median)
    z_score: float | None = None
    if scale > 0:
        z_score = round((observed - baseline_median) / max(scale, 1e-6), 2)
        if z_score < z_threshold:
            return None, "below_z_threshold"
        why_detail = (
            f"Modified Z-score {z_score:.2f} >= {z_threshold:.1f} above {len(baseline_vals)}-day "
            f"baseline median (${baseline_median:.2f})"
        )
    else:
        why_detail = (
            f"Step change over constant {len(baseline_vals)}-day baseline (${baseline_median:.2f})"
        )

    severity = (
        "HIGH"
        if (
            (z_score is not None and z_score >= z_threshold * 1.6)
            or (pct_dev is not None and pct_dev >= 200.0)
            or (baseline_median == 0 and delta >= min_dollar_delta * 5)
        )
        else "MEDIUM"
    )
    pct_label = f"+{pct_dev:.1f}%" if pct_dev is not None else "above $0 baseline"
    if dow_median is not None:
        why_detail += f"; also exceeds same-weekday median (${dow_median:.2f})"

    record = {
        "anomaly_id": _anomaly_id(scope, entity_id, billing_period, target_date),
        "scope": scope,
        "entity_id": entity_id,
        "billing_period": billing_period,
        "date": target_date.isoformat(),
        "severity": severity,
        "observed_spend": round(observed, 2),
        "baseline_median": round(baseline_median, 2),
        "baseline_mean": round(baseline_mean, 2),
        "moving_avg_7d": round(moving_avg_7d, 2),
        "delta_amount": round(delta, 2),
        "pct_deviation": round(pct_dev, 1) if pct_dev is not None else None,
        "z_score": z_score,
        "baseline_days": len(baseline_vals),
        "what_changed": f"{scope} '{entity_id}' daily spend reached ${observed:.2f} vs ${baseline_median:.2f} median ({pct_label}, +${delta:.2f})",
        "where": f"{scope}={entity_id} on {target_date.isoformat()}",
        "why_flagged": why_detail,
        "evidence": {
            "baseline_days": len(baseline_vals),
            "baseline_median": round(baseline_median, 2),
            "baseline_mean": round(baseline_mean, 2),
            "moving_avg_7d": round(moving_avg_7d, 2),
            "same_weekday_median": round(dow_median, 2) if dow_median is not None else None,
            "same_weekday_samples": len(same_dow_vals),
        },
        "suggested_investigation": (
            f"Review {scope} '{entity_id}' usage on {target_date.isoformat()} in AWS Cost Explorer "
            "(usage type, autoscaling, data transfer, or new deployments) before changing infrastructure."
        ),
        "notified": True,
    }
    return record, "flagged"


def detect_anomalies(
    current_rows: list[UsageRow],
    historical_rows: list[UsageRow],
    as_of: date,
    billing_period: str,
    prior_history: list[dict[str, Any]] | None = None,
    min_baseline_days: int = ANOMALY_MIN_BASELINE_DAYS,
    z_threshold: float = ANOMALY_Z_THRESHOLD,
    min_pct_deviation: float = ANOMALY_MIN_PCT_DEVIATION,
    min_dollar_delta: float = ANOMALY_MIN_DOLLAR_DELTA,
    cooldown_days: int = ANOMALY_COOLDOWN_DAYS,
) -> dict[str, Any]:
    """Detect cost anomalies across project, service, and account scopes."""
    eligible_current = [r for r in current_rows if r.usage_date <= as_of]
    if not eligible_current:
        return {
            "enabled": True,
            "target_date": None,
            "anomalies": [],
            "active_alerts": [],
            "suppressed_by_cooldown": 0,
            "skipped_insufficient_baseline": 0,
            "recurring_patterns_filtered": 0,
            "summary": "No current-period usage records available for anomaly evaluation.",
        }

    target_date = max(r.usage_date for r in eligible_current)
    all_rows = list(historical_rows) + eligible_current
    series = _build_daily_series(all_rows, max_date=target_date)

    last_notified_by_key: dict[tuple[str, str], tuple[date, str]] = {}
    for prev in prior_history or []:
        if prev.get("notified") and prev.get("scope") and prev.get("entity_id") and prev.get("date"):
            try:
                prev_d = date.fromisoformat(str(prev["date"]))
                prev_sev = str(prev.get("severity") or "MEDIUM")
                key = (str(prev["scope"]), str(prev["entity_id"]))
                if key not in last_notified_by_key or prev_d > last_notified_by_key[key][0]:
                    last_notified_by_key[key] = (prev_d, prev_sev)
            except ValueError:
                continue

    anomalies: list[dict[str, Any]] = []
    insufficient_count = 0
    recurring_filtered = 0
    suppressed_cooldown = 0

    for scope in ("project", "service", "account"):
        for entity_id, daily_map in sorted(series[scope].items()):
            rec, reason = _evaluate_entity_series(
                scope=scope,
                entity_id=entity_id,
                daily_map=daily_map,
                target_date=target_date,
                billing_period=billing_period,
                min_baseline_days=min_baseline_days,
                z_threshold=z_threshold,
                min_pct_deviation=min_pct_deviation,
                min_dollar_delta=min_dollar_delta,
            )
            if reason == "insufficient_baseline":
                insufficient_count += 1
                continue
            if reason == "expected_recurring_weekday_pattern":
                recurring_filtered += 1
                continue
            if rec is None:
                continue

            last_info = last_notified_by_key.get((scope, entity_id))
            if last_info is not None:
                last_d, last_sev = last_info
                in_cooldown = last_d != target_date and (target_date - last_d) < timedelta(days=cooldown_days)
                escalated = _SEVERITY_RANK.get(rec["severity"], 1) > _SEVERITY_RANK.get(last_sev, 1)
                if in_cooldown and not escalated:
                    rec["notified"] = False
                    rec["suppression_reason"] = f"Within {cooldown_days}-day cooldown since {last_d.isoformat()}"
                    suppressed_cooldown += 1
                elif in_cooldown and escalated:
                    rec["escalation_override"] = True
            anomalies.append(rec)

    anomalies.sort(
        key=lambda a: (0 if a["severity"] == "HIGH" else 1, -a["delta_amount"], a["scope"], a["entity_id"])
    )

    return {
        "enabled": True,
        "target_date": target_date.isoformat(),
        "anomalies": anomalies,
        "active_alerts": [a for a in anomalies if a.get("notified", True)],
        "suppressed_by_cooldown": suppressed_cooldown,
        "skipped_insufficient_baseline": insufficient_count,
        "recurring_patterns_filtered": recurring_filtered,
        "summary": (
            f"Evaluated {target_date.isoformat()}: {len(anomalies)} anomaly(ies) detected "
            f"({recurring_filtered} recurring weekday pattern(s) filtered, "
            f"{insufficient_count} skipped due to <{min_baseline_days}d baseline)."
        ),
    }


def evaluate_anomaly_detection_quality(
    detected_keys: set[tuple[str, str, str]],
    ground_truth_keys: set[tuple[str, str, str]],
    total_evaluated_points: int,
) -> dict[str, Any]:
    """Compute precision, recall, and false-positive rate against labeled synthetic ground truth."""
    tp = len(detected_keys & ground_truth_keys)
    fp = len(detected_keys - ground_truth_keys)
    fn = len(ground_truth_keys - detected_keys)
    tn = max(0, total_evaluated_points - tp - fp - fn)
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else None
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
    fpr = round(fp / (fp + tn), 4) if (fp + tn) > 0 else 0.0
    return {
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
        "precision": precision,
        "recall": recall,
        "false_positive_rate": fpr,
    }
