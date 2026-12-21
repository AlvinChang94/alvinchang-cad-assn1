"""Part 3 feature tests against a live campus.

    python tests/part3_test.py --campus sit

Covers: sign-up domain rule and automatic "students" group, due-date reminder,
overdue alert to staff, request expiry, new-item alert by category, audit
trail, and the photo check (real image labelled by Rekognition, fake image
rejected). Due dates are moved into the past/near future directly in DynamoDB
as a test fixture, then the real scheduled sweep function is invoked.
Notifications are read back from the SQS archive queue subscribed to the topics.
"""
import argparse
import io
import json
import sys
import time
import uuid

import requests
from PIL import Image, ImageDraw

from helpers import campus_clients, cleanup_item, outputs, session, stamp

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{'  -> ' + str(detail) if detail != '' else ''}")


def drain_archive(queue_url: str, seconds: int = 25) -> list:
    """Read notifications from the archive queue (SNS envelope -> subject, message, attributes)."""
    sqs = session.client("sqs")
    found, deadline = [], time.time() + seconds
    while time.time() < deadline:
        res = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=5)
        for m in res.get("Messages", []):
            env = json.loads(m["Body"])
            found.append({"topic": env["TopicArn"].rsplit(":", 1)[-1], "subject": env.get("Subject"),
                          "message": env["Message"],
                          "attrs": {k: v["Value"] for k, v in env.get("MessageAttributes", {}).items()}})
            sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=m["ReceiptHandle"])
    return found


def invoke_sweeper(name: str) -> dict:
    res = session.client("lambda").invoke(FunctionName=name, Payload=b"{}")
    return json.loads(res["Payload"].read())


def make_jpeg() -> bytes:
    img = Image.new("RGB", (640, 480), (235, 238, 245))
    d = ImageDraw.Draw(img)
    d.rectangle([140, 120, 500, 330], fill=(40, 40, 48))          # laptop screen
    d.rectangle([160, 140, 480, 310], fill=(80, 140, 220))
    d.polygon([(90, 340), (550, 340), (600, 390), (40, 390)], fill=(60, 60, 70))  # keyboard base
    for x in range(110, 540, 28):
        d.rectangle([x, 350, x + 20, 360], fill=(150, 150, 160))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def upload(staff, content_type: str, data: bytes) -> str:
    s, d, _ = staff.call("POST", "/uploads", {"contentType": content_type})
    post = d["upload"]
    r = requests.post(post["url"], data=post["fields"], files={"file": ("photo", data, content_type)}, timeout=30)
    assert r.status_code in (200, 204), r.text
    return d["imageKey"]


