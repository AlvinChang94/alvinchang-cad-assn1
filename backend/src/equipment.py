"""Equipment API.

GET   /equipment?category=&q=   public  - live catalogue, filtered and searched
GET   /equipment/{id}            public  - one item
POST  /equipment                 staff   - add an item (photo uploaded first via /uploads)
PATCH /equipment/{id}            staff   - change description or add/remove units
"""
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from common.auth import require_staff
from common.aws import CATEGORIES, EQUIPMENT_TABLE, PHOTOS_BUCKET, dynamodb, now_iso, s3
from common.http import ApiError, body_json, handle, respond

table = dynamodb.Table(EQUIPMENT_TABLE)
uploads = dynamodb.Table(os.environ.get("UPLOADS_TABLE", "missing"))
CATEGORY_INDEX = "category-name-index"
PUBLIC_FIELDS = ("equipmentId", "name", "category", "description", "totalUnits", "availableUnits",
                 "imageUrl", "createdAt", "suggestedLabels")
IMAGE_KEY_RE = re.compile(r"^uploads/[0-9a-f-]{36}\.(jpg|png|webp)$")


def public_view(item: dict) -> dict:
    out = {k: item[k] for k in PUBLIC_FIELDS if k in item}
    if item.get("imageKey"):
        # Photos stay in a private bucket; the browser gets a short-lived signed URL.
        out["imageUrl"] = s3.generate_presigned_url(
            "get_object", Params={"Bucket": PHOTOS_BUCKET, "Key": item["imageKey"]}, ExpiresIn=3600)
    return out


def query_category(category: str, needle: str) -> list:
    """One Query against the category index; results come back sorted by name."""
    kwargs = {"IndexName": CATEGORY_INDEX, "KeyConditionExpression": Key("category").eq(category)}
    if needle:
        kwargs["FilterExpression"] = Attr("searchText").contains(needle)
    items, start = [], None
    while True:
        if start:
            kwargs["ExclusiveStartKey"] = start
        page = table.query(**kwargs)
        items.extend(page["Items"])
        start = page.get("LastEvaluatedKey")
        if not start:
            return items


def list_equipment(event):
    qs = event.get("queryStringParameters") or {}
    category = (qs.get("category") or "").strip()
    needle = (qs.get("q") or "").strip().lower()[:60]
    if category and category not in CATEGORIES:
        raise ApiError(400, "BAD_CATEGORY", f"Category must be one of: {', '.join(CATEGORIES)}")
    categories = [category] if category else CATEGORIES
    # Query each category partition in parallel instead of scanning the whole table.
    with ThreadPoolExecutor(max_workers=len(categories)) as pool:
        results = list(pool.map(lambda c: query_category(c, needle), categories))
    items = sorted((i for chunk in results for i in chunk), key=lambda i: (i["category"], i["nameLower"]))
    # Short public cache: the catalogue is read far more often than it changes,
    # and the loan transaction (not this number) is what guarantees stock.
    return respond(200, {"items": [public_view(i) for i in items], "count": len(items)}, cache_seconds=15)


def get_equipment(event):
    item = table.get_item(Key={"equipmentId": event["pathParameters"]["id"]}).get("Item")
    if not item:
        raise ApiError(404, "NOT_FOUND", "No such equipment.")
    return respond(200, public_view(item))


def _text(data: dict, field: str, lo: int, hi: int) -> str:
    value = str(data.get(field, "")).strip()
    if not lo <= len(value) <= hi:
        raise ApiError(400, "BAD_INPUT", f"{field} must be {lo}-{hi} characters.")
    return value


def _units(value, lo: int, hi: int, field: str) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "BAD_INPUT", f"{field} must be a whole number.") from exc
    if not lo <= n <= hi:
        raise ApiError(400, "BAD_INPUT", f"{field} must be between {lo} and {hi}.")
    return n


def create_equipment(event):
    user = require_staff(event)
    data = body_json(event)
    name = _text(data, "name", 3, 80)
    description = _text(data, "description", 10, 600)
    category = data.get("category")
    if category not in CATEGORIES:
        raise ApiError(400, "BAD_CATEGORY", f"Category must be one of: {', '.join(CATEGORIES)}")
    units = _units(data.get("totalUnits"), 1, 500, "totalUnits")
    image_key = data.get("imageKey") or None
    if image_key:
        if not IMAGE_KEY_RE.match(image_key):
            raise ApiError(400, "BAD_IMAGE", "imageKey must come from the upload endpoint.")
        try:
            s3.head_object(Bucket=PHOTOS_BUCKET, Key=image_key)
        except ClientError as exc:
            raise ApiError(400, "BAD_IMAGE", "Upload the photo before saving the item.") from exc
        check = uploads.get_item(Key={"imageKey": image_key}).get("Item") or {}
        if check.get("status") == "REJECTED":
            raise ApiError(400, "BAD_IMAGE", check.get("reason", "The photo was rejected."))

    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30]
    now = now_iso()
    item = {
        "equipmentId": f"{slug}-{uuid.uuid4().hex[:6]}",
        "name": name, "nameLower": name.lower(), "category": category, "description": description,
        "searchText": f"{name} {description}".lower(),
        "totalUnits": units, "availableUnits": units,
        "createdAt": now, "createdBy": user.email, "updatedAt": now, "updatedBy": user.email,
    }
    if image_key:
        item["imageKey"] = image_key
    labels = data.get("suggestedLabels")
    if isinstance(labels, list):
        item["suggestedLabels"] = [str(x)[:40] for x in labels[:10]]
    table.put_item(Item=item, ConditionExpression="attribute_not_exists(equipmentId)")
    return respond(201, public_view(item))


def update_equipment(event):
    user = require_staff(event)
    equipment_id = event["pathParameters"]["id"]
    data = body_json(event)
    names = {"#u": "updatedAt", "#b": "updatedBy"}
    values = {":now": now_iso(), ":by": user.email}
    sets = ["#u = :now", "#b = :by"]
    adds, condition = [], "attribute_exists(equipmentId)"

    if "description" in data:
        desc = _text(data, "description", 10, 600)
        item = table.get_item(Key={"equipmentId": equipment_id}, ProjectionExpression="#n",
                              ExpressionAttributeNames={"#n": "name"}).get("Item") or {}
        sets += ["description = :d", "searchText = :s"]
        values[":d"], values[":s"] = desc, f"{item.get('name', '')} {desc}".lower()
    if "addUnits" in data:
        delta = _units(data["addUnits"], -500, 500, "addUnits")
        if delta:
            adds.append("totalUnits :delta, availableUnits :delta")
            values[":delta"] = delta
            if delta < 0:
                # Units can only be removed if they are on the shelf, never from active loans.
                condition += " AND availableUnits >= :need"
                values[":need"] = -delta
    expr = "SET " + ", ".join(sets) + (" ADD " + ", ".join(adds) if adds else "")
    try:
        new = table.update_item(Key={"equipmentId": equipment_id}, UpdateExpression=expr,
                                ConditionExpression=condition, ExpressionAttributeNames=names,
                                ExpressionAttributeValues=values, ReturnValues="ALL_NEW")["Attributes"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(409, "CANNOT_UPDATE", "Item not found, or those units are currently on loan.") from exc
        raise
    return respond(200, public_view(new))


lambda_handler = handle({
    "GET /equipment": list_equipment,
    "GET /equipment/{id}": get_equipment,
    "POST /equipment": create_equipment,
    "PATCH /equipment/{id}": update_equipment,
})
