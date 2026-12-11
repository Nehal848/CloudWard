# Deploying CloudWard to AWS (SAM)

This directory contains the AWS Serverless Application Model (SAM) template (`template.yaml`) and AWS-only dependencies (`requirements-aws.txt`). It is not required for the offline local demo.

## 1. Build & Deploy Infrastructure

```bash
sam validate -t deploy/template.yaml --lint
sam build -t deploy/template.yaml
sam deploy --guided
```

Note the stack outputs: `ApiUrl`, `DashboardUrl`, `DashboardBucketName`, `CurBucketName`, `UserPoolId`, `UserPoolClientId`, `DeadLetterQueueUrl`, and `OpsAlarmsTopicArn`.

## 2. Deploy Static Dashboard to S3 + CloudFront

Upload `src/burnwatch/web/` assets and a runtime `config.json` (no secrets):

```bash
cat <<'EOF' > /tmp/config.json
{
  "mode": "aws",
  "apiBaseUrl": "<ApiUrl from stack outputs>"
}
EOF
aws s3 sync src/burnwatch/web/ s3://<DashboardBucketName>/ --delete
aws s3 cp /tmp/config.json s3://<DashboardBucketName>/config.json --content-type application/json
```

## 3. Account Prerequisites

1. **AWS Data Exports (CUR 2.0)**: Configure a Parquet Data Export delivering to `s3://<CurBucketName>/cur2/data/` with `BILLING_PERIOD=YYYY-MM` partitioning and `user_project` cost allocation tag activated in AWS Billing.
2. **Amazon SES**: Verify `SenderEmail` (and move out of SES sandbox or verify recipient addresses).
3. **Amazon SNS**: Subscribe operational contacts to `OpsAlarmsTopicArn` and SMS/alert subscribers to `AlertsTopic`.
4. **Amazon Cognito**: Create users in `UserPoolId` and assign each user to either `Viewer` or `FinOps` Cognito group.
5. **CloudTrail**: Ensure an account/organization CloudTrail trail is enabled for IAM, S3, DynamoDB, KMS, and API auditability.

## 4. SQS Dead-Letter Queue Recovery Procedure

Failed project checks (after 3 in-Lambda retries) and failed EventBridge/Lambda invocations land in `DeadLetterQueue`.

1. **Inspect messages** (without deleting):
   ```bash
   aws sqs receive-message --queue-url <DeadLetterQueueUrl> --max-number-of-messages 10 --visibility-timeout 60
   ```
2. **Diagnose root cause** from CloudWatch Logs (`/aws/lambda/<CheckFunction>`) filtering by the `run_id` in the message body (`event.run_id`, `event.project_id`, `event.as_of`, `error`).
3. **Replay safely** once the underlying issue (e.g., Athena permission, SES sandbox, bad budget) is fixed:
   ```bash
   aws lambda invoke --function-name <CheckFunction> --payload '{"as_of":"<YYYY-MM-DD>","period":"auto"}' out.json
   ```
   Because `StateTable` tracks `DETECTED -> PENDING -> SENT` with `email_sent`/`sms_sent` flags, replaying is idempotent and will not duplicate already-sent notifications.
4. **Delete resolved message** from the DLQ using its `ReceiptHandle`:
   ```bash
   aws sqs delete-message --queue-url <DeadLetterQueueUrl> --receipt-handle "<ReceiptHandle>"
   ```
