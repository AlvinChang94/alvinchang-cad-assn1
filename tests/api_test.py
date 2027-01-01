"""Functional, authorisation and idempotency tests against a live campus.

    python tests/api_test.py --campus sit

Each check prints PASS/FAIL with the HTTP status that was returned.
"""
import argparse
import sys
import uuid

from helpers import loan_body, campus_clients, cleanup_item, stamp

results = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{'  -> ' + detail if detail else ''}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    args = ap.parse_args()
    out, anon, staff, student, student2 = campus_clients(args.campus)
    print(f"### {stamp()}  API tests against {out['ApiUrl']} (campus {args.campus})")

    print("\n[Catalogue]")
    s, d, _ = anon.call("GET", "/equipment")
    check("anonymous user can browse the live catalogue", s == 200 and d["count"] > 0, f"{s}, {d.get('count')} items")
    s, d, _ = anon.call("GET", "/equipment?category=Laptops")
    check("filter by category returns only that category", s == 200 and {i["category"] for i in d["items"]} == {"Laptops"}, f"{s}, {d.get('count')} laptops")
    s, d, _ = anon.call("GET", "/equipment?q=projector")
    check("search by keyword", s == 200 and any("projector" in i["name"].lower() for i in d["items"]), f"{s}, {[i['name'] for i in d['items']]}")
    s, d, _ = anon.call("GET", "/equipment?category=Weapons")
    check("unknown category is rejected", s == 400, f"{s} {d.get('error')}")

    print("\n[Roles: staff-only actions]")
    body = {"name": f"ZZ API test item {uuid.uuid4().hex[:4]}", "category": "Event gear",
            "description": "Temporary item created by the automated API test.", "totalUnits": 1}
    s, d, _ = anon.call("POST", "/equipment", body)
    check("anonymous add-equipment refused", s == 401, str(s))
    s, d, _ = student.call("POST", "/equipment", body)
    check("student add-equipment refused", s == 403, f"{s} {d.get('error')}: {d.get('message')}")
    s, item, _ = staff.call("POST", "/equipment", body)
    check("staff can add equipment", s == 201, f"{s} id={item.get('equipmentId')}")
    eid = item["equipmentId"]
    s, d, _ = student.call("POST", "/uploads", {"contentType": "image/png"})
    check("student cannot get a photo upload URL", s == 403, f"{s} {d.get('error')}")
    s, d, _ = staff.call("POST", "/uploads", {"contentType": "application/x-msdownload"})
    check("upload of a non-image type refused", s == 400, f"{s} {d.get('error')}")
    s, d, _ = student.call("GET", "/loans?status=REQUESTED")
    check("student cannot read the staff loan queue", s == 403, f"{s} {d.get('error')}")
    s, d, _ = staff.call("POST", "/loans", loan_body(eid))
    check("staff cannot borrow (only students request loans)", s == 403, f"{s} {d.get('error')}")
    s, d, _ = student.call("POST", "/loans", loan_body(eid, notice_days=1))
    check("collection date less than 3 days ahead refused", s == 400, f"{s} {d.get('message')}")
    s, d, _ = student.call("POST", "/loans", loan_body(eid, days=0))
    check("return date not after the collection date refused", s == 400, f"{s} {d.get('message')}")

    try:
        print("\n[Loan lifecycle, idempotency and double-lending]")
        token = str(uuid.uuid4())
        s1, loan, _ = student.call("POST", "/loans", loan_body(eid, token))
        check("student requests the only unit", s1 == 201 and loan.get("loanStatus") == "REQUESTED", f"{s1} {loan.get('loanId')}")
        s2, again, _ = student.call("POST", "/loans", loan_body(eid, token))
        check("same request token again returns the SAME loan (no second unit taken)",
              s2 == 200 and again.get("loanId") == loan.get("loanId"), f"{s2} {again.get('loanId')}")
        s, d, _ = student2.call("POST", "/loans", loan_body(eid))
        check("second student refused: no units left", s == 409, f"{s} {d.get('error')}: {d.get('message')}")
        s, d, _ = anon.call("GET", f"/equipment/{eid}")
        check("availableUnits is 0 while the request is held", d.get("availableUnits") == 0, f"availableUnits={d.get('availableUnits')}")

        s, d, _ = student2.call("GET", f"/loans/{loan['loanId']}")
        check("another student cannot read this loan", s == 404, str(s))
        s, mine, _ = student.call("GET", "/loans/mine")
        check("student sees the loan in My loans", any(x["loanId"] == loan["loanId"] for x in mine.get("items", [])), f"{len(mine.get('items', []))} loans")
        s, mine2, _ = student2.call("GET", "/loans/mine")
        check("other student's My loans does not include it", all(x["loanId"] != loan["loanId"] for x in mine2.get("items", [])), str(s))

        s, d, _ = student.call("POST", f"/loans/{loan['loanId']}/approve", {})
        check("student cannot approve a loan", s == 403, f"{s} {d.get('error')}")
        s, d, _ = staff.call("POST", f"/loans/{loan['loanId']}/approve", {})
        check("staff approves: REQUESTED -> ON_LOAN with a due date", s == 200 and d.get("loanStatus") == "ON_LOAN", f"{s} due {d.get('dueDate')}")
        s, d, _ = staff.call("POST", f"/loans/{loan['loanId']}/approve", {})
        check("approving twice is refused (invalid state)", s == 409, f"{s} {d.get('error')}")
        s, d, _ = student.call("POST", f"/loans/{loan['loanId']}/return", {})
        check("student cannot record a return", s == 403, f"{s} {d.get('error')}")
        s, d, _ = staff.call("POST", f"/loans/{loan['loanId']}/return", {})
        check("staff records the return: ON_LOAN -> RETURNED", s == 200 and d.get("loanStatus") == "RETURNED", f"{s}")
        s, d, _ = staff.call("POST", f"/loans/{loan['loanId']}/return", {})
        check("recording the same return twice is refused", s == 409, f"{s} {d.get('error')}")
        s, d, _ = anon.call("GET", f"/equipment/{eid}")
        check("stock back to exactly 1 of 1 (not inflated by the double return)",
              d.get("availableUnits") == 1 and d.get("totalUnits") == 1, f"{d.get('availableUnits')}/{d.get('totalUnits')}")

        print("\n[Cancel and reject release the unit]")
        s, l2, _ = student2.call("POST", "/loans", loan_body(eid))
        s, d, _ = student.call("POST", f"/loans/{l2['loanId']}/cancel", {})
        check("a student cannot cancel someone else's request", s == 404, str(s))
        s, d, _ = student2.call("POST", f"/loans/{l2['loanId']}/cancel", {})
        check("borrower cancels own request", s == 200 and d.get("loanStatus") == "CANCELLED", str(s))
        s, l3, _ = student.call("POST", "/loans", loan_body(eid))
        s, d, _ = staff.call("POST", f"/loans/{l3['loanId']}/reject", {"reason": "Item reserved for an exam"})
        check("staff rejects a request", s == 200 and d.get("loanStatus") == "REJECTED", str(s))
        s, d, _ = anon.call("GET", f"/equipment/{eid}")
        check("unit released after cancel and reject", d.get("availableUnits") == 1, f"availableUnits={d.get('availableUnits')}")

        s, d, _ = staff.call("PATCH", f"/equipment/{eid}", {"addUnits": -1})
        check("staff can remove the unit while it is on the shelf", s == 200 and d.get("totalUnits") == 0, f"{s} total={d.get('totalUnits')}")
        s, d, _ = staff.call("PATCH", f"/equipment/{eid}", {"addUnits": -1})
        check("cannot remove more units than are on the shelf", s == 409, f"{s} {d.get('error')}")
    finally:
        removed = cleanup_item(args.campus, eid)
        print(f"\nCleaned up test item {eid} and {removed} loan records")

    print(f"\nSUMMARY: {sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
