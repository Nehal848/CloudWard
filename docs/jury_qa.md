# CloudWard Jury Q&A

1. **Why not just use AWS Budgets?**
   AWS Budgets is great as an account-level safety net, but it lacks per-project owner routing, ranked top-3 cost drivers in the alert, and driver-aware deduplication. CloudWard complements AWS Budgets with actionable per-project alerts.
2. **How does the Breach Fingerprint prevent alert fatigue?**
   Breach identity hashes `project_id|billing_period` and tracks `highest_sent_severity` per project and billing period. Rising spend or #1 driver shifts at the same or lower severity update the breach summary without generating duplicate notifications.
3. **When DOES a second alert fire in the same month?**
   Only when the project escalates to a higher severity tier (e.g., `WATCH` -> `WARN`, `WARN` -> `FORECAST_CRIT`, or `FORECAST_CRIT` -> `CRIT`) or when a new billing period starts.
4. **How do you prevent race conditions and lost alerts if Lambdas fail or run concurrently?**
   `StateStore` enforces a `DETECTED -> PENDING -> SENT` lifecycle. In AWS, DynamoDB `PutItem` and `UpdateItem` with `ConditionExpression` atomically claim a `PENDING` lease; locally, `JsonStateStore` enforces the same contract under a file-scoped thread lock. If SNS/SES fails, the state stays `PENDING` with delivered channel flags (`email_sent`, `sms_sent`) so retries never drop alerts or duplicate an already-sent email.
5. **What happens if one project's check crashes?**
   `check_handler` retries that project 3 times with exponential backoff, then writes the event and error to `outputs/dlq/` (SQS DLQ) and continues checking all other projects.
6. **Why require at least 7 days (`min_forecast_days = 7`) before forecasting?**
   Extrapolating day-1 or day-2 spikes across a 30-day month creates false alarms. Waiting 7 days stabilizes the linear run-rate.
7. **How does CloudWard handle untagged cloud resources?**
   Any CUR row with an empty `resource_tags_user_project` is grouped under `"unassigned"`, flagged in the console report and dashboard, and excluded from project budgets.
8. **How much does this cost to run on AWS?**
   For 50 projects checked once a day, serverless components (Lambda, Athena over Parquet CUR, DynamoDB, SNS/SES, S3) cost well under \$1/month-verify exact numbers in the AWS Pricing Calculator.
9. **How is the admin API secured?**
   Locally, Bearer tokens map to `FinOps` (read/write) and `Viewer` (read-only) roles; `Viewer` receives `403 Forbidden` on `PUT /api/budgets/*` and `POST /api/run-check`. In AWS, Cognito User Pool groups + API Gateway authorizers enforce this, backed by least-privilege IAM and KMS.
10. **How does this scale to 500 projects?**
    Athena aggregates all 500 projects in a single SQL query over partitioned CUR Parquet files, and `check_handler` fans out per-project evaluations in parallel.
