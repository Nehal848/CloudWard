"""Forecast model evaluation & chronological backtesting against baseline."""

from __future__ import annotations

import calendar
import math
import statistics
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from burnwatch.config import FORECAST_MIN_BACKTEST_POINTS, MIN_FORECAST_DAYS
from burnwatch.models import UsageRow


def _calendar_window(
    train_daily: dict[date, float],
    start_date: date,
    cutoff: date,
) -> list[float]:
    """Return dense daily values (filling missing non-billable days with 0.0) over `[start_date..cutoff]`."""
    if start_date > cutoff:
        return []
    vals: list[float] = []
    cur = start_date
    while cur <= cutoff:
        vals.append(max(0.0, train_daily.get(cur, 0.0)))
        cur += timedelta(days=1)
    return vals


def _predict_linear_run_rate(
    train_daily: dict[date, float],
    cutoff: date,
) -> float:
    days_in_month = calendar.monthrange(cutoff.year, cutoff.month)[1]
    period_spend = sum(
        amt for d, amt in train_daily.items() if d.year == cutoff.year and d.month == cutoff.month and d <= cutoff
    )
    return max(0.0, (period_spend / cutoff.day) * days_in_month)


def _predict_moving_average_7d(
    train_daily: dict[date, float],
    cutoff: date,
) -> float:
    days_in_month = calendar.monthrange(cutoff.year, cutoff.month)[1]
    remaining = max(0, days_in_month - cutoff.day)
    period_spend = sum(
        amt for d, amt in train_daily.items() if d.year == cutoff.year and d.month == cutoff.month and d <= cutoff
    )
    earliest = min((d for d in train_daily if d <= cutoff), default=cutoff)
    win_start = max(earliest, cutoff - timedelta(days=6))
    recent_vals = _calendar_window(train_daily, win_start, cutoff)
    avg_daily = statistics.mean(recent_vals) if recent_vals else 0.0
    return max(0.0, period_spend + avg_daily * remaining)


def _predict_exponential_smoothing(
    train_daily: dict[date, float],
    cutoff: date,
    alpha: float = 0.35,
) -> float:
    days_in_month = calendar.monthrange(cutoff.year, cutoff.month)[1]
    remaining = max(0, days_in_month - cutoff.day)
    period_spend = sum(
        amt for d, amt in train_daily.items() if d.year == cutoff.year and d.month == cutoff.month and d <= cutoff
    )
    earliest = min((d for d in train_daily if d <= cutoff), default=None)
    if earliest is None:
        return max(0.0, period_spend)
    dense = _calendar_window(train_daily, earliest, cutoff)
    level = dense[0]
    for v in dense[1:]:
        level = alpha * v + (1.0 - alpha) * level
    return max(0.0, period_spend + level * remaining)


def _predict_seasonal_dow(
    train_daily: dict[date, float],
    cutoff: date,
) -> float | None:
    earliest = min((d for d in train_daily if d <= cutoff), default=None)
    if earliest is None or (cutoff - earliest).days + 1 < 14:
        return None
    days_in_month = calendar.monthrange(cutoff.year, cutoff.month)[1]
    period_spend = sum(
        amt for d, amt in train_daily.items() if d.year == cutoff.year and d.month == cutoff.month and d <= cutoff
    )
    win_start = max(earliest, cutoff - timedelta(days=27))
    by_dow: dict[int, list[float]] = defaultdict(list)
    cur = win_start
    all_vals: list[float] = []
    while cur <= cutoff:
        v = max(0.0, train_daily.get(cur, 0.0))
        by_dow[cur.weekday()].append(v)
        all_vals.append(v)
        cur += timedelta(days=1)
    overall_mean = statistics.mean(all_vals) if all_vals else 0.0
    dow_mean = {w: statistics.mean(vals) for w, vals in by_dow.items() if vals}

    projected_remaining = 0.0
    for day_num in range(cutoff.day + 1, days_in_month + 1):
        wd = date(cutoff.year, cutoff.month, day_num).weekday()
        projected_remaining += dow_mean.get(wd, overall_mean)
    return max(0.0, period_spend + projected_remaining)


