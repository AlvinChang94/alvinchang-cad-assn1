"""Loan state changes that touch stock.

Every change that moves a unit (request, reject, cancel, expire, return) is ONE
DynamoDB transaction over the loan and the equipment item, guarded by
conditions. Either both writes happen or neither does, so stock and loans can
never disagree, and two people can never be given the same unit.

Allowed status moves (enforced by the ConditionExpression on the loan):
    REQUESTED -> ON_LOAN | REJECTED | CANCELLED | EXPIRED
    ON_LOAN   -> RETURNED | OVERDUE
    OVERDUE   -> RETURNED
"""
import hashlib
import random
import time

from botocore.exceptions import ClientError

from .aws import EQUIPMENT_TABLE, LOANS_TABLE, LOAN_DAYS, dynamodb, iso_in, now_iso
from .http import ApiError

client = dynamodb.meta.client  # accepts plain Python values, like the Table resource
loans = dynamodb.Table(LOANS_TABLE)
equipment = dynamodb.Table(EQUIPMENT_TABLE)

ACTIVE = ("REQUESTED", "ON_LOAN", "OVERDUE")


def make_loan_id(borrower_id: str, equipment_id: str, request_token: str) -> str:
    """Deterministic id: the same click (same token) always maps to the same loan."""
    digest = hashlib.sha256(f"{borrower_id}|{equipment_id}|{request_token}".encode()).hexdigest()
    return "L" + digest[:24]


def _reasons(exc: ClientError) -> list:
    return [r.get("Code", "None") for r in exc.response.get("CancellationReasons", [])]


def _transact(items: list) -> None:
    """TransactWriteItems with retries for TransactionConflict (another transaction
    touched the same item at the same moment). Condition failures are not retried."""
    for attempt in range(4):
        try:
            client.transact_write_items(TransactItems=items)
            return
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "TransactionCanceledException":
                raise
            if "TransactionConflict" in _reasons(exc) and "ConditionalCheckFailed" not in _reasons(exc) and attempt < 3:
                time.sleep((2 ** attempt) * 0.05 + random.random() * 0.05)  # exponential backoff + jitter
                continue
            raise


def request_loan(user, equipment_id: str, request_token: str) -> tuple[int, dict]:
    item = equipment.get_item(Key={"equipmentId": equipment_id},
                              ProjectionExpression="equipmentId, #n, category",
                              ExpressionAttributeNames={"#n": "name"}).get("Item")
    if not item:
        raise ApiError(404, "NOT_FOUND", "No such equipment.")

    now = now_iso()
    loan = {
        "loanId": make_loan_id(user.user_id, equipment_id, request_token),
        "equipmentId": equipment_id,
        "equipmentName": item["name"],      # copied so loan lists need no join
        "category": item["category"],
        "borrowerId": user.user_id,
        "borrowerEmail": user.email,
        "borrowerName": user.name,
        "requestDate": now,
        "dueDate": iso_in(days=LOAN_DAYS),  # provisional; reset when staff approve
        "loanDays": LOAN_DAYS,
        "loanStatus": "REQUESTED",
        "updatedAt": now,
        "updatedBy": user.email,
    }
    try:
        _transact([
            {"Update": {  # take one unit, only if one is left
                "TableName": EQUIPMENT_TABLE,
                "Key": {"equipmentId": equipment_id},
                "UpdateExpression": "SET availableUnits = availableUnits - :one, updatedAt = :now, updatedBy = :by",
                "ConditionExpression": "attribute_exists(equipmentId) AND availableUnits >= :one",
                "ExpressionAttributeValues": {":one": 1, ":now": now, ":by": user.email},
            }},
            {"Put": {  # record the loan, only if this exact request was not already recorded
                "TableName": LOANS_TABLE,
                "Item": loan,
                "ConditionExpression": "attribute_not_exists(loanId)",
            }},
        ])
        return 201, loan
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        reasons = _reasons(exc)
        if reasons[1] == "ConditionalCheckFailed":
            # Same request token seen before (double-click or network retry): return the original loan.
            existing = loans.get_item(Key={"loanId": loan["loanId"]}, ConsistentRead=True).get("Item")
            if existing:
                return 200, existing
        if reasons[0] == "ConditionalCheckFailed":
            raise ApiError(409, "NO_UNITS", "Sorry, no units of this item are available right now.") from exc
        if "TransactionConflict" in reasons:
            raise ApiError(503, "BUSY", "Lots of people are borrowing right now. Please try again.") from exc
        raise


def get_loan(loan_id: str) -> dict:
    loan = loans.get_item(Key={"loanId": loan_id}, ConsistentRead=True).get("Item")
    if not loan:
        raise ApiError(404, "NOT_FOUND", "No such loan.")
    return loan


def transition(loan_id: str, from_statuses: tuple, to_status: str, actor: str,
               release_unit: bool, extra: dict | None = None) -> dict:
    """Move a loan between statuses; if release_unit, put the unit back on the shelf in the same transaction."""
    loan = get_loan(loan_id)
    now = now_iso()
    values = {":to": to_status, ":now": now, ":by": actor}
    sets = ["loanStatus = :to", "updatedAt = :now", "updatedBy = :by"]
    for i, (field, value) in enumerate((extra or {}).items()):
        sets.append(f"{field} = :x{i}")
        values[f":x{i}"] = value
    placeholders = []
    for i, status in enumerate(from_statuses):
        values[f":f{i}"] = status
        placeholders.append(f":f{i}")
    ops = [{"Update": {
        "TableName": LOANS_TABLE,
        "Key": {"loanId": loan_id},
        "UpdateExpression": "SET " + ", ".join(sets),
        "ConditionExpression": f"loanStatus IN ({', '.join(placeholders)})",
        "ExpressionAttributeValues": values,
    }}]
    if release_unit:
        ops.append({"Update": {
            "TableName": EQUIPMENT_TABLE,
            "Key": {"equipmentId": loan["equipmentId"]},
            "UpdateExpression": "SET availableUnits = availableUnits + :one, updatedAt = :now, updatedBy = :by",
            # Guard: stock can never rise above the number of units the school owns.
            "ConditionExpression": "availableUnits < totalUnits",
            "ExpressionAttributeValues": {":one": 1, ":now": now, ":by": actor},
        }})
    try:
        _transact(ops)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            raise ApiError(409, "INVALID_STATE",
                           f"This loan is {loan['loanStatus']} and cannot be changed to {to_status}.") from exc
        raise
    loan.update({"loanStatus": to_status, "updatedAt": now, "updatedBy": actor, **(extra or {})})
    return loan
