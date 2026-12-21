"""Scheduled loan sweep (EventBridge rule, every hour).

1. Requests not approved within REQUEST_EXPIRY_HOURS expire and release their unit.
2. Loans due within REMINDER_HOURS get ONE reminder to the borrower.
3. Loans past their due date become OVERDUE and staff get ONE alert.

Every step is a conditional write, so running the sweep twice (EventBridge
retries, a manual run, or two overlapping runs) never sends a second reminder
or alert and never releases a unit twice.
"""
import logging
import os

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from common import loanops, notify
from common.aws import iso_in, now_iso
from common.http import ApiError

logger = logging.getLogger()
logger.setLevel(logging.INFO)
REQUEST_EXPIRY_HOURS = float(os.environ.get("REQUEST_EXPIRY_HOURS", "48"))
REMINDER_HOURS = float(os.environ.get("REMINDER_HOURS", "48"))


def _query(status: str, key_cond=None, filter_expr=None) -> list:
    cond = Key("loanStatus").eq(status)
    if key_cond is not None:
        cond = cond & key_cond
    kwargs = {"IndexName": "status-due-index", "KeyConditionExpression": cond}
    if filter_expr is not None:
        kwargs["FilterExpression"] = filter_expr
    items, start = [], None
    while True:
        if start:
            kwargs["ExclusiveStartKey"] = start
        page = loanops.loans.query(**kwargs)
        items += page["Items"]
        start = page.get("LastEvaluatedKey")
        if not start:
            return items


def expire_requests(now: str) -> int:
    cutoff = iso_in(hours=-REQUEST_EXPIRY_HOURS)
    count = 0
    for loan in _query("REQUESTED", filter_expr=Attr("requestDate").lt(cutoff)):
        try:
            loanops.transition(loan["loanId"], ("REQUESTED",), "EXPIRED", "system:sweeper", release_unit=True,
                               extra={"expiredAt": now})
        except ApiError:
            continue  # approved or cancelled in the meantime - nothing to do
        notify.to_user(loan["borrowerId"], "request_expired", f"Request expired: {loan['equipmentName']}",
                       f"Your request for {loan['equipmentName']} was not approved within "
                       f"{REQUEST_EXPIRY_HOURS:.0f} hours, so it has expired and the unit was released.")
        count += 1
    return count


def send_reminders(now: str) -> int:
    count = 0
    for loan in _query("ON_LOAN", Key("dueDate").between(now, iso_in(hours=REMINDER_HOURS)),
                       Attr("reminderSentAt").not_exists()):
        try:  # claim the reminder first so a retry can never send it twice
            loanops.loans.update_item(Key={"loanId": loan["loanId"]}, UpdateExpression="SET reminderSentAt = :n",
                                      ConditionExpression="attribute_not_exists(reminderSentAt) AND loanStatus = :s",
                                      ExpressionAttributeValues={":n": now, ":s": "ON_LOAN"})
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                continue
            raise
        notify.to_user(loan["borrowerId"], "due_reminder", f"Reminder: {loan['equipmentName']} is due soon",
                       f"Hi {loan.get('borrowerName', '')},\n\nThis is a reminder that {loan['equipmentName']} "
                       f"is due back on {loan['dueDate'][:16].replace('T', ' ')} UTC. Please return it to the "
                       f"IT Equipment Counter on time.")
        count += 1
    return count


def mark_overdue(now: str) -> int:
    count = 0
    for loan in _query("ON_LOAN", Key("dueDate").lt(now)):
        try:
            loanops.transition(loan["loanId"], ("ON_LOAN",), "OVERDUE", "system:sweeper", release_unit=False,
                               extra={"overdueAt": now})
        except ApiError:
            continue
        notify.to_staff("overdue", f"OVERDUE: {loan['equipmentName']} ({loan['borrowerEmail']})",
                        f"Loan {loan['loanId']} is overdue.\n\nItem: {loan['equipmentName']}\n"
                        f"Borrower: {loan.get('borrowerName', '')} <{loan['borrowerEmail']}>\n"
                        f"Was due: {loan['dueDate']}")
        notify.to_user(loan["borrowerId"], "overdue", f"Overdue: please return {loan['equipmentName']}",
                       f"{loan['equipmentName']} was due on {loan['dueDate'][:16].replace('T', ' ')} UTC "
                       f"and is now overdue. Please return it to the IT Equipment Counter as soon as possible.")
        count += 1
    return count


def lambda_handler(event, context):
    now = now_iso()
    result = {"expired": expire_requests(now), "reminders": send_reminders(now), "overdue": mark_overdue(now)}
    logger.info("sweep complete", extra=result)
    return result
