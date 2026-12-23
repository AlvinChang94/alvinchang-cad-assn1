"""Audit trail API (staff only).

GET /audit/{kind}/{id}   kind = loan | equipment   - change history, oldest first
"""
import os

from boto3.dynamodb.conditions import Key

from common.auth import require_staff
from common.aws import dynamodb
from common.http import ApiError, handle, respond

audit = dynamodb.Table(os.environ.get("AUDIT_TABLE", "missing"))


def history(event):
    require_staff(event)
    kind, entity_id = event["pathParameters"]["kind"], event["pathParameters"]["id"]
    if kind not in ("loan", "equipment"):
        raise ApiError(400, "BAD_KIND", "kind must be loan or equipment")
    items = audit.query(KeyConditionExpression=Key("entityKey").eq(f"{kind}#{entity_id}"))["Items"]
    if not items:
        raise ApiError(404, "NOT_FOUND", "No history for this record.")
    return respond(200, {"items": items})


lambda_handler = handle({"GET /audit/{kind}/{id}": history})
