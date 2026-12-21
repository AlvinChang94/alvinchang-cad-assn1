"""Offline unit tests for the loan rules, using moto to mock DynamoDB.

Run: python -m pytest tests/unit -q
These run in seconds without AWS credentials and are the first stage of every release.
"""
import importlib
import os
import pathlib
import sys

import boto3
import pytest
from moto import mock_aws

SRC = pathlib.Path(__file__).resolve().parents[2] / "backend" / "src"
sys.path.insert(0, str(SRC))


class FakeUser:
    def __init__(self, uid, email="s@example.com", staff=False):
        self.user_id, self.email, self.name = uid, email, uid
        self.is_staff = staff


@pytest.fixture()
def ops(monkeypatch):
    for k, v in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
                 "EQUIPMENT_TABLE": "eq", "LOANS_TABLE": "loans", "LOAN_DAYS": "7"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="us-east-1")
        ddb.create_table(TableName="eq", BillingMode="PAY_PER_REQUEST",
                         KeySchema=[{"AttributeName": "equipmentId", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "equipmentId", "AttributeType": "S"}])
        ddb.create_table(TableName="loans", BillingMode="PAY_PER_REQUEST",
                         KeySchema=[{"AttributeName": "loanId", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "loanId", "AttributeType": "S"}])
        ddb.Table("eq").put_item(Item={"equipmentId": "cam", "name": "Camera", "category": "Cameras",
                                       "totalUnits": 2, "availableUnits": 2})
        import common.aws
        import common.loanops
        importlib.reload(common.aws)
        importlib.reload(common.loanops)
        yield common.loanops, ddb


def stock(ddb):
    return ddb.Table("eq").get_item(Key={"equipmentId": "cam"})["Item"]["availableUnits"]


def test_request_takes_one_unit(ops):
    loanops, ddb = ops
    status, loan = loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    assert status == 201 and loan["loanStatus"] == "REQUESTED"
    assert stock(ddb) == 1


def test_same_token_is_idempotent(ops):
    loanops, ddb = ops
    s1, l1 = loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    s2, l2 = loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    assert (s1, s2) == (201, 200) and l1["loanId"] == l2["loanId"]
    assert stock(ddb) == 1


def test_no_units_left_gives_409(ops):
    loanops, ddb = ops
    loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    loanops.request_loan(FakeUser("u2"), "cam", "token-0002")
    with pytest.raises(loanops.ApiError) as err:
        loanops.request_loan(FakeUser("u3"), "cam", "token-0003")
    assert err.value.status == 409 and err.value.code == "NO_UNITS"
    assert stock(ddb) == 0


def test_return_twice_never_inflates_stock(ops):
    loanops, ddb = ops
    _, loan = loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    loanops.transition(loan["loanId"], ("REQUESTED",), "ON_LOAN", "staff", release_unit=False)
    loanops.transition(loan["loanId"], ("ON_LOAN", "OVERDUE"), "RETURNED", "staff", release_unit=True)
    with pytest.raises(loanops.ApiError) as err:
        loanops.transition(loan["loanId"], ("ON_LOAN", "OVERDUE"), "RETURNED", "staff", release_unit=True)
    assert err.value.status == 409
    assert stock(ddb) == 2


def test_cannot_approve_a_cancelled_request(ops):
    loanops, ddb = ops
    _, loan = loanops.request_loan(FakeUser("u1"), "cam", "token-0001")
    loanops.transition(loan["loanId"], ("REQUESTED",), "CANCELLED", "u1", release_unit=True)
    with pytest.raises(loanops.ApiError):
        loanops.transition(loan["loanId"], ("REQUESTED",), "ON_LOAN", "staff", release_unit=False)
    assert stock(ddb) == 2


def test_loan_id_is_deterministic(ops):
    loanops, _ = ops
    assert loanops.make_loan_id("a", "b", "c") == loanops.make_loan_id("a", "b", "c")
    assert loanops.make_loan_id("a", "b", "c") != loanops.make_loan_id("a", "b", "d")
