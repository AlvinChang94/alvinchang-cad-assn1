"""Shared helpers for the admin and test scripts: stack outputs and Cognito test tokens."""
import functools
import json
import pathlib
import secrets
import string

import boto3

REGION = "us-east-1"
ROOT = pathlib.Path(__file__).resolve().parents[1]
session = boto3.Session(region_name=REGION)


@functools.lru_cache
def outputs(campus: str) -> dict:
    stack = session.client("cloudformation").describe_stacks(StackName=f"cels-{campus}")["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def stream_triggers(campus: str) -> list[dict]:
    """The campus's DynamoDB-stream triggers (audit trail, new-item alerts)."""
    prefix = f":function:cels-{campus}-"
    found = []
    for page in session.client("lambda").get_paginator("list_event_source_mappings").paginate():
        found += [m for m in page["EventSourceMappings"]
                  if prefix in m["FunctionArn"] and ":dynamodb:" in m.get("EventSourceArn", "")]
    return found


def enable_stream_triggers(campus: str) -> list[str]:
    """Switch back on any stream trigger that Lambda has disabled; returns what was re-enabled.

    In Learner Lab, when a session ends the account policy denies dynamodb:DescribeStream.
    Lambda then disables the trigger for good, and it stays off after the lab restarts.
    CloudFormation does not notice (the template did not change), so deploy.py calls this.
    """
    fixed = []
    for m in stream_triggers(campus):
        if m["State"] in ("Disabled", "Disabling"):
            session.client("lambda").update_event_source_mapping(UUID=m["UUID"], Enabled=True)
            fixed.append(f"{m['FunctionArn'].split(':')[-1]} <- {m['EventSourceArn'].split('/')[1]}")
    return fixed


def random_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(20))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def ensure_user(campus: str, email: str, group: str, name: str | None = None, password: str | None = None) -> str:
    """Create (or reset) a confirmed user in a group; returns the password that was set."""
    idp = session.client("cognito-idp")
    pool = outputs(campus)["UserPoolId"]
    try:
        idp.admin_create_user(UserPoolId=pool, Username=email, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "email", "Value": email},
                                              {"Name": "email_verified", "Value": "true"},
                                              {"Name": "name", "Value": name or email.split("@")[0]}])
    except idp.exceptions.UsernameExistsException:
        pass
    password = password or random_password()
    idp.admin_set_user_password(UserPoolId=pool, Username=email, Password=password, Permanent=True)
    idp.admin_add_user_to_group(UserPoolId=pool, Username=email, GroupName=group)
    return password


def id_token(campus: str, email: str, password: str) -> str:
    out = outputs(campus)
    res = session.client("cognito-idp").admin_initiate_auth(
        UserPoolId=out["UserPoolId"], ClientId=out["ScriptsClientId"], AuthFlow="ADMIN_USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": password})
    return res["AuthenticationResult"]["IdToken"]


def test_user_token(campus: str, email: str, group: str) -> str:
    return id_token(campus, email, ensure_user(campus, email, group))


def save_local(name: str, data) -> pathlib.Path:
    """Write to .build/ (git-ignored), never to the repository."""
    path = ROOT / ".build" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path
