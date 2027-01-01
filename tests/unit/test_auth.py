"""Offline unit tests for the role checks in common/auth.py.

Run: python -m pytest tests/unit -q
"""
import pathlib
import sys

import pytest

SRC = pathlib.Path(__file__).resolve().parents[2] / "backend" / "src"
sys.path.insert(0, str(SRC))

from common.auth import require_staff, require_student  # noqa: E402
from common.http import ApiError  # noqa: E402


def event(groups):
    # The HTTP API passes list claims as a string such as "[staff students]".
    claims = {"sub": "u1", "email": "u1@example.com", "cognito:groups": f"[{' '.join(groups)}]"}
    return {"requestContext": {"authorizer": {"jwt": {"claims": claims}}}}


def test_student_may_borrow():
    assert require_student(event(["students"])).user_id == "u1"


@pytest.mark.parametrize("groups", [["staff"], ["staff", "students"]])
def test_staff_may_not_borrow(groups):
    # Staff approve loans, so they must not be able to request one (even if also in students).
    with pytest.raises(ApiError) as err:
        require_student(event(groups))
    assert err.value.status == 403


def test_student_may_not_use_staff_actions():
    with pytest.raises(ApiError) as err:
        require_staff(event(["students"]))
    assert err.value.status == 403


def test_signed_out_is_401():
    with pytest.raises(ApiError) as err:
        require_student({"requestContext": {}})
    assert err.value.status == 401
