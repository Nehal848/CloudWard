export const PIPELINE_STEPS = [
  {
    num: '01', phase: '1', title: 'Collects usage data', service: 'Amazon S3 CUR Parquet',
    desc: 'The Cost and Usage Report 2.0 lands daily in a private S3 bucket as Parquet files tagged with user:Project.',
    input: 'Daily AWS Cost and Usage Report export', output: 'KMS encrypted Parquet files partitioned by billing period',
    label: 'S3 Parquet partition path', code: 's3://cloudward-cur/export/billing_period=2026-11/cur.parquet\ntag: user:Project = lab-ml',
  },
  {
    num: '02', phase: '1', title: 'Runs on a schedule', service: 'EventBridge Scheduler',
    desc: 'EventBridge Scheduler triggers a Lambda check once a day at 08:00 UTC.',
    input: 'Daily cron schedule (08:00 UTC)', output: 'Lambda invocation event',
    label: 'EventBridge Scheduler rule', code: '{\n  "schedule": "cron(0 8 * * ? *)",\n  "target": "CloudWardCheckFunction"\n}',
  },
  {
    num: '03', phase: '2', title: 'Measures spend', service: 'Lambda and Amazon Athena',
    desc: 'Lambda queries CUR Parquet through Athena using positive/credit rules, currency normalization, and line-item deduplication.',
    input: 'Partitioned CUR Parquet table', output: 'Aggregated USD totals per project, account, and service',
    label: 'Athena SQL query', code: 'SELECT COALESCE(resource_tags[\'user_project\'], \'\') AS project,\n       line_item_product_code AS service,\n       ROUND(SUM(line_item_unblended_cost), 2) AS usd\nFROM cur_v2 GROUP BY 1, 2;',
  },
  {
    num: '04', phase: '2', title: 'Applies budget rules', service: 'Amazon DynamoDB',
    desc: 'Budgets, owners, and configurable thresholds live in DynamoDB and are editable by FinOps leads.',
    input: 'Project tag (lab-ml)', output: 'Monthly budget $500, owner email, thresholds',
    label: 'DynamoDB budget item', code: '{\n  "project_id": "lab-ml",\n  "monthly_budget": 500,\n  "owner_email": "maya.lin@example.edu",\n  "thresholds": [50, 80, 100]\n}',
  },
  {
    num: '05', phase: '2', title: 'Finds the tier', service: 'Tier Evaluator',
    desc: 'Budget utilization maps to OK (<50%), WATCH (>=50%), WARN (>=80%), and CRIT (>=100%).',
    input: 'Actual spend $412 and budget $500', output: '82.4% utilization mapped to WARN actual tier',
    label: 'Tier evaluation', code: 'usedPct = 412 / 500 = 82.4%\n50% WATCH | 80% WARN | 100% CRIT\nactualTier = "WARN"',
  },
  {
    num: '06', phase: '2', title: 'Forecasts run rate', service: 'Linear Run-Rate Engine',
    desc: 'After >= 3 elapsed days, extrapolates month-end spend across calendar days in the billing period; forecast >= 100% triggers FORECAST_CRIT.',
    input: 'Spend $412 on Day 18 of 30', output: 'Forecast $686.67 (137.3%) -> FORECAST_CRIT',
    label: 'Forecast escalation', code: 'forecast = (412 / 18) * 30 = $686.67\nforecastPct = 137.3% >= 100%\neffectiveTier = "FORECAST_CRIT"',
  },
  {
    num: '07', phase: '3', title: 'Explains the spend', service: 'Cost Driver Ranker',
    desc: 'Ranks the top cost drivers by service and updates summaries even if a breach notification is suppressed.',
    input: 'Per-service spend for lab-ml', output: 'Ranked top three AWS services',
    label: 'Ranked cost drivers', code: '1. EC2  $236\n2. RDS  $98\n3. S3   $41',
  },
  {
    num: '08', phase: '3', title: 'Deduplicates by severity', service: 'DynamoDB State Lifecycle',
    desc: 'Separates breach identity from notification severity (DETECTED -> PENDING -> SENT) and records highest notified tier so driver shifts never cause alert spam.',
    input: 'identity = SHA256(lab-ml | 2026-11 | breach_kind)', output: 'Notifies only on new breach or higher severity tier',
    label: 'DynamoDB lifecycle state', code: 'fingerprint = SHA256("lab-ml|2026-11|forecast")\nstatus: DETECTED -> PENDING -> SENT\nhighest_notified_tier = "FORECAST_CRIT"',
  },
  {
    num: '09', phase: '3', title: 'Notifies & archives', service: 'Amazon SNS, SES, and S3',
    desc: 'SES/SNS notifies the project owner, retryable failures preserve PENDING status, and breach summaries archive to S3.',
    input: 'Owner email, forecast metrics, ranked drivers', output: 'Alert delivered (SENT) and JSON summary saved to S3',
    label: 'SES alert and S3 archive', code: '{\n  "to": "maya.lin@example.edu",\n  "display_tier": "CRIT (forecast)",\n  "driver": "EC2 $236",\n  "archive": "s3://cloudward-summaries/2026-11-18_lab-ml.json"\n}',
  },
];
