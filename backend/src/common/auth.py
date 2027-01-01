"""Identity helpers.

API Gateway's JWT authoriser has already verified the Cognito token's signature,
issuer, audience and expiry before the Lambda runs. These helpers read the
verified claims and enforce roles inside the function as a second check
(defence in depth), so a mis-configured route can never expose a staff action.
"""
from dataclasses import dataclass

from .http import ApiError

STAFF = "staff"
STUDENTS = "students"


@dataclass(frozen=True)
class User:
    user_id: str
    email: str
    name: str
    groups: frozenset

    @property
    def is_staff(self) -> bool:
        return STAFF in self.groups

    @property
    def role(self) -> str:
        return "staff" if self.is_staff else ("student" if STUDENTS in self.groups else "none")


def _parse_groups(raw) -> frozenset:
    # HTTP API passes list claims as a string such as "[staff students]".
    if raw is None:
        return frozenset()
    if isinstance(raw, list):
        return frozenset(raw)
    return frozenset(g for g in str(raw).strip("[]").replace(",", " ").split() if g)


def get_user(event, required: bool = True):
    claims = (event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}) or {}).get("claims")
    if not claims:
        if required:
            raise ApiError(401, "UNAUTHENTICATED", "Please sign in.")
        return None
    user = User(
        user_id=claims["sub"],
        email=claims.get("email", ""),
        name=claims.get("name") or claims.get("email", "").split("@")[0],
        groups=_parse_groups(claims.get("cognito:groups")),
    )
    if required and user.role == "none":
        raise ApiError(403, "NO_ROLE", "Your account has not been given a role yet.")
    return user


def require_staff(event) -> User:
    user = get_user(event)
    if not user.is_staff:
        raise ApiError(403, "STAFF_ONLY", "Only staff can do this.")
    return user


def require_student(event) -> User:
    """Borrowing is for students only. Staff approve loans, so a staff account that
    could also borrow could approve its own request."""
    user = get_user(event)
    if user.role != "student":
        raise ApiError(403, "STUDENTS_ONLY", "Only students can borrow equipment. Staff manage loans from the Staff dashboard.")
    return user
