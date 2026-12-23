"""Notification preferences.

GET /me/preferences   - categories followed and email subscription status
PUT /me/preferences   - {"categories": [...]} - updates the SNS filter policy
"""
from common.auth import get_user
from common.aws import CATEGORIES
from common.http import ApiError, body_json, handle, respond
from common.subscriptions import ensure_subscription, get_prefs, subscription_status


def view(prefs: dict, user) -> dict:
    return {"email": user.email, "categories": prefs.get("categories", []),
            "subscription": subscription_status(prefs.get("subscriptionArn")), "allCategories": CATEGORIES}


def get_preferences(event):
    user = get_user(event)
    return respond(200, view(get_prefs(user.user_id), user))


def put_preferences(event):
    user = get_user(event)
    cats = body_json(event).get("categories", [])
    if not isinstance(cats, list) or any(c not in CATEGORIES for c in cats):
        raise ApiError(400, "BAD_CATEGORY", f"categories must be a list drawn from: {', '.join(CATEGORIES)}")
    return respond(200, view(ensure_subscription(user, cats), user))


lambda_handler = handle({
    "GET /me/preferences": get_preferences,
    "PUT /me/preferences": put_preferences,
})