def wait_analysis(staff, key: str) -> dict:
    for _ in range(20):
        s, d, _ = staff.call("GET", f"/uploads/{key.split('/')[1]}/analysis")
        if s == 200:
            return d
        time.sleep(1.5)
    return {"status": "TIMEOUT"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    args = ap.parse_args()
    out, anon, staff, student, student2 = campus_clients(args.campus)
    ddb = session.resource("dynamodb")
    loans_table = ddb.Table(out["LoansTableName"])
    idp = session.client("cognito-idp")
    print(f"### {stamp()}  Part 3 feature tests, campus {args.campus}, API {out['ApiUrl']}")
    drain_archive(out["NotificationArchiveUrl"], seconds=3)  # start from an empty archive

    print("\n[Requirement 1: sign-up rules and roles]")
    try:
        idp.sign_up(ClientId=out["UserPoolClientId"], Username="someone@gmail.com", Password="Abcdefgh1234",
                    UserAttributes=[{"Name": "email", "Value": "someone@gmail.com"}])
        check("sign-up with a non-school email is refused", False, "was accepted")
    except idp.exceptions.UserLambdaValidationException as exc:
        check("sign-up with a non-school email is refused (PreSignUp trigger)", True, str(exc).split(":")[-1].strip())
    new_email = f"newstudent-{uuid.uuid4().hex[:6]}@{args.campus}.cels.example.com"
    idp.sign_up(ClientId=out["UserPoolClientId"], Username=new_email, Password="Abcdefgh1234",
                UserAttributes=[{"Name": "email", "Value": new_email}])
    idp.admin_confirm_sign_up(UserPoolId=out["UserPoolId"], Username=new_email)
    groups = [g["GroupName"] for g in idp.admin_list_groups_for_user(UserPoolId=out["UserPoolId"], Username=new_email)["Groups"]]
    check("allowed-domain sign-up is confirmed and auto-added to 'students' (PostConfirmation trigger)",
          groups == ["students"], f"{new_email} groups={groups}")
    idp.admin_delete_user(UserPoolId=out["UserPoolId"], Username=new_email)

    print("\n[Requirement 2: notifications]")
    s, item, _ = staff.call("POST", "/equipment", {
        "name": f"Test drone kit {uuid.uuid4().hex[:4]}", "category": "Cameras", "totalUnits": 3,
        "description": "Temporary item created by the Part 3 test to trigger a new-item alert."})
    eid = item["equipmentId"]
    check("staff adds an item in 'Cameras'", s == 201, eid)
    try:
        loans = {}
        for label in ("reminder", "overdue", "expiry"):
            s, loan, _ = student.call("POST", "/loans", {"equipmentId": eid, "requestToken": str(uuid.uuid4())})
            loans[label] = loan["loanId"]
        for label in ("reminder", "overdue"):
            staff.call("POST", f"/loans/{loans[label]}/approve", {})
        # Test fixture: move dates so the sweep has something to do right now.
        now = time.time()
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
        loans_table.update_item(Key={"loanId": loans["reminder"]}, UpdateExpression="SET dueDate = :d, updatedBy = :f",
                                ExpressionAttributeValues={":d": iso(now + 20 * 3600), ":f": "test-fixture"})
        loans_table.update_item(Key={"loanId": loans["overdue"]}, UpdateExpression="SET dueDate = :d, updatedBy = :f",
                                ExpressionAttributeValues={":d": iso(now - 3600), ":f": "test-fixture"})
        loans_table.update_item(Key={"loanId": loans["expiry"]}, UpdateExpression="SET requestDate = :d, updatedBy = :f",
                                ExpressionAttributeValues={":d": iso(now - 72 * 3600), ":f": "test-fixture"})
        print("  (fixture) due dates set: reminder loan due in 20 h, overdue loan due 1 h ago, request made 72 h ago")

        first = invoke_sweeper(out["SweeperFunctionName"])
        check("scheduled sweep run #1 does the work", first.get("reminders", 0) >= 1 and first.get("overdue", 0) >= 1
              and first.get("expired", 0) >= 1, first)
        second = invoke_sweeper(out["SweeperFunctionName"])
        check("sweep run #2 is idempotent (no duplicate reminders or alerts)",
              second.get("reminders") == 0 and second.get("overdue") == 0 and second.get("expired") == 0, second)

        get = lambda lid: loans_table.get_item(Key={"loanId": lid}, ConsistentRead=True)["Item"]  # noqa: E731
        check("overdue loan is now OVERDUE", get(loans["overdue"])["loanStatus"] == "OVERDUE")
        check("stale request is now EXPIRED", get(loans["expiry"])["loanStatus"] == "EXPIRED")
        s, d, _ = anon.call("GET", f"/equipment/{eid}")
        check("expired request released its unit (3 units - 2 on loan = 1 available)", d.get("availableUnits") == 1,
              f"availableUnits={d.get('availableUnits')}")

        msgs = drain_archive(out["NotificationArchiveUrl"])
        print(f"  notifications captured from the archive queue: {len(msgs)}")
        for m in msgs:
            print(f"     [{m['topic']}] {m['subject']}  attrs={m['attrs']}")
        sub = get(loans["reminder"])["borrowerId"]
        check("new-item alert published with category attribute",
              any(m["attrs"].get("type") == "new_item" and m["attrs"].get("category") == "Cameras" and item["name"] in m["subject"] for m in msgs))
        check("due-date reminder addressed to the borrower (recipient = Cognito sub)",
              any(m["attrs"].get("type") == "due_reminder" and m["attrs"].get("recipient") == sub for m in msgs))
        check("overdue alert sent to the STAFF topic",
              any(m["topic"].endswith("staff-alerts") and m["attrs"].get("type") == "overdue" for m in msgs))
        check("approval and expiry messages sent to the borrower",
              any(m["attrs"].get("type") == "approved" for m in msgs) and any(m["attrs"].get("type") == "request_expired" for m in msgs))

        s, prefs, _ = student.call("PUT", "/me/preferences", {"categories": ["Cameras", "VR headsets"]})
        check("student saves category preferences", s == 200 and prefs["categories"] == ["Cameras", "VR headsets"], prefs.get("subscription"))
        s, d, _ = student.call("PUT", "/me/preferences", {"categories": ["Weapons"]})
        check("unknown category in preferences refused", s == 400, s)

        print("\n[Requirement 4: audit trail]")
        staff.call("POST", f"/loans/{loans['overdue']}/return", {})
        time.sleep(6)  # stream -> Lambda -> audit table
        s, hist, _ = staff.call("GET", f"/audit/loan/{loans['overdue']}")
        summaries = [h["summary"] for h in hist.get("items", [])]
        actors = [h["actor"] for h in hist.get("items", [])]
        print("     history: " + " | ".join(f"{h['at']} {h['summary']} by {h['actor']}" for h in hist.get("items", [])))
        check("audit trail records every status change with who did it",
              summaries[:1] == [f"Loan requested ({item['name']})"] and "Status REQUESTED -> ON_LOAN" in summaries
              and "Status ON_LOAN -> OVERDUE" in summaries and "Status OVERDUE -> RETURNED" in summaries
              and "system:sweeper" in actors, f"{len(summaries)} entries")
        s, d, _ = student.call("GET", f"/audit/loan/{loans['overdue']}")
        check("students cannot read the audit trail", s == 403, s)
    finally:
        cleanup_item(args.campus, eid)

    print("\n[Requirement 4: photo check and recognition]")
    key = upload(staff, "image/jpeg", make_jpeg())
    a = wait_analysis(staff, key)
    check("real JPEG accepted, labelled by Rekognition and mapped to a category", a.get("status") == "OK" and a.get("suggestedCategory") == "Laptops",
          f"labels={a.get('labels')} suggested={a.get('suggestedCategory')}")
    fake = b"MZ this is not an image " * 100
    key2 = upload(staff, "image/jpeg", fake)
    b = wait_analysis(staff, key2)
    check("file pretending to be a JPEG is rejected and deleted", b.get("status") == "REJECTED", b.get("reason"))
    s, d, _ = staff.call("POST", "/equipment", {"name": "Should fail", "category": "Cameras", "totalUnits": 1,
                                                "description": "Uses the rejected upload.", "imageKey": key2})
    check("an item cannot be saved with the rejected photo", s == 400, f"{s} {d.get('message')}")

    print(f"\nSUMMARY: {sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
