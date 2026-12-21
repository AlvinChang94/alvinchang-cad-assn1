"""Photo upload API.

POST /uploads  staff - returns a presigned POST so the browser uploads the photo
                       straight to the private photos bucket. The signed policy
                       fixes the key, the content type, the size range and a
                       5-minute expiry, so the URL cannot be reused for anything else.
"""
import uuid

from common.auth import require_staff
from common.aws import PHOTOS_BUCKET, s3
from common.http import ApiError, body_json, handle, respond

ALLOWED = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MIN_BYTES, MAX_BYTES = 1024, 5 * 1024 * 1024


def create_upload(event):
    require_staff(event)
    content_type = body_json(event).get("contentType")
    if content_type not in ALLOWED:
        raise ApiError(400, "BAD_TYPE", "Photos must be JPEG, PNG or WebP.")
    key = f"uploads/{uuid.uuid4()}.{ALLOWED[content_type]}"
    post = s3.generate_presigned_post(
        Bucket=PHOTOS_BUCKET,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", MIN_BYTES, MAX_BYTES]],
        ExpiresIn=300,
    )
    return respond(201, {"imageKey": key, "upload": post, "maxBytes": MAX_BYTES})


lambda_handler = handle({"POST /uploads": create_upload})
