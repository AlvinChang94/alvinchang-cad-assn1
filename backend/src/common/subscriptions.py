"""Per-user email subscription to the USER topic, with a filter policy that
selects the user's own reminders plus any categories they follow."""
import logging
import os

from botocore.exceptions import ClientError

from .aws import dynamodb, now_iso
from .notify import USER_TOPIC_ARN, filter_policy, sns

logger = logging.getLogger()
users = dynamodb.Table(os.environ.get("USERS_TABLE", "missing"))
# Test accounts use addresses that cannot receive email; never subscribe them.
NO_EMAIL_DOMAINS = tuple(d.strip() for d in os.environ.get("NO_EMAIL_DOMAINS", "").split(",") if d.strip())


def get_prefs(user_id: str) -> dict:
    return users.get_item(Key={"userId": user_id}).get("Item") or {"userId": user_id, "categories": []}


def subscription_status(arn: str | None) -> str:
    if not arn:
        return "none"
    if arn == "test-account":
        return "test-account"
    try:
        attrs = sns.get_subscription_attributes(SubscriptionArn=arn)["Attributes"]
        return "pending" if attrs.get("PendingConfirmation") == "true" else "confirmed"
    except ClientError:
        return "none"


def ensure_subscription(user, categories: list | None = None) -> dict:
    """Create or update the user's subscription. categories=None keeps the saved list."""
    prefs = get_prefs(user.user_id)
    cats = sorted(set(prefs.get("categories", []) if categories is None else categories))
    arn = prefs.get("subscriptionArn")
    if NO_EMAIL_DOMAINS and user.email.endswith(NO_EMAIL_DOMAINS):
        arn = "test-account"
    else:
        policy = filter_policy(user.user_id, cats)
        if arn and arn != "test-account":
            try:
                sns.set_subscription_attributes(SubscriptionArn=arn, AttributeName="FilterPolicy", AttributeValue=policy)
            except ClientError:
                logger.warning("subscription missing; re-subscribing", extra={"userId": user.user_id})
                arn = None
        if not arn or arn == "test-account":
            arn = sns.subscribe(TopicArn=USER_TOPIC_ARN, Protocol="email", Endpoint=user.email,
                                Attributes={"FilterPolicy": policy}, ReturnSubscriptionArn=True)["SubscriptionArn"]
    item = {"userId": user.user_id, "email": user.email, "categories": cats,
            "subscriptionArn": arn, "updatedAt": now_iso()}
    users.put_item(Item=item)
    return item
