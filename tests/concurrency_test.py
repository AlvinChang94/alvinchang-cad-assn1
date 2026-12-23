"""Double-lending test under truly simultaneous requests.

    python tests/concurrency_test.py --campus sit --units 1 --requests 100

Creates a test item with N units through the staff API, then fires R loan
requests from different student accounts at the same instant (all threads are
held at a barrier and released together, after their HTTPS connections are
already open). Expected result: exactly N requests succeed (201), all the
others get 409 "no units", availableUnits ends at 0 and exactly N loans exist.
"""
import argparse
import collections
import statistics
import sys
import threading
import time
import uuid

from boto3.dynamodb.conditions import Key

from helpers import Client, cleanup_item, outputs, session, stamp, test_user_token

N_STUDENTS = 10


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--units", type=int, default=1)
    ap.add_argument("--requests", type=int, default=100)
    ap.add_argument("--keep", action="store_true", help="keep the test item for screenshots")
    args = ap.parse_args()
    out = outputs(args.campus)
    api = out["ApiUrl"]

    print(f"### {stamp()}  Concurrency test: {args.requests} simultaneous requests for {args.units} unit(s)")
    print(f"API {api}")
    staff = Client(api, test_user_token(args.campus, f"staff.test@{args.campus}.cels.example.com", "staff"))
    tokens = [test_user_token(args.campus, f"load{i}.test@{args.campus}.cels.example.com", "students")
              for i in range(N_STUDENTS)]
    status, item, _ = staff.call("POST", "/equipment", {
        "name": f"ZZ Concurrency test {uuid.uuid4().hex[:4]}", "category": "Event gear",
        "description": "Temporary item for the simultaneous-request test.", "totalUnits": args.units})
    assert status == 201, item
    eid = item["equipmentId"]
    print(f"Created test item {eid} with totalUnits={args.units}, availableUnits={item['availableUnits']}")

    barrier = threading.Barrier(args.requests)
    results = [None] * args.requests

    def worker(i: int) -> None:
        client = Client(api, tokens[i % N_STUDENTS])
        client.call("GET", f"/equipment/{eid}")  # open the TLS connection before the race
        barrier.wait()
        t0 = time.perf_counter()
        final, data, first = client.call("POST", "/loans", {"equipmentId": eid, "requestToken": str(uuid.uuid4())},
                                         retry=True)
        results[i] = (first, final, data.get("error"), data.get("loanId"), (time.perf_counter() - t0) * 1000)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(args.requests)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    first_codes = collections.Counter(r[0] for r in results)
    final_codes = collections.Counter(r[1] for r in results)
    errors = collections.Counter(r[2] for r in results if r[2])
    latencies = sorted(r[4] for r in results)
    print(f"\nFirst-attempt status codes: {dict(sorted(first_codes.items()))}")
    print(f"Final status codes (after client retries): {dict(sorted(final_codes.items()))}")
    print(f"Error codes: {dict(errors)}")
    print(f"Latency ms: p50={statistics.median(latencies):.0f} p95={latencies[int(len(latencies) * .95) - 1]:.0f} max={latencies[-1]:.0f}")

    time.sleep(1)
    eq = session.resource("dynamodb").Table(out["EquipmentTableName"]).get_item(
        Key={"equipmentId": eid}, ConsistentRead=True)["Item"]
    loans = session.resource("dynamodb").Table(out["LoansTableName"]).query(
        IndexName="equipment-index", KeyConditionExpression=Key("equipmentId").eq(eid))["Items"]
    winners = {r[3] for r in results if r[1] == 201}
    print(f"\nDynamoDB after the race: availableUnits={eq['availableUnits']} totalUnits={eq['totalUnits']}, "
          f"loan records={len(loans)}, distinct successful loanIds={len(winners)}")

    ok = (final_codes.get(201, 0) == args.units and final_codes.get(409, 0) == args.requests - args.units
          and eq["availableUnits"] == 0 and len(loans) == args.units)
    print(f"\nRESULT: {'PASS' if ok else 'FAIL'} - expected exactly {args.units} x 201 and "
          f"{args.requests - args.units} x 409, availableUnits=0 and {args.units} loan record(s)")
    if not args.keep:
        cleanup_item(args.campus, eid)
        print(f"Cleaned up {eid}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
