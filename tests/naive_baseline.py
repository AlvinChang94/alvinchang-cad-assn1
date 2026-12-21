"""Negative control: what happens WITHOUT the transaction.

    python tests/naive_baseline.py --campus sit --units 1 --requests 50

Runs a deliberately naive "read stock, then write" implementation directly
against the same DynamoDB tables, with the same simultaneous-request pattern as
concurrency_test.py. If this oversells and the real API does not, it shows the
test is able to detect double lending, and that the transaction is what stops it.
"""
import argparse
import threading
import uuid

from helpers import cleanup_item, outputs, session, stamp


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--units", type=int, default=1)
    ap.add_argument("--requests", type=int, default=50)
    args = ap.parse_args()
    out = outputs(args.campus)
    ddb = session.resource("dynamodb")
    eq_table = ddb.Table(out["EquipmentTableName"])
    loans_table = ddb.Table(out["LoansTableName"])
    eid = f"zz-naive-{uuid.uuid4().hex[:6]}"
    eq_table.put_item(Item={"equipmentId": eid, "name": "ZZ naive baseline", "nameLower": "zz naive baseline",
                            "category": "Event gear", "description": "temp", "searchText": "temp",
                            "totalUnits": args.units, "availableUnits": args.units})
    print(f"### {stamp()}  NAIVE baseline: {args.requests} simultaneous read-then-write requests for {args.units} unit(s)")

    barrier = threading.Barrier(args.requests)
    granted = []

    def naive_request(i: int) -> None:
        client = session.resource("dynamodb")
        eq, loans = client.Table(eq_table.name), client.Table(loans_table.name)
        eq.get_item(Key={"equipmentId": eid})  # warm the connection
        barrier.wait()
        # 1) read the stock ...
        stock = eq.get_item(Key={"equipmentId": eid}, ConsistentRead=True)["Item"]["availableUnits"]
        if stock < 1:
            return
        # 2) ... then write, with no condition: another request may have taken the unit in between.
        loan_id = f"naive-{uuid.uuid4().hex[:10]}"
        loans.put_item(Item={"loanId": loan_id, "equipmentId": eid, "borrowerId": f"student{i}",
                             "requestDate": "2026-12-21T00:00:00Z", "loanStatus": "NAIVE_TEST",
                             "dueDate": "2026-12-28T00:00:00Z"})
        eq.update_item(Key={"equipmentId": eid}, UpdateExpression="SET availableUnits = :v",
                       ExpressionAttributeValues={":v": stock - 1})
        granted.append(loan_id)

    threads = [threading.Thread(target=naive_request, args=(i,)) for i in range(args.requests)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    final = eq_table.get_item(Key={"equipmentId": eid}, ConsistentRead=True)["Item"]["availableUnits"]
    print(f"Units owned: {args.units}; loans granted by the naive code: {len(granted)}; availableUnits now: {final}")
    print(f"RESULT: {'OVERSOLD - the same unit was promised to ' + str(len(granted)) + ' students' if len(granted) > args.units else 'no oversell this run'}")
    cleanup_item(args.campus, eid)


if __name__ == "__main__":
    main()
