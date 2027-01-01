"""Loans API.

POST /loans                       student        - request an item for chosen dates (holds one unit); staff refused
GET  /loans/mine                  signed in      - my loans (always filtered by token subject)
GET  /loans?status=REQUESTED      staff          - staff queue by status
GET  /loans/{id}                  owner or staff
POST /loans/{id}/approve          staff          - REQUESTED -> ON_LOAN, sets due date
POST /loans/{id}/reject           staff          - REQUESTED -> REJECTED, releases unit
POST /loans/{id}/cancel           owner          - REQUESTED -> CANCELLED, releases unit
POST /loans/{id}/return           staff          - ON_LOAN/OVERDUE -> RETURNED, releases unit
"""
import datetime as dt
import logging
import re

from boto3.dynamodb.conditions import Key

from common.auth import get_user, require_staff, require_student
from common.aws import LOAN_DAYS, iso_in, local_time, now_iso
from common.http import ApiError, body_json, handle, respond
from common import loanops, notify
from common.subscriptions import ensure_subscription, get_prefs

logger = logging.getLogger()

TOKEN_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
STATUSES = ("REQUESTED", "ON_LOAN", "OVERDUE", "RETURNED", "REJECTED", "CANCELLED", "EXPIRED")


def create_loan(event):
    user = require_student(event)
    data = body_json(event)
    equipment_id = str(data.get("equipmentId", ""))
    token = str(data.get("requestToken", ""))
    if not equipment_id or len(equipment_id) > 64:
        raise ApiError(400, "BAD_INPUT", "equipmentId is required.")
    if not TOKEN_RE.match(token):
        raise ApiError(400, "BAD_INPUT", "requestToken must be 8-64 letters, digits or dashes.")
    start, due, days = loanops.loan_dates(data.get("startDate", ""), data.get("endDate", ""))
    status, loan = loanops.request_loan(user, equipment_id, token, start, due, days)
    if status == 201 and not get_prefs(user.user_id).get("subscriptionArn"):
        # First loan: subscribe the borrower's email so due-date reminders reach them.
        try:
            ensure_subscription(user)
        except Exception:  # noqa: BLE001 - never fail the loan because of email set-up
            logger.exception("could not create reminder subscription")
    return respond(status, loan)


def my_loans(event):
    user = get_user(event)
    # The borrower id comes from the verified token, never from the request.
    res = loanops.loans.query(IndexName="borrower-index", KeyConditionExpression=Key("borrowerId").eq(user.user_id),
                              ScanIndexForward=False, Limit=100)
    return respond(200, {"items": res["Items"]})


def staff_queue(event):
    require_staff(event)
    status = ((event.get("queryStringParameters") or {}).get("status") or "REQUESTED").upper()
    if status not in STATUSES:
        raise ApiError(400, "BAD_STATUS", f"status must be one of {', '.join(STATUSES)}")
    res = loanops.loans.query(IndexName="status-due-index", KeyConditionExpression=Key("loanStatus").eq(status),
                              Limit=200)
    return respond(200, {"items": res["Items"]})


def get_one(event):
    user = get_user(event)
    loan = loanops.get_loan(event["pathParameters"]["id"])
    if loan["borrowerId"] != user.user_id and not user.is_staff:
        # Same answer as a missing loan, so other students' loan ids are not revealed.
        raise ApiError(404, "NOT_FOUND", "No such loan.")
    return respond(200, loan)


def approve(event):
    staff = require_staff(event)
    loan_id = event["pathParameters"]["id"]
    extra = {"approvedAt": now_iso(), "approvedBy": staff.email}
    if "startDate" not in loanops.get_loan(loan_id):
        extra["dueDate"] = iso_in(days=LOAN_DAYS)  # older requests made before borrowers chose dates
    loan = loanops.transition(loan_id, ("REQUESTED",), "ON_LOAN", staff.email, release_unit=False, extra=extra)
    collect = f"on or after {collect_day(loan['startDate'])}" if loan.get("startDate") else "now"
    notify.to_user(loan["borrowerId"], "approved", f"Approved: {loan['equipmentName']}",
                   f"Your request for {loan['equipmentName']} was approved. Collect it from the IT Equipment "
                   f"Counter {collect}. It is due back on {local_time(loan['dueDate'])}.")
    return respond(200, loan)


def collect_day(date: str) -> str:
    """'2027-01-05' -> 'Tue 5 Jan 2027'."""
    d = dt.date.fromisoformat(date)
    return f"{d:%a} {d.day} {d:%b %Y}"


def reject(event):
    staff = require_staff(event)
    reason = str(body_json(event).get("reason", ""))[:200]
    loan = loanops.transition(event["pathParameters"]["id"], ("REQUESTED",), "REJECTED", staff.email,
                              release_unit=True, extra={"rejectReason": reason or "Not approved"})
    notify.to_user(loan["borrowerId"], "rejected", f"Not approved: {loan['equipmentName']}",
                   f"Sorry, your request for {loan['equipmentName']} was not approved. Reason: {loan['rejectReason']}")
    return respond(200, loan)


def cancel(event):
    user = get_user(event)
    loan = loanops.get_loan(event["pathParameters"]["id"])
    if loan["borrowerId"] != user.user_id:
        raise ApiError(404, "NOT_FOUND", "No such loan.")
    return respond(200, loanops.transition(loan["loanId"], ("REQUESTED",), "CANCELLED", user.email, release_unit=True))


def record_return(event):
    staff = require_staff(event)
    loan = loanops.transition(event["pathParameters"]["id"], ("ON_LOAN", "OVERDUE"), "RETURNED", staff.email,
                              release_unit=True, extra={"returnedAt": now_iso(), "returnedTo": staff.email})
    return respond(200, loan)


lambda_handler = handle({
    "POST /loans": create_loan,
    "GET /loans/mine": my_loans,
    "GET /loans": staff_queue,
    "GET /loans/{id}": get_one,
    "POST /loans/{id}/approve": approve,
    "POST /loans/{id}/reject": reject,
    "POST /loans/{id}/cancel": cancel,
    "POST /loans/{id}/return": record_return,
})
