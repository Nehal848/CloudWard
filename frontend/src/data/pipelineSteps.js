export const PIPELINE_STEPS = [
  {
    num: '01', phase: '1', title: 'Collects usage data', service: 'Amazon S3 CUR Parquet',
    desc: 'The Cost and Usage Report lands daily in a private S3 bucket as Parquet files tagged with user:Project.',
    input: 'Daily AWS Cost and Usage Report export', output: 'KMS encrypted Parquet files partitioned by date',
    label: 'S3 Parquet partition path', code: 's3://cost_watch_cur/year=2026/month=12/day=18/cur.parquet\ntag: user:Project = lab_ml',
  },
  {
    num: '02', phase: '1', title: 'Runs on a schedule', service: 'EventBridge Scheduler',
    desc: 'EventBridge Scheduler triggers a Lambda check once a day.',
    input: 'Daily cron schedule (08:00 UTC)', output: 'Lambda invocation event',
    label: 'EventBridge Scheduler rule', code: '{\n  "schedule": "cron(0 8 * * ? *)",\n  "target": "cost_watch_daily_evaluator"\n}',
  },
  {
    num: '03', phase: '2', title: 'Measures spend', service: 'Lambda and Amazon Athena',
    desc: 'Lambda queries the Parquet data through Athena and totals spend per project and per service.',
    input: 'Partitioned CUR Parquet table', output: 'Aggregated USD totals per project and service',
    label: 'Athena SQL query', code: 'SELECT resource_tags_user_project AS project,\n       line_item_product_code AS service,\n       ROUND(SUM(line_item_unblended_cost), 2) AS usd\nFROM cur_parquet GROUP BY 1, 2;',
  },
  {
    num: '04', phase: '2', title: 'Applies budget rules', service: 'Amazon DynamoDB',
    desc: 'Budgets, owners, and thresholds live in DynamoDB and are configurable by team leads.',
    input: 'Project tag (lab_ml)', output: 'Monthly budget $500, owner email, thresholds',
    label: 'DynamoDB budget item', code: '{\n  "project": "lab_ml",\n  "monthlyBudgetUsd": 500,\n  "ownerEmail": "priya.nair@lab.edu",\n  "thresholds": [50, 80, 100]\n}',
  },
  {
    num: '05', phase: '2', title: 'Finds the tier', service: 'Tier Evaluator Lambda',
    desc: 'The percentage of budget used maps to a tier: 50% watch, 80% warn, 100% critical.',
    input: 'Actual spend $412 and budget $500', output: '82% utilization mapped to WARN tier',
    label: 'Tier evaluation', code: 'usedPct = 412 / 500 = 82%\n50% watch | 80% warn | 100% critical\nbaseTier = "WARN"',
  },
  {
    num: '06', phase: '2', title: 'Forecasts', service: 'Extrapolation Engine',
    desc: 'Extrapolates month end spend, such as $412 / 18 * 30 = $687. A forecast of 100% or more escalates to critical.',
    input: 'Spend $412 on Day 18 of 30', output: 'Forecast $687 (137%) escalated to CRIT',
    label: 'Forecast escalation', code: 'forecast = (412 / 18) * 30 = $687\nforecastPct = 137% >= 100%\nescalatedTier = "CRIT"',
  },
  {
    num: '07', phase: '3', title: 'Explains the spend', service: 'Cost Driver Ranker',
    desc: 'Ranks the top cost drivers, such as EC2 $236, RDS $98, and S3 $41.',
    input: 'Per service spend for lab_ml', output: 'Ranked top three AWS services',
    label: 'Ranked cost drivers', code: '1. EC2  $236\n2. RDS  $98\n3. S3   $41',
  },
  {
    num: '08', phase: '3', title: 'Alerts once', service: 'DynamoDB Conditional Write',
    desc: 'A SHA 256 breach fingerprint is saved with a DynamoDB conditional write so repeat checks send zero noise.',
    input: 'SHA256(lab_ml | 2026_12 | CRIT | EC2)', output: 'Conditional write succeeds once; duplicates suppressed',
    label: 'DynamoDB PutItem condition', code: 'ConditionExpression: "attribute_not_exists(fingerprint)"\nkey = SHA256("lab_ml|2026_12|CRIT|EC2")',
  },
  {
    num: '09', phase: '3', title: 'Notifies', service: 'Amazon SNS, SES, and S3',
    desc: 'SNS and SES send email (SMS optional) to the project owner, and a breach summary is saved to S3.',
    input: 'Owner email, forecast metrics, ranked drivers', output: 'SES email delivered and summary archived to S3',
    label: 'SES alert and S3 archive', code: '{\n  "to": "priya.nair@lab.edu",\n  "tier": "CRIT",\n  "driver": "EC2 $236",\n  "archive": "s3://cost_watch_reports/lab_ml.json"\n}',
  },
];
