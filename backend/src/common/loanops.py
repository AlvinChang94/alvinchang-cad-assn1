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
import datetime as dt
import hashlib
import random
import time

from botocore.exceptions import ClientError

from .aws import EQUIPMENT_TABLE, LOANS_TABLE, LOAN_DAYS, SGT, dynamodb, now_iso
from .http import ApiError

client = dynamodb.meta.client  # accepts plain Python values, like the Table resource
loans = dynamodb.Table(LOANS_TABLE)
equipment = dynamodb.Table(EQUIPMENT_TABLE)

ACTIVE = ("REQUESTED", "ON_LOAN", "OVERDUE")

# Borrowing dates, in Singapore calendar days. The website shows the same limits,
# but only this check counts: a request that breaks a rule is refused with 400.
MIN_NOTICE_DAYS = 3   # collect at least 3 days after today, so staff can prepare the item
MAX_NOTICE_DAYS = 30  # and at most 30 days ahead, so units are not held for months
MIN_LOAN_DAYS = 1     # return at least 1 day after collecting
DUE_TIME = dt.time(17, 30)  # due back when the counter closes on the return date


def _day(d: dt.date) -> str:
    return f"{d.day} {d:%b %Y}"


def loan_dates(start: str, end: str, today: dt.date | None = None) -> tuple[str, str, int]:
    """Check the borrower's chosen dates. Returns (startDate, dueDate as UTC ISO, loan days)."""
    try:
        s, e = dt.date.fromisoformat(str(start)[:10]), dt.date.fromisoformat(str(end)[:10])
    except ValueError:
        raise ApiError(400, "BAD_DATES", "Choose a collection date and a return date.") from None
    today = today or dt.datetime.now(SGT).date()
    earliest, latest = today + dt.timedelta(days=MIN_NOTICE_DAYS), today + dt.timedelta(days=MAX_NOTICE_DAYS)
    if s < earliest:
        raise ApiError(400, "BAD_DATES", f"The collection date must be at least {MIN_NOTICE_DAYS} days from today "
                                         f"(on or after {_day(earliest)}).")
    if s > latest:
        raise ApiError(400, "BAD_DATES", f"The collection date can be at most {MAX_NOTICE_DAYS} days ahead "
                                         f"(on or before {_day(latest)}).")
    days = (e - s).days
    if days < MIN_LOAN_DAYS:
        raise ApiError(400, "BAD_DATES", "The return date must be at least 1 day after the collection date.")
    if days > LOAN_DAYS:
        raise ApiError(400, "BAD_DATES", f"Loans can last at most {LOAN_DAYS} days "
                                         f"(return on or before {_day(s + dt.timedelta(days=LOAN_DAYS))}).")
    due = dt.datetime.combine(e, DUE_TIME, SGT).astimezone(dt.timezone.utc)
    return s.isoformat(), due.isoformat().replace("+00:00", "Z"), days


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


def request_loan(user, equipment_id: str, request_token: str, start_date: str, due_date: str,
                 loan_days: int) -> tuple[int, dict]:
    """Hold one unit for the borrower from now until it is returned (or the request ends).
    Dates come from loan_dates(), already checked."""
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
        "startDate": start_date,            # collection day chosen by the borrower
        "dueDate": due_date,                # return deadline chosen by the borrower
        "loanDays": loan_days,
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
