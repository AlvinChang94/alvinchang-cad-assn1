"""AWS clients and settings, created once per Lambda container (outside the handler)
so warm invocations reuse connections."""
import datetime as dt
import os

import boto3
from botocore.config import Config

_cfg = Config(retries={"max_attempts": 4, "mode": "adaptive"}, connect_timeout=2, read_timeout=5)

dynamodb = boto3.resource("dynamodb", config=_cfg)
ddb_client = boto3.client("dynamodb", config=_cfg)
s3 = boto3.client("s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))

EQUIPMENT_TABLE = os.environ.get("EQUIPMENT_TABLE", "")
LOANS_TABLE = os.environ.get("LOANS_TABLE", "")
PHOTOS_BUCKET = os.environ.get("PHOTOS_BUCKET", "")
LOAN_DAYS = int(os.environ.get("LOAN_DAYS", "7"))

CATEGORIES = ["Cameras", "Laptops", "VR headsets", "Electronics kits", "Event gear"]


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_in(days: float = 0, hours: float = 0) -> str:
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=days, hours=hours)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")
