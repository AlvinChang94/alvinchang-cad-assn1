"""Check that every campus still matches the template (CloudFormation drift detection).

    python scripts/drift.py
"""
import json
import time

from campus import ROOT, session

cfn = session.client("cloudformation")


def main() -> None:
    campuses = json.loads((ROOT / "infra" / "campuses" / "rollout.json").read_text())["order"]
    for c in campuses:
        stack = f"cels-{c}"
        detection = cfn.detect_stack_drift(StackName=stack)["StackDriftDetectionId"]
        while True:
            status = cfn.describe_stack_drift_detection_status(StackDriftDetectionId=detection)
            if status["DetectionStatus"] != "DETECTION_IN_PROGRESS":
                break
            time.sleep(3)
        print(f"{stack}: {status['StackDriftStatus']} ({status.get('DriftedStackResourceCount', 0)} drifted resources)")
        drifted = cfn.describe_stack_resource_drifts(StackName=stack, StackResourceDriftStatusFilters=["MODIFIED", "DELETED"])
        for d in drifted["StackResourceDrifts"]:
            print(f"   {d['StackResourceDriftStatus']}: {d['LogicalResourceId']} ({d['ResourceType']})")


if __name__ == "__main__":
    main()
