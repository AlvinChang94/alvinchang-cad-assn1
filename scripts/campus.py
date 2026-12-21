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
