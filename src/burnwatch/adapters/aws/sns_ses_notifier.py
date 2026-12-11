"""Amazon SNS + SES notifier adapter."""

from __future__ import annotations

from typing import Any

from burnwatch.adapters.local.notifier_outbox import format_email_alert, format_sms_alert
from burnwatch.models import Alert
from burnwatch.ports import Notifier


class SnsSesNotifier(Notifier):
    """Deliver email via Amazon SES and optional SMS via Amazon SNS."""

    def __init__(
        self,
        sender_email: str,
        sns_topic_arn: str,
        ses_client: Any = None,
        sns_client: Any = None,
    ) -> None:
        self.sender_email = sender_email
        self.sns_topic_arn = sns_topic_arn
        if ses_client is None or sns_client is None:
            import boto3

            ses_client = ses_client or boto3.client("ses")
            sns_client = sns_client or boto3.client("sns")
        self.ses = ses_client
        self.sns = sns_client

    def send(self, alert: Alert) -> list[Any]:
        subject = f"[BurnWatch] {alert.project_id} is {alert.display_tier} ({alert.billing_period})"
        self.ses.send_email(
            Source=self.sender_email,
            Destination={"ToAddresses": [alert.owner_email]},
            Message={
                "Subject": {"Data": subject},
                "Body": {"Text": {"Data": format_email_alert(alert)}},
            },
        )
        if alert.sms_enabled and self.sns_topic_arn:
            self.sns.publish(TopicArn=self.sns_topic_arn, Message=format_sms_alert(alert))
        return []
