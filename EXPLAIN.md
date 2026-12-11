# BurnWatch Codebase & Jury Guide

## File-by-File Explanation

- `src/burnwatch/models.py`: Defines the core dataclasses (`UsageRow`, `Budget`, `Driver`, `ProjectStatus`, `Alert`) and JSON serialization helpers.
- `src/burnwatch/config.py`: Holds thresholds (`50/80/100`), `MIN_FORECAST_DAYS = 7`, retry settings, API tokens, and `get_project_root()`.
- `src/burnwatch/ports.py`: Defines the abstract port interfaces (`UsageSource`, `RuleStore`, `StateStore`, `Notifier`, `SummaryWriter`, `FailureQueue`).
- `src/burnwatch/bootstrap.py`: Single switch (`BURNWATCH_BACKEND=local|aws`) wiring either local adapters or AWS adapters.
- `src/burnwatch/__main__.py`: CLI entry point supporting `python -m burnwatch check` and `python -m burnwatch serve`.
- `src/burnwatch/core/aggregator.py`: Pure aggregation of `UsageRow` items per project and per service.
- `src/burnwatch/core/tiers.py`: Pure tier classification (`OK`, `WATCH`, `WARN`, `FORECAST_CRIT`, `CRIT`) and severity ordering.
- `src/burnwatch/core/forecast.py`: Pure linear run-rate month-end forecast gated by `MIN_FORECAST_DAYS = 7`.
- `src/burnwatch/core/drivers.py`: Ranks top-3 cost drivers and aggregates the remainder into `Other`.
- `src/burnwatch/core/fingerprint.py`: Computes SHA-256 breach identity (`project_id|billing_period`) separated from severity and cost drivers.
- `src/burnwatch/adapters/local/*`: Local offline adapters (`usage_csv.py`, `rules_json.py`, `state_json.py`, `notifier_outbox.py`, `summary_files.py`, `dlq_files.py`) writing to `outputs/`.
- `src/burnwatch/adapters/aws/*`: AWS adapters (`athena_usage.py`, `dynamodb_rules.py`, `dynamodb_state.py`, `sns_ses_notifier.py`, `s3_summary.py`, `sqs_dlq.py`) using `boto3` when `BURNWATCH_BACKEND=aws`.
- `src/burnwatch/observability/logger.py`: Thread-safe JSON-lines logger (`outputs/logs/burnwatch.jsonl` / CloudWatch Logs).
- `src/burnwatch/app/handlers.py`: Lambda-style `check_handler` (thread pool + 3x retries + DLQ) and `config_handler`.
- `src/burnwatch/app/server.py`: `http.server` admin API with Bearer-token RBAC (`finops-token` / `viewer-token`) serving `web/`.
- `src/burnwatch/web/`: Dashboard assets (`index.html`, `styles.css`, `app.js`), also bundled into `outputs/dashboard/index.html`.
- `scripts/`: `generate_sample_data.py`, `run_check.py`, `serve.py`, `cost_estimate.py`, and `demo.py`.
- `deploy/`: `template.yaml`, `requirements-aws.txt`, and `README.md` for AWS SAM deployment.

See [docs/jury_qa.md](docs/jury_qa.md) for the 10 jury Q&A answers.
