"""Remove a campus completely.

    python scripts/remove-campus.py --campus east --yes

Empties the versioned photos bucket (CloudFormation cannot delete a non-empty
bucket), then deletes the stack and waits for it to finish.
"""
import argparse
import sys

from campus import outputs, session


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--yes", action="store_true", help="confirm deletion")
    args = ap.parse_args()
    if not args.yes:
        sys.exit(f"This deletes campus {args.campus} and ALL its data. Re-run with --yes to confirm.")
    bucket = outputs(args.campus)["PhotosBucketName"]
    s3 = session.resource("s3").Bucket(bucket)
    s3.object_versions.delete()
    print(f"Emptied {bucket}")
    cfn = session.client("cloudformation")
    cfn.delete_stack(StackName=f"cels-{args.campus}")
    print(f"Deleting stack cels-{args.campus} ...")
    cfn.get_waiter("stack_delete_complete").wait(StackName=f"cels-{args.campus}", WaiterConfig={"Delay": 15, "MaxAttempts": 80})
    print("Deleted.")


if __name__ == "__main__":
    main()
