"""Runs when a photo lands in the bucket (S3 ObjectCreated event on uploads/).

1. Checks the file's real signature (magic bytes): a file renamed to .jpg that
   is not an image is deleted, whatever Content-Type the browser claimed.
2. Rejects unsuitable images with Rekognition DetectModerationLabels.
3. Calls Rekognition DetectLabels and maps the labels to one of our
   categories, so the add-equipment form can suggest a category and tags.
   Staff always confirm or change the suggestion (human in the loop).
The result is stored in the Uploads table, read by GET /uploads/{id}/analysis.
"""
import logging
import os
import time
import urllib.parse

import boto3
from botocore.exceptions import ClientError

from common.aws import dynamodb, s3

logger = logging.getLogger()
logger.setLevel(logging.INFO)
rekognition = boto3.client("rekognition")
uploads = dynamodb.Table(os.environ.get("UPLOADS_TABLE", "missing"))

SIGNATURES = {"jpg": [b"\xff\xd8\xff"], "png": [b"\x89PNG\r\n\x1a\n"]}
# Rekognition cannot read the image (e.g. a format it does not support, or a damaged file).
# The photo is then rejected rather than kept unchecked. Other errors (e.g. throttling) are
# raised, so Lambda retries the event and, after the retries, sends it to the dead-letter queue.
UNREADABLE = {"InvalidImageFormatException", "ImageTooLargeException", "InvalidParameterException"}
CATEGORY_LABELS = {
    "Cameras": {"Camera", "Digital Camera", "Video Camera", "Camera Lens", "Lens", "Tripod", "Webcam", "Photography"},
    "Laptops": {"Laptop", "Computer", "Pc", "Notebook", "Computer Hardware", "Computer Keyboard", "Monitor"},
    "VR headsets": {"Goggles", "Headset", "Vr Headset", "Glasses", "Virtual Reality", "Accessories"},
    "Electronics kits": {"Circuit Board", "Printed Circuit Board", "Electronic Chip", "Wiring", "Oscilloscope",
                         "Breadboard", "Electrical Device", "Electronic Component"},
    "Event gear": {"Microphone", "Speaker", "Projector", "Lighting", "Spotlight", "Stage", "Audio", "Amplifier"},
}


def real_type_ok(bucket: str, key: str) -> bool:
    ext = key.rsplit(".", 1)[-1]
    head = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-15")["Body"].read()
    return any(head.startswith(sig) for sig in SIGNATURES.get(ext, []))


def suggest_category(labels: list) -> tuple[str | None, float]:
    scores = {}
    # Only the label itself counts, not its parents: generic parents such as
    # "Electronics" are shared by laptops, cameras and kits alike.
    for label in labels:
        for cat, vocab in CATEGORY_LABELS.items():
            if label["Name"] in vocab:
                scores[cat] = scores.get(cat, 0) + label["Confidence"]
    if not scores:
        return None, 0.0
    best = max(scores, key=scores.get)
    return best, round(min(scores[best], 100.0), 1)


def lambda_handler(event, context):
    for rec in event["Records"]:
        bucket = rec["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(rec["s3"]["object"]["key"])
        result = {"imageKey": key, "analysedAt": int(time.time()), "expireAt": int(time.time()) + 7 * 86400}
        if not real_type_ok(bucket, key):
            s3.delete_object(Bucket=bucket, Key=key)
            result.update(status="REJECTED", reason="The file is not a real JPEG or PNG image.")
        else:
            image = {"S3Object": {"Bucket": bucket, "Name": key}}
            try:
                moderation = rekognition.detect_moderation_labels(Image=image, MinConfidence=80)["ModerationLabels"]
                # Labels only for photos that passed moderation (one Rekognition call saved otherwise).
                labels = [] if moderation else rekognition.detect_labels(
                    Image=image, MaxLabels=15, MinConfidence=70)["Labels"]
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in UNREADABLE:
                    raise
                logger.warning("photo could not be analysed", extra={"key": key, "error": exc.response["Error"]["Code"]})
                s3.delete_object(Bucket=bucket, Key=key)
                result.update(status="REJECTED", reason="The photo could not be checked. Please upload a JPEG or PNG.")
                uploads.put_item(Item=result)
                continue
            if moderation:
                s3.delete_object(Bucket=bucket, Key=key)
                result.update(status="REJECTED", reason="The photo was flagged as unsuitable.",
                              moderation=[m["Name"] for m in moderation])
            else:
                category, score = suggest_category(labels)
                result.update(status="OK", labels=[l["Name"] for l in labels],
                              suggestedCategory=category, score=str(score))
        uploads.put_item(Item=result)
        logger.info("photo analysed", extra={k: v for k, v in result.items() if k != "expireAt"})
    return {"ok": True}
