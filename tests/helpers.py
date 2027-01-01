"""Helpers shared by the live tests (they run against a deployed campus stack)."""
import datetime as dt
import pathlib
import sys
import time
import uuid

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from campus import outputs, session, test_user_token  # noqa: E402

RETRYABLE = {429, 502, 503, 504}
SGT = dt.timezone(dt.timedelta(hours=8))


def loan_body(equipment_id: str, token: str | None = None, notice_days: int = 3, days: int = 1) -> dict:
    """POST /loans body with borrowing dates that follow the rules (Singapore calendar days)."""
    start = dt.datetime.now(SGT).date() + dt.timedelta(days=notice_days)
    return {"equipmentId": equipment_id, "requestToken": token or str(uuid.uuid4()),
            "startDate": start.isoformat(), "endDate": (start + dt.timedelta(days=days)).isoformat()}


def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Client:
    """Minimal API client that behaves like the website's api.js (same retry rules)."""

    def __init__(self, api_url: str, token: str | None = None):
        self.api = api_url
        self.http = requests.Session()
        if token:
            self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method: str, path: str, body=None, retry: bool = False):
        attempts = 4 if retry else 1
        first = None
        for i in range(attempts):
            res = self.http.request(method, self.api + path, json=body, timeout=30)
            first = first or res.status_code
            if res.status_code in RETRYABLE and i < attempts - 1:
                time.sleep(2 ** i * 0.3)
                continue
            break
        try:
            data = res.json()
        except ValueError:
            data = {}
        return res.status_code, data, first


def campus_clients(campus: str):
    out = outputs(campus)
    api = out["ApiUrl"]
    staff = Client(api, test_user_token(campus, f"staff.test@{campus}.cels.example.com", "staff"))
    student = Client(api, test_user_token(campus, f"student.test@{campus}.cels.example.com", "students"))
    student2 = Client(api, test_user_token(campus, f"student2.test@{campus}.cels.example.com", "students"))
    return out, Client(api), staff, student, student2


def cleanup_item(campus: str, equipment_id: str) -> int:
    """Delete a test item and all of its loans directly in DynamoDB."""
    out = outputs(campus)
    ddb = session.resource("dynamodb")
    loans = ddb.Table(out["LoansTableName"])
    from boto3.dynamodb.conditions import Key
    ids = [i["loanId"] for i in loans.query(IndexName="equipment-index",
                                            KeyConditionExpression=Key("equipmentId").eq(equipment_id))["Items"]]
    with loans.batch_writer() as bw:
        for loan_id in ids:
            bw.delete_item(Key={"loanId": loan_id})
    ddb.Table(out["EquipmentTableName"]).delete_item(Key={"equipmentId": equipment_id})
    return len(ids)
