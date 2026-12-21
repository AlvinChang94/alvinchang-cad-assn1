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
