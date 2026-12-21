"""Notifications through Amazon SNS.

SES is not available in the Learner Lab, so every message goes through SNS:
  * USER topic  - each user has ONE email subscription whose filter policy
                  selects messages addressed to them (recipient = their Cognito
                  sub) OR new-item messages in categories they follow.
  * STAFF topic - overdue alerts; staff subscribe their email.
SNS does the fan-out and the filtering, so no code loops over subscribers.
"""
import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
sns = boto3.client("sns")
USER_TOPIC_ARN = os.environ.get("USER_TOPIC_ARN", "")
STAFF_TOPIC_ARN = os.environ.get("STAFF_TOPIC_ARN", "")
SITE_URL = os.environ.get("SITE_URL", "")


def _attrs(**kv) -> dict:
    return {k: {"DataType": "String", "StringValue": str(v)} for k, v in kv.items()}


def _publish(topic: str, subject: str, message: str, attrs: dict) -> str | None:
    try:
        msg_id = sns.publish(TopicArn=topic, Subject=subject[:99], Message=message, MessageAttributes=attrs)["MessageId"]
        logger.info("notification", extra={"topic": topic.rsplit(":", 1)[-1], "subject": subject, "attrs": {k: v["StringValue"] for k, v in attrs.items()}})
        return msg_id
    except ClientError:
        # A failed notification must never undo or block the loan change itself.
        logger.exception("notification failed", extra={"subject": subject})
        return None


def to_user(user_id: str, kind: str, subject: str, message: str) -> str | None:
    footer = f"\n\nView your loans: {SITE_URL}/my-loans.html" if SITE_URL else ""
    return _publish(USER_TOPIC_ARN, subject, message + footer, _attrs(recipient=user_id, type=kind))


def to_staff(kind: str, subject: str, message: str) -> str | None:
    footer = f"\n\nStaff dashboard: {SITE_URL}/staff.html" if SITE_URL else ""
    return _publish(STAFF_TOPIC_ARN, subject, message + footer, _attrs(type=kind, audience="staff"))


def new_item(category: str, subject: str, message: str) -> str | None:
    footer = f"\n\nSee it in the catalogue: {SITE_URL}/catalogue.html?category={category.replace(' ', '%20')}" if SITE_URL else ""
    return _publish(USER_TOPIC_ARN, subject, message + footer, _attrs(category=category, type="new_item"))


def filter_policy(user_id: str, categories: list) -> str:
    personal = {"recipient": [user_id]}
    if not categories:
        return json.dumps(personal)
    return json.dumps({"$or": [personal, {"type": ["new_item"], "category": sorted(categories)}]})
