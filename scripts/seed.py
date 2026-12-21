"""Load the sample catalogue (frontend/data/equipment.json) into a campus's Equipment table.

    python scripts/seed.py --campus sit

Existing items are left untouched (conditional put), so the script is safe to re-run.
"""
import argparse
import json

from campus import ROOT, outputs, session


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    args = ap.parse_args()
    table = session.resource("dynamodb").Table(outputs(args.campus)["EquipmentTableName"])
    items = json.loads((ROOT / "frontend" / "data" / "equipment.json").read_text())
    added = 0
    for item in items:
        record = {**item, "nameLower": item["name"].lower(),
                  "searchText": f"{item['name']} {item['description']}".lower(),
                  "createdAt": "2026-12-21T00:00:00Z", "createdBy": "seed-script",
                  "updatedAt": "2026-12-21T00:00:00Z", "updatedBy": "seed-script"}
        try:
            table.put_item(Item=record, ConditionExpression="attribute_not_exists(equipmentId)")
            added += 1
        except table.meta.client.exceptions.ConditionalCheckFailedException:
            pass
    print(f"Seeded {added} new items ({len(items) - added} already present) into {table.name}")


if __name__ == "__main__":
    main()
