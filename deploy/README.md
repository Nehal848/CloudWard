# Deploying BurnWatch to AWS (SAM)

This directory contains the AWS Serverless Application Model (SAM) template (`template.yaml`) and AWS-only dependencies (`requirements-aws.txt`). It is not required for the offline local demo.

```bash
sam build -t deploy/template.yaml
sam deploy --guided
```
