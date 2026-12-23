"""Cognito user pool triggers.

pre_sign_up       - self sign-up is only allowed for school email domains.
                    Accounts created by an administrator (staff) are allowed.
post_confirmation - every self-registered user joins the "students" group.
                    Staff are promoted only by an administrator script, so
                    nobody can give themselves staff rights.
"""
import logging
import os

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)
idp = boto3.client("cognito-idp")
ALLOWED = [d.strip().lower() for d in os.environ.get("ALLOWED_EMAIL_DOMAINS", "").split(",") if d.strip()]


def domain_allowed(email: str) -> bool:
    domain = email.rsplit("@", 1)[-1].lower()
    return any(domain == d or domain.endswith("." + d) for d in ALLOWED)


def pre_sign_up(event, context):
    email = event["request"]["userAttributes"].get("email", "")
    if event["triggerSource"] == "PreSignUp_AdminCreateUser":
        return event
    if not domain_allowed(email):
        logger.info("sign-up refused", extra={"domain": email.rsplit("@", 1)[-1]})
        raise Exception(f"Please sign up with your school email address ({', '.join(ALLOWED)}).")
    return event


def post_confirmation(event, context):
    if event["triggerSource"] == "PostConfirmation_ConfirmSignUp":
        idp.admin_add_user_to_group(UserPoolId=event["userPoolId"], Username=event["userName"], GroupName="students")
        logger.info("added to students", extra={"user": event["userName"]})
    return event
