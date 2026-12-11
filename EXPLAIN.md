# BurnWatch Codebase & Jury Guide

## File-by-File Explanation

- `src/burnwatch/models.py`: Defines the core dataclasses (`UsageRow`, `Budget`, `Driver`, `ProjectStatus`, `Alert`) and JSON serialization helpers.
  Every module passes these typed objects instead of raw dictionaries.
- `src/burnwatch/config.py`: Holds constants for tier thresholds (`50/80/100`), `MIN_FORECAST_DAYS = 7`, retry settings, and API tokens.
  Also provides `get_project_root()` using relative `Path` traversal so no absolute paths exist.
- `src/burnwatch/usage_source.py`: Defines the `UsageSource` interface and `CsvUsageSource` (mapping to Athena over CUR Parquet in S3).
  Validates CSV headers and rows, skips bad data with counted warnings, and maps untagged rows to `unassigned`.
- `src/burnwatch/rule_store.py`: Defines `RuleStore` and `JsonRuleStore` (mapping to DynamoDB rules table).
  Validates budget updates (positive budget, ascending thresholds, valid email) and records audit history.
- `src/burnwatch/state_store.py`: Defines `StateStore` and `JsonStateStore` (mapping to DynamoDB conditional writes).
  Uses a thread-safe `put_if_absent` check so duplicate Breach Fingerprints are never alerted twice.
- `src/burnwatch/aggregator.py`: Groups validated `UsageRow` items by project and service (`product_code`).
  Provides `sum_services` to compute each project's total spend up to the `as_of` date.
- `src/burnwatch/tiers.py`: Implements actual tier classification (`OK`, `WATCH`, `WARN`, `CRIT`) and severity ordering.
  Upgrades non-CRIT projects to `FORECAST_CRIT` (`CRIT (forecast)`) when month-end forecast reaches 100%.
- `src/burnwatch/forecast.py`: Computes linear run-rate month-end spend (`spend / days_elapsed * days_in_month`).
  Returns `None` when fewer than 7 days have elapsed to avoid noisy early-month projections.
- `src/burnwatch/drivers.py`: Ranks services by spend and returns the top 3 drivers with dollar amounts and percent shares.
  Combines all remaining services into an `Other` line so driver totals equal total project spend.
- `src/burnwatch/fingerprint.py`: Computes the SHA-256 Breach Fingerprint from `project_id|billing_period|effective_tier|top_driver_name`.
  Excludes dollar amounts so rising spend in the same tier with the same #1 driver stays silent.
- `src/burnwatch/notifier.py`: Defines `Notifier` and `OutboxNotifier` (mapping to SNS + SES).
  Writes formatted email `.txt` files to `outbox/`, plus `.sms.txt` only when `sms_enabled` is true.
- `src/burnwatch/summary.py`: Writes Markdown and JSON breach reports into `summaries/` (mapping to an S3 summaries bucket).
  Allows the admin API to serve detailed breach breakdowns by summary ID.
- `src/burnwatch/dlq.py`: Persists failed project check events and error messages into `dlq/` (mapping to SQS DLQ).
  Ensures one failing project never blocks checks for the rest of the organization.
- `src/burnwatch/logger.py`: Appends structured JSON-lines records (`run_id`, `project`, `event`, `duration_ms`) to `logs/burnwatch.jsonl`.
  Maps directly to CloudWatch Logs for auditability and latency tracking.
- `src/burnwatch/handlers.py`: Implements Lambda-style `check_handler` and `config_handler`.
  Runs per-project checks in parallel with retries, exponential backoff, DLQ fallback, and state deduplication.
- `src/burnwatch/dashboard.py`: Contains the self-contained HTML/CSS/JS dashboard and writes `dashboard/index.html`.
  Uses zero external libraries so it works completely offline.
- `src/burnwatch/server.py`: Runs an `http.server` admin API with Bearer-token RBAC (`finops-token` vs `viewer-token`).
  Maps to API Gateway + Cognito + Lambda in AWS.
- `scripts/generate_sample_data.py`: Deterministically generates `data/usage_sample.csv` and `data/budgets.json` using seed `42`.
- `scripts/run_check.py`: CLI runner for `check_handler` that prints a console report and metrics line.
- `scripts/serve.py`: CLI entry point that starts the local dashboard and admin API server.
- `scripts/cost_estimate.py`: Estimates monthly AWS operating cost for `N` projects using a single transparent pricing dictionary.

---

## 10 Likely Jury Questions & Short Answers

1. **Why not just use AWS Budgets?**
   AWS Budgets is great as an account-level safety net, but it lacks per-project owner routing, ranked top-3 cost drivers in the alert, and driver-aware deduplication. BurnWatch complements AWS Budgets with actionable per-project alerts.
2. **How does the Breach Fingerprint prevent alert fatigue?**
   It hashes `project_id|billing_period|effective_tier|top_driver_name`—intentionally omitting dollar amounts. If `lab-ml` spends more tomorrow in the same tier with the same #1 driver (`EC2`), the hash matches and the alert is suppressed.
3. **When DOES a second alert fire in the same month?**
   Only when the project escalates to a higher tier (e.g., `FORECAST_CRIT` -> `CRIT`) or when a different service becomes the #1 cost driver (e.g., `EC2` -> `Data Transfer`), or when a new billing period starts.
4. **How do you prevent race conditions if two Lambdas run at once?**
   In AWS, DynamoDB `PutItem` with `ConditionExpression: attribute_not_exists(fingerprint)` is atomic. Locally, `JsonStateStore.put_if_absent` enforces the exact same contract under a thread lock.
5. **What happens if one project's check crashes?**
   `check_handler` retries that project 3 times with exponential backoff, then writes the event and error to `dlq/` (SQS DLQ) and continues checking all other projects.
6. **Why require at least 7 days (`min_forecast_days = 7`) before forecasting?**
   Extrapolating day-1 or day-2 spikes across a 30-day month creates false alarms. Waiting 7 days stabilizes the linear run-rate.
7. **How does BurnWatch handle untagged cloud resources?**
   Any CUR row with an empty `resource_tags_user_project` is grouped under `"unassigned"`, flagged in the console report and dashboard, and excluded from project budgets so unallocated spend stays visible.
8. **How much does this cost to run on AWS?**
   For 50 projects checked once a day, serverless components (Lambda, Athena over Parquet CUR, DynamoDB, SNS/SES, S3) cost well under \$1/month—verify exact numbers in the AWS Pricing Calculator.
9. **How is the admin API secured?**
   Locally, Bearer tokens map to `FinOps` (read/write) and `Viewer` (read-only) roles; `Viewer` receives `403 Forbidden` on `PUT /api/budgets/*` and `POST /api/run-check`. In AWS, Cognito User Pool groups + API Gateway authorizers enforce this, backed by least-privilege IAM and KMS.
10. **How does this scale to 500 projects?**
    Athena aggregates all 500 projects in a single SQL query over partitioned CUR Parquet files, and `check_handler` fans out per-project evaluations in parallel (locally via `ThreadPoolExecutor`, on AWS via Lambda concurrency or SQS fan-out).
