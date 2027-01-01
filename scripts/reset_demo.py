"""Reset one campus to the original demo data.

    python scripts/reset_demo.py --campus sit          # shows what would be deleted, changes nothing
    python scripts/reset_demo.py --campus sit --yes    # does it

What it does:
  * deletes every loan (Loans table)
  * deletes equipment that is not in frontend/data/equipment.json (items staff added)
  * puts the sample items back exactly as shipped, all units available
  * deletes uploaded photos (S3 photos bucket) and photo-check results (Uploads table)
  * clears the audit trail, after waiting for the stream to record the deletions above

What it keeps: user accounts (Cognito), alert preferences and email subscriptions,
the website and all infrastructure. Nothing here touches another campus.
"""
import argparse
import json
import time

from campus import ROOT, outputs, session

AUDIT_WAIT_SECONDS = 30  # the audit Lambda reads the table streams a few seconds behind


def scan_keys(table, key_names: list[str]) -> list[dict]:
    names = {f"#k{i}": k for i, k in enumerate(key_names)}
    kwargs = {"ProjectionExpression": ", ".join(names), "ExpressionAttributeNames": names}
    keys = []
    while True:
        page = table.scan(**kwargs)
        keys += page["Items"]
        if "LastEvaluatedKey" not in page:
            return keys
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def delete_keys(table, keys: list[dict]) -> None:
    with table.batch_writer() as batch:
        for key in keys:
            batch.delete_item(Key=key)


def photo_versions(bucket: str) -> list[dict]:
    s3 = session.client("s3")
    objects = []
    for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
        for v in page.get("Versions", []) + page.get("DeleteMarkers", []):
            objects.append({"Key": v["Key"], "VersionId": v["VersionId"]})
    return objects


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--yes", action="store_true", help="actually delete; without it the script only reports")
    args = ap.parse_args()

    out = outputs(args.campus)
    ddb = session.resource("dynamodb")
    equipment = ddb.Table(out["EquipmentTableName"])
    loans = ddb.Table(out["LoansTableName"])
    audit = ddb.Table(out["AuditTableName"])
    uploads = ddb.Table(f"cels-{args.campus}-uploads")
    bucket = out["PhotosBucketName"]

    samples = json.loads((ROOT / "frontend" / "data" / "equipment.json").read_text())
    sample_ids = {s["equipmentId"] for s in samples}

    loan_keys = scan_keys(loans, ["loanId"])
    extra_items = [k for k in scan_keys(equipment, ["equipmentId"]) if k["equipmentId"] not in sample_ids]
    upload_keys = scan_keys(uploads, ["imageKey"])
    photos = photo_versions(bucket)
    audit_keys = scan_keys(audit, ["entityKey", "eventKey"])

    print(f"Campus {args.campus}:")
    print(f"  loans to delete:                 {len(loan_keys)}")
    print(f"  staff-added items to delete:     {len(extra_items)}")
    print(f"  sample items to restore:         {len(samples)}")
    print(f"  photo files (all versions):      {len(photos)}")
    print(f"  photo-check records:             {len(upload_keys)}")
    print(f"  audit records:                   {len(audit_keys)} (plus the deletions above)")
    if not args.yes:
        print("\nNothing changed. Run again with --yes to reset.")
        return

    delete_keys(loans, loan_keys)
    delete_keys(equipment, extra_items)
    for s in samples:  # overwrite, so stock counts go back to "all units available"
        equipment.put_item(Item={**s, "nameLower": s["name"].lower(),
                                 "searchText": f"{s['name']} {s['description']}".lower(),
                                 "createdAt": "2026-12-21T00:00:00Z", "createdBy": "seed-script",
                                 "updatedAt": "2026-12-21T00:00:00Z", "updatedBy": "seed-script"})
    s3 = session.client("s3")
    for i in range(0, len(photos), 1000):  # delete_objects takes at most 1000 keys
        s3.delete_objects(Bucket=bucket, Delete={"Objects": photos[i:i + 1000], "Quiet": True})
    delete_keys(uploads, upload_keys)

    print(f"Waiting {AUDIT_WAIT_SECONDS}s for the audit stream to catch up...")
    time.sleep(AUDIT_WAIT_SECONDS)
    delete_keys(audit, scan_keys(audit, ["entityKey", "eventKey"]))
    print(f"Done: {args.campus} is back to the {len(samples)} sample items with no loans.")


if __name__ == "__main__":
    main()
