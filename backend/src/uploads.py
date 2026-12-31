"""Photo upload API.

POST /uploads  staff - returns a presigned POST so the browser uploads the photo
                       straight to the private photos bucket. The signed policy
                       fixes the key, the content type, the size range and a
                       5-minute expiry, so the URL cannot be reused for anything else.
"""
import os
import re
import uuid

from common.auth import require_staff
from common.aws import PHOTOS_BUCKET, dynamodb, s3
from common.http import ApiError, body_json, handle, respond

# JPEG and PNG only: the formats Rekognition can check (moderation and labels).
ALLOWED = {"image/jpeg": "jpg", "image/png": "png"}
MIN_BYTES, MAX_BYTES = 1024, 5 * 1024 * 1024
uploads = dynamodb.Table(os.environ.get("UPLOADS_TABLE", "missing"))
ID_RE = re.compile(r"^[0-9a-f-]{36}\.(jpg|png)$")


def create_upload(event):
    require_staff(event)
    content_type = body_json(event).get("contentType")
    if content_type not in ALLOWED:
        raise ApiError(400, "BAD_TYPE", "Photos must be JPEG or PNG.")
    key = f"uploads/{uuid.uuid4()}.{ALLOWED[content_type]}"
    post = s3.generate_presigned_post(
        Bucket=PHOTOS_BUCKET,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", MIN_BYTES, MAX_BYTES]],
        ExpiresIn=300,
    )
    return respond(201, {"imageKey": key, "upload": post, "maxBytes": MAX_BYTES})


def analysis(event):
    """Result of the photo check / Rekognition labelling (written by photo_check.py)."""
    require_staff(event)
    upload_id = event["pathParameters"]["id"]
    if not ID_RE.match(upload_id):
        raise ApiError(400, "BAD_INPUT", "Unknown upload id.")
    item = uploads.get_item(Key={"imageKey": f"uploads/{upload_id}"}).get("Item")
    if not item:
        return respond(202, {"status": "PENDING"})
    return respond(200, {k: item[k] for k in ("status", "reason", "labels", "suggestedCategory", "score") if k in item})


lambda_handler = handle({"POST /uploads": create_upload, "GET /uploads/{id}/analysis": analysis})
