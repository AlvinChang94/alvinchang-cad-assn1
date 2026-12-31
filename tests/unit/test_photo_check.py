"""Category suggestion from Rekognition labels.

The laptop case uses the exact labels Rekognition returned in the first live test
(evidence/logs/part3-04-feature-tests.log), which the first version mapped wrongly
to "Electronics kits" because it also scored generic parent labels.
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "backend" / "src"))
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")

from photo_check import suggest_category  # noqa: E402


def labels(*pairs):
    return [{"Name": n, "Confidence": c, "Parents": [{"Name": "Electronics"}, {"Name": "Hardware"}]} for n, c in pairs]


def test_laptop_photo_is_suggested_as_laptops():
    observed = labels(("Computer", 99), ("Electronics", 99), ("Pc", 99), ("Laptop", 98), ("Screen", 97),
                      ("Computer Hardware", 95), ("Hardware", 95), ("Monitor", 90), ("Mailbox", 72))
    assert suggest_category(observed)[0] == "Laptops"


def test_camera_photo():
    assert suggest_category(labels(("Camera", 99), ("Digital Camera", 97), ("Electronics", 99)))[0] == "Cameras"


def test_microphone_photo():
    assert suggest_category(labels(("Microphone", 98), ("Electrical Device", 80)))[0] == "Event gear"


def test_unrelated_photo_gets_no_suggestion():
    assert suggest_category(labels(("Cat", 99), ("Pet", 97))) == (None, 0.0)


class _Fake:
    """Records calls; stands in for the S3, Rekognition and DynamoDB clients."""
    def __init__(self, **methods):
        self.calls = []
        for name, fn in methods.items():
            setattr(self, name, self._record(name, fn))

    def _record(self, name, fn):
        def call(**kw):
            self.calls.append((name, kw))
            return fn(**kw)
        return call


def test_photo_rekognition_cannot_read_is_rejected_and_deleted(monkeypatch):
    """A file Rekognition cannot read must be removed, never kept unchecked."""
    import io
    from botocore.exceptions import ClientError
    import photo_check

    def unreadable(**_):
        raise ClientError({"Error": {"Code": "InvalidImageFormatException", "Message": "Request has invalid image format"}},
                          "DetectModerationLabels")

    s3 = _Fake(get_object=lambda **_: {"Body": io.BytesIO(b"\xff\xd8\xff" + b"\0" * 20)}, delete_object=lambda **_: {})
    rek = _Fake(detect_moderation_labels=unreadable, detect_labels=lambda **_: {"Labels": []})
    table = _Fake(put_item=lambda **_: {})
    monkeypatch.setattr(photo_check, "s3", s3)
    monkeypatch.setattr(photo_check, "rekognition", rek)
    monkeypatch.setattr(photo_check, "uploads", table)

    photo_check.lambda_handler({"Records": [{"s3": {"bucket": {"name": "b"}, "object": {"key": "uploads/x.jpg"}}}]}, None)

    assert ("delete_object", {"Bucket": "b", "Key": "uploads/x.jpg"}) in s3.calls
    saved = table.calls[0][1]["Item"]
    assert saved["status"] == "REJECTED" and "JPEG or PNG" in saved["reason"]
    assert not any(name == "detect_labels" for name, _ in rek.calls)


def test_photo_throttling_is_retried_not_rejected(monkeypatch):
    """A temporary Rekognition error is raised so Lambda retries; the photo is kept."""
    import io
    import pytest
    from botocore.exceptions import ClientError
    import photo_check

    def busy(**_):
        raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}}, "DetectModerationLabels")

    s3 = _Fake(get_object=lambda **_: {"Body": io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"\0" * 20)}, delete_object=lambda **_: {})
    monkeypatch.setattr(photo_check, "s3", s3)
    monkeypatch.setattr(photo_check, "rekognition", _Fake(detect_moderation_labels=busy))
    monkeypatch.setattr(photo_check, "uploads", _Fake(put_item=lambda **_: {}))

    with pytest.raises(ClientError):
        photo_check.lambda_handler({"Records": [{"s3": {"bucket": {"name": "b"}, "object": {"key": "uploads/y.png"}}}]}, None)
    assert not any(name == "delete_object" for name, _ in s3.calls)
