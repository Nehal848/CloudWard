# BurnWatch AWS Architecture Mapping

AWS Budgets remains the account-level safety net; BurnWatch adds per-project owners, ranked cost drivers, month-end forecasting, and de-duplicated alerts.

## Component Mapping

| Local Component | AWS Service | Why Chosen Over Alternative |
|---|---|---|
| `scripts/run_check.py` schedule | **Amazon EventBridge Scheduler** | Serverless cron with built-in retries; avoids running an always-on EC2 instance for cron. |
| `handlers.py` (`check_handler`, `config_handler`) | **AWS Lambda** | Pay-per-run compute with automatic scaling per project; no idle container or EC2 cost. |
| `usage_source.py` (`CsvUsageSource`) | **Amazon Athena + AWS Glue** over CUR Parquet in **S3** | Serverless SQL directly over Cost & Usage Report Parquet files; no database cluster to manage. |
| `rule_store.py` (`JsonRuleStore`) | **Amazon DynamoDB** (Rules table) | Single-digit ms key lookups and audit history without paying for an idle RDS instance. |
| `state_store.py` (`JsonStateStore`) | **Amazon DynamoDB** (`ConditionExpression: attribute_not_exists(fingerprint)`) | Atomic conditional puts guarantee exactly-once alert delivery without distributed locks. |
| `notifier.py` (`OutboxNotifier`) | **Amazon SNS + Amazon SES** | Native pub/sub SMS (SNS) and formatted email delivery (SES) with zero mail server ops. |
| `summary.py` (`SummaryWriter`) | **Amazon S3** (Summaries bucket) | Durable, cheap object storage for Markdown and JSON breach reports. |
| `dlq.py` (`DeadLetterQueue`) | **Amazon SQS DLQ** | Captures failed project evaluations after retries for inspection and replay. |
| `logger.py` (`JsonLinesLogger`) | **Amazon CloudWatch Logs** | Structured JSON-lines logging for run metrics, latency, and alert suppression audits. |
| `server.py` + `dashboard.py` | **API Gateway + Cognito + Lambda + CloudFront/S3** | Managed JWT/RBAC groups (`FinOps`, `Viewer`), serverless admin API, and static web hosting. |
| Token & data protection | **IAM least privilege + AWS KMS** | Scoped execution roles per Lambda and KMS encryption at rest for S3, DynamoDB, and SQS. |

## Architecture Flow

```mermaid
flowchart LR
    CUR["AWS CUR (Parquet)"] --> S3CUR["S3 CUR Bucket"]
    EB["EventBridge Scheduler"] --> LCheck["Lambda: check_handler"]
    LCheck --> Athena["Athena + Glue"]
    Athena --> S3CUR
    LCheck --> DDBRules["DynamoDB: Rules Table"]
    LCheck --> DDBState["DynamoDB: State Table (Conditional Put)"]
    LCheck -->|New Breach| Notif["SNS (SMS) + SES (Email)"]
    LCheck -->|New Breach| S3Sum["S3: Breach Summaries"]
    LCheck -->|After 3 Retries| DLQ["SQS Dead-Letter Queue"]
    LCheck --> CW["CloudWatch Logs"]
```
