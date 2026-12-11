# CloudWard AWS Architecture Mapping

AWS Budgets remains the account-level safety net; CloudWard adds per-project owners, ranked cost drivers, month-end forecasting, and severity-watermarked de-duplicated alerts.

## Component Mapping

| Local Component | AWS Service | Why Chosen Over Alternative |
|---|---|---|
| `scripts/run_check.py` schedule | **Amazon EventBridge Scheduler** | Serverless UTC cron (`cron(0 8 * * ? *)`) with retry policy and SQS DLQ; avoids an always-on EC2 instance. |
| `handlers.py` (`check_handler`, `api_handler`) | **AWS Lambda** | Pay-per-run compute with separate least-privilege IAM roles and reserved concurrency (`1` for `CheckFunction`). |
| `usage_csv.py` (`CsvUsageSource`) | **Amazon Athena + AWS Glue** over CUR 2.0 Parquet in **S3** | Serverless SQL with `billing_period` partition projection and 45s query timeout/cancellation; no DB cluster to manage. |
| `rules_json.py` (`JsonRuleStore`) | **Amazon DynamoDB** (`RulesTable`) | KMS-encrypted, PITR-enabled table storing budgets and `_history#` audit entries. |
| `state_json.py` (`JsonStateStore`) | **Amazon DynamoDB** (`StateTable` + `ProjectPeriodIndex` GSI) | Atomic conditional writes (`DETECTED -> PENDING -> SENT`) prevent race conditions and preserve retry state. |
| `notifier_outbox.py` (`OutboxNotifier`) | **Amazon SNS + Amazon SES** | Native pub/sub SMS (`AlertsTopic`) and email (`ses:SendEmail` constrained by `ses:FromAddress`) with partial-failure tracking. |
| `summary_files.py` (`FileSummaryWriter`) | **Amazon S3** (`SummariesBucket`) | KMS-encrypted, TLS-only object storage for Markdown/JSON breach summaries and `status/latest_status.json`. |
| `dlq_files.py` (`FileFailureQueue`) | **Amazon SQS DLQ** (`DeadLetterQueue`) | KMS-encrypted, 14-day retention queue capturing project, Lambda `OnFailure`, and EventBridge failures. |
| `logger.py` (`JsonLinesLogger`) | **Amazon CloudWatch Logs + Alarms** | Structured JSON logs streamed to KMS-encrypted 30-day log groups with metric filters and 7 CloudWatch alarms. |
| `server.py` + `web/` | **CloudFront (OAC) + S3 + API Gateway HTTP API + Cognito** | HTTPS SPA delivery with zero embedded secrets, strict CORS, JWT validation, and backend `FinOps`/`Viewer` group RBAC. |
| Security & Audit | **IAM + KMS CMK + S3 Public Access Block + CloudTrail** | Customer-managed KMS key with rotation, `SecureTransport` S3 policies, least-privilege roles, and CloudTrail API auditability. |

## Architecture Flow

```mermaid
flowchart LR
    CUR["AWS Data Exports (CUR 2.0 Parquet)"] --> S3CUR["S3 CUR Bucket (KMS + TLS)"]
    EB["EventBridge Scheduler (08:00 UTC)"] --> LCheck["Lambda: CheckFunction"]
    LCheck --> Athena["Athena + Glue (Partition Pruned)"]
    Athena --> S3CUR
    LCheck --> DDBRules["DynamoDB: RulesTable"]
    LCheck --> DDBState["DynamoDB: StateTable (Atomic Lifecycle)"]
    LCheck -->|New Escalation| Notif["SNS (SMS) + SES (Email)"]
    LCheck -->|Summaries & Status| S3Sum["S3: SummariesBucket"]
    LCheck -->|After Retries / Failure| DLQ["SQS DeadLetterQueue"]
    EB -->|Missed/Failed| DLQ
    LCheck --> CW["CloudWatch Logs & Alarms"]
    CF["CloudFront (HTTPS + OAC)"] --> S3Web["S3: DashboardBucket"]
    CF -->|JWT Bearer| APIGW["API Gateway (Cognito Authorizer)"]
    APIGW --> LApi["Lambda: ApiFunction (RBAC)"]
    LApi --> DDBRules
    LApi --> S3Sum
    LApi -->|POST /api/run-check| LCheck
```