def _error_metrics(errors: list[tuple[float, float]]) -> dict[str, Any]:
    """Compute MAE, RMSE, and MAPE from `(predicted, actual)` pairs."""
    if not errors:
        return {"points": 0, "mae": None, "rmse": None, "mape_pct": None}
    abs_errs = [abs(p - a) for p, a in errors]
    sq_errs = [(p - a) ** 2 for p, a in errors]
    mae = round(sum(abs_errs) / len(abs_errs), 2)
    rmse = round(math.sqrt(sum(sq_errs) / len(sq_errs)), 2)
    if all(a > 0 for _, a in errors):
        mape = round(sum(abs(p - a) / a * 100.0 for p, a in errors) / len(errors), 2)
    else:
        mape = None
    return {"points": len(errors), "mae": mae, "rmse": rmse, "mape_pct": mape}


def evaluate_forecast_models(
    all_rows: list[UsageRow],
    as_of: date,
    current_billing_period: str,
    min_forecast_days: int = MIN_FORECAST_DAYS,
    min_backtest_points: int = FORECAST_MIN_BACKTEST_POINTS,
) -> dict[str, Any]:
    """Backtest candidate forecast models chronologically on completed historical periods.

    All models are compared fairly on identical paired checkpoints (`d <= cutoff`).
    Never deploys an advanced model unless it strictly improves MAE without increasing RMSE.
    """
    daily_totals: dict[date, float] = defaultdict(float)
    periods_dates: dict[str, set[date]] = defaultdict(set)
    period_totals: dict[str, float] = defaultdict(float)

    for r in all_rows:
        daily_totals[r.usage_date] += r.unblended_cost
        periods_dates[r.billing_period].add(r.usage_date)
        period_totals[r.billing_period] += r.unblended_cost

    completed_periods: list[str] = []
    for bp in sorted(periods_dates.keys()):
        if bp >= current_billing_period:
            continue
        year_s, month_s = bp.split("-", 1)
        days_in_m = calendar.monthrange(int(year_s), int(month_s))[1]
        if max(d.day for d in periods_dates[bp]) >= days_in_m - 1 and len(periods_dates[bp]) >= 14:
            completed_periods.append(bp)

    raw_predictions: dict[tuple[str, date], dict[str, Any]] = {}
    for bp in completed_periods:
        year_s, month_s = bp.split("-", 1)
        yr, mo = int(year_s), int(month_s)
        actual_month_total = period_totals[bp]
        for day_k in (7, 14, 21):
            cutoff = date(yr, mo, day_k)
            train_slice = {d: v for d, v in daily_totals.items() if d <= cutoff}
            if not any(d.year == yr and d.month == mo for d in train_slice):
                continue
            raw_predictions[(bp, cutoff)] = {
                "actual": actual_month_total,
                "preds": {
                    "linear_run_rate": _predict_linear_run_rate(train_slice, cutoff),
                    "moving_average_7d": _predict_moving_average_7d(train_slice, cutoff),
                    "exponential_smoothing": _predict_exponential_smoothing(train_slice, cutoff),
                    "seasonal_dow_adjusted": _predict_seasonal_dow(train_slice, cutoff),
                },
            }

    model_names = ("linear_run_rate", "moving_average_7d", "exponential_smoothing", "seasonal_dow_adjusted")
    # Ensure all evaluated models in the common comparison use the exact same eligible checkpoints
    # when all 4 models have >= min_backtest_points common checkpoints; otherwise compare per-model
    # paired against baseline on identical checkpoints for that pair.
    common_keys = [
        k for k, v in sorted(raw_predictions.items()) if all(v["preds"][m] is not None for m in model_names)
    ]
    fair_keys = (
        common_keys
        if len(common_keys) >= min_backtest_points
        else sorted(raw_predictions.keys())
    )

    model_errors: dict[str, list[tuple[float, float]]] = {m: [] for m in model_names}
    checkpoints: list[dict[str, Any]] = []
    for bp, cutoff in fair_keys:
        entry = raw_predictions[(bp, cutoff)]
        actual = float(entry["actual"])
        for m in model_names:
            pred = entry["preds"][m]
            if pred is None:
                continue
            model_errors[m].append((pred, actual))
            checkpoints.append(
                {
                    "model": m,
                    "billing_period": bp,
                    "cutoff_date": cutoff.isoformat(),
                    "actual_total": round(actual, 2),
                    "predicted_total": round(pred, 2),
                    "abs_error": round(abs(pred - actual), 2),
                    "squared_error": round((pred - actual) ** 2, 2),
                }
            )

    curr_train = {d: v for d, v in daily_totals.items() if d <= as_of}
    curr_preds: dict[str, float | None] = {}
    if as_of.day < min_forecast_days or not any(
        d.year == as_of.year and d.month == as_of.month for d in curr_train
    ):
        for name in model_names:
            curr_preds[name] = None
    else:
        curr_preds["linear_run_rate"] = round(_predict_linear_run_rate(curr_train, as_of), 2)
        curr_preds["moving_average_7d"] = round(_predict_moving_average_7d(curr_train, as_of), 2)
        curr_preds["exponential_smoothing"] = round(_predict_exponential_smoothing(curr_train, as_of), 2)
        seas = _predict_seasonal_dow(curr_train, as_of)
        curr_preds["seasonal_dow_adjusted"] = round(seas, 2) if seas is not None else None

    models_summary: dict[str, dict[str, Any]] = {}
    for name in model_names:
        metrics = _error_metrics(model_errors[name])
        models_summary[name] = {
            **metrics,
            "current_period_forecast": curr_preds[name],
        }

    baseline_metrics = models_summary["linear_run_rate"]
    deployed_model = "linear_run_rate"
    improvement_justified = False
    selection_reason = (
        f"Retaining linear_run_rate baseline: {baseline_metrics['points']} completed backtest "
        f"checkpoint(s) available (minimum {min_backtest_points} required)."
    )

    if baseline_metrics["points"] >= min_backtest_points and baseline_metrics["mae"] is not None:
        best_name = "linear_run_rate"
        best_mae = float(baseline_metrics["mae"])
        base_rmse = float(baseline_metrics["rmse"])
        for name in ("moving_average_7d", "exponential_smoothing", "seasonal_dow_adjusted"):
            # Pairwise fair check against baseline on exact same checkpoints
            paired_keys = [
                k for k in fair_keys if raw_predictions[k]["preds"][name] is not None
            ]
            if len(paired_keys) < min_backtest_points:
                continue
            cand_m = _error_metrics(
                [(raw_predictions[k]["preds"][name], raw_predictions[k]["actual"]) for k in paired_keys]
            )
            base_m = _error_metrics(
                [(raw_predictions[k]["preds"]["linear_run_rate"], raw_predictions[k]["actual"]) for k in paired_keys]
            )
            if (
                cand_m["mae"] is not None
                and base_m["mae"] is not None
                and cand_m["rmse"] is not None
                and base_m["rmse"] is not None
                and float(cand_m["mae"]) < float(base_m["mae"])
                and float(cand_m["rmse"]) <= float(base_m["rmse"])
                and float(cand_m["mae"]) < best_mae
                and curr_preds[name] is not None
            ):
                best_name = name
                best_mae = float(cand_m["mae"])

        if best_name != "linear_run_rate":
            deployed_model = best_name
            improvement_justified = True
            selection_reason = (
                f"Selected {best_name} (MAE=${models_summary[best_name]['mae']:.2f}, RMSE=${models_summary[best_name]['rmse']:.2f}) "
                f"over linear_run_rate baseline (MAE=${baseline_metrics['mae']:.2f}, RMSE=${base_rmse:.2f}) "
                f"across {models_summary[best_name]['points']} paired chronological backtest checkpoints."
            )
        else:
            selection_reason = (
                f"Retaining linear_run_rate baseline (MAE=${baseline_metrics['mae']:.2f}, RMSE=${base_rmse:.2f}); "
                "no candidate model demonstrated lower backtest MAE without higher RMSE."
            )

    return {
        "baseline_model": "linear_run_rate",
        "deployed_model": deployed_model,
        "improvement_justified": improvement_justified,
        "selection_reason": selection_reason,
        "completed_periods_evaluated": completed_periods,
        "min_backtest_points": min_backtest_points,
        "checkpoints": checkpoints,
        "models": models_summary,
    }
