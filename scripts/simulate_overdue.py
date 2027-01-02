"""Demo helper: make one approved loan overdue now, instead of waiting for its due date.

    python scripts/simulate_overdue.py --campus sit --item "digital camera"
    python scripts/simulate_overdue.py --campus sit --item "digital camera" --borrower student2.demo@sit.cels.example.com

It finds the borrower's On loan record for the item, moves its due date to one hour ago,
then runs the hourly sweep Lambda once, which marks the loan OVERDUE and emails staff and
the borrower. The date change is saved with updatedBy "demo-fixture", so the loan's
history shows openly that the due date was moved for a demonstration.

The loan must already be approved (Staff -> Loan queue -> Approve).
"""
import argparse
import json
import time

from boto3.dynamodb.conditions import Attr, Key

from campus import outputs, session

FIXTURE = "demo-fixture (due date moved to demonstrate the overdue rule)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--item", required=True, help="equipment name as shown in the catalogue")
    ap.add_argument("--borrower", help="borrower email (default: student.demo@<campus>.cels.example.com)")
    args = ap.parse_args()
    borrower = args.borrower or f"student.demo@{args.campus}.cels.example.com"

    out = outputs(args.campus)
    ddb = session.resource("dynamodb")
    equipment = ddb.Table(out["EquipmentTableName"])
    loans = ddb.Table(out["LoansTableName"])

    items = equipment.scan(FilterExpression=Attr("nameLower").eq(args.item.lower()),
                           ProjectionExpression="equipmentId, #n", ExpressionAttributeNames={"#n": "name"})["Items"]
    if not items:
        raise SystemExit(f"No item called {args.item!r} in campus {args.campus}.")

    found = []
    for item in items:
        found += loans.query(IndexName="equipment-index", KeyConditionExpression=Key("equipmentId").eq(item["equipmentId"]),
                             FilterExpression=Attr("borrowerEmail").eq(borrower))["Items"]
    by_status = {}
    for loan in found:
        by_status.setdefault(loan["loanStatus"], []).append(loan)
    if "ON_LOAN" not in by_status:
        seen = ", ".join(f"{k}: {len(v)}" for k, v in by_status.items()) or "none"
        hint = " Approve it first in Staff -> Loan queue." if "REQUESTED" in by_status else ""
        raise SystemExit(f"{borrower} has no On loan record for {args.item!r} (loans found: {seen}).{hint}")

    loan = sorted(by_status["ON_LOAN"], key=lambda x: x["requestDate"])[-1]
    due = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
    loans.update_item(Key={"loanId": loan["loanId"]},
                      UpdateExpression="SET dueDate = :d, updatedBy = :f",
                      ConditionExpression="loanStatus = :s",
                      ExpressionAttributeValues={":d": due, ":f": FIXTURE, ":s": "ON_LOAN"})
    print(f"Loan {loan['loanId']} ({args.item}, {borrower}): due date {loan['dueDate']} -> {due}")

    res = session.client("lambda").invoke(FunctionName=f"cels-{args.campus}-sweeper")
    result = json.loads(res["Payload"].read())
    print(f"Sweep result: {result}")
    status = loans.get_item(Key={"loanId": loan["loanId"]}, ConsistentRead=True)["Item"]["loanStatus"]
    print(f"Loan status now: {status}")


if __name__ == "__main__":
    main()
