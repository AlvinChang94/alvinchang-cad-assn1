"""DynamoDB Stream consumers (event-driven, no polling code of our own).

new_item_handler - Equipment stream, INSERT only (filtered by the event source
                   mapping): publish a "new item" message with a category
                   attribute; SNS delivers it to users who follow that category.
audit_handler    - Equipment and Loans streams: write an append-only audit
                   record (who, what, before, after, when) for every change.

Both report partial batch failures, so one bad record is retried on its own
(and finally sent to the dead-letter queue) without blocking the rest.
"""
import datetime as dt
import logging
import os

from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

from common import notify
from common.aws import dynamodb

logger = logging.getLogger()
logger.setLevel(logging.INFO)
audit = dynamodb.Table(os.environ.get("AUDIT_TABLE", "missing"))
_des = TypeDeserializer()
AUDIT_DAYS = 365


def _image(record: dict, which: str) -> dict:
    raw = record["dynamodb"].get(which) or {}
    return {k: _des.deserialize(v) for k, v in raw.items()}


def new_item_handler(event, context):
    failures = []
    for rec in event["Records"]:
        try:
            item = _image(rec, "NewImage")
            if item.get("equipmentId", "").startswith("zz-") or item.get("name", "").startswith("ZZ "):
                continue  # automated test items: do not alert real users
            notify.new_item(item["category"], f"New in {item['category']}: {item['name']}",
                            f"A new item has been added to the {item['category']} category:\n\n"
                            f"{item['name']}\n{item.get('description', '')}\n\nUnits available: {item.get('totalUnits')}")
        except Exception:  # noqa: BLE001
            logger.exception("new item notification failed")
            failures.append({"itemIdentifier": rec["dynamodb"]["SequenceNumber"]})
    return {"batchItemFailures": failures}


def _summary(kind: str, event_name: str, old: dict, new: dict) -> str:
    if kind == "loan":
        if event_name == "INSERT":
            return f"Loan requested ({new.get('equipmentName')})"
        if event_name == "REMOVE":
            return "Loan record deleted"
        if old.get("loanStatus") != new.get("loanStatus"):
            return f"Status {old.get('loanStatus')} -> {new.get('loanStatus')}"
        if new.get("reminderSentAt") and not old.get("reminderSentAt"):
            return "Due-date reminder sent"
        return "Loan updated"
    if event_name == "INSERT":
        return f"Equipment added: {new.get('name')} ({new.get('totalUnits')} units)"
    if event_name == "REMOVE":
        return f"Equipment deleted: {old.get('name')}"
    changes = []
    for field in ("availableUnits", "totalUnits", "description"):
        if old.get(field) != new.get(field):
            changes.append(f"{field} {old.get(field)} -> {new.get(field)}" if field != "description" else "description edited")
    return "; ".join(changes) or "Equipment updated"


KEEP = ("loanStatus", "dueDate", "availableUnits", "totalUnits", "borrowerEmail", "equipmentName", "name")


def audit_handler(event, context):
    failures = []
    for rec in event["Records"]:
        try:
            kind = "loan" if "-loans/" in rec["eventSourceARN"] else "equipment"
            old, new = _image(rec, "OldImage"), _image(rec, "NewImage")
            entity_id = (new or old).get("loanId" if kind == "loan" else "equipmentId")
            when = dt.datetime.fromtimestamp(rec["dynamodb"]["ApproximateCreationDateTime"], dt.timezone.utc)
            audit.put_item(
                Item={
                    "entityKey": f"{kind}#{entity_id}",
                    "eventKey": f"{when.isoformat()}#{rec['eventID']}",
                    "at": when.isoformat().replace("+00:00", "Z"),
                    "eventName": rec["eventName"],
                    "actor": (new or old).get("updatedBy", "unknown"),
                    "summary": _summary(kind, rec["eventName"], old, new),
                    "before": {k: old[k] for k in KEEP if k in old},
                    "after": {k: new[k] for k in KEEP if k in new},
                    "expireAt": int(when.timestamp()) + AUDIT_DAYS * 86400,
                },
                ConditionExpression="attribute_not_exists(eventKey)",  # replayed records are written once
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                logger.exception("audit write failed")
                failures.append({"itemIdentifier": rec["dynamodb"]["SequenceNumber"]})
        except Exception:  # noqa: BLE001
            logger.exception("audit record failed")
            failures.append({"itemIdentifier": rec["dynamodb"]["SequenceNumber"]})
    return {"batchItemFailures": failures}
