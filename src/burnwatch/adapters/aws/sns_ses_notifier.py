"""Amazon SNS + SES notifier adapter."""

from __future__ import annotations

from typing import Any

from burnwatch.adapters.local.notifier_outbox import format_email_alert, format_sms_alert
from burnwatch.models import Alert
from burnwatch.ports import NotificationDeliveryError, Notifier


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

    def send(self, alert: Alert, skip_channels: set[str] | None = None) -> list[Any]:
        skip = set(skip_channels or ())
        delivered: set[str] = set()
        subject = f"[BurnWatch] {alert.project_id} is {alert.display_tier} ({alert.billing_period})"
        if "email" not in skip:
            try:
                self.ses.send_email(
                    Source=self.sender_email,
                    Destination={"ToAddresses": [alert.owner_email]},
                    Message={
                        "Subject": {"Data": subject},
                        "Body": {"Text": {"Data": format_email_alert(alert)}},
                    },
                )
                delivered.add("email")
            except Exception as exc:
                raise NotificationDeliveryError(f"SES send_email failed: {exc}", delivered_channels=delivered) from exc

        if alert.sms_enabled and self.sns_topic_arn and "sms" not in skip:
            try:
                self.sns.publish(TopicArn=self.sns_topic_arn, Message=format_sms_alert(alert))
                delivered.add("sms")
            except Exception as exc:
                raise NotificationDeliveryError(f"SNS publish failed: {exc}", delivered_channels=delivered) from exc
        return sorted(delivered)
