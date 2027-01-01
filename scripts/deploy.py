"""Deploy one campus of the Campus Equipment Loan System.

    python scripts/deploy.py --campus sit              # infrastructure + website
    python scripts/deploy.py --campus sit --site-only  # website only (fast)
    python scripts/deploy.py --campus sit --preview    # show the change set, apply nothing

Credentials are read from the normal AWS environment variables / profile.
Nothing secret is written to disk or to the repository.
"""
import argparse
import datetime as dt
import io
import json
import pathlib
import shutil
import subprocess
import sys
import time
import zipfile

import boto3
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "template.yaml"
CAMPUSES = ROOT / "infra" / "campuses"
BUILD = ROOT / ".build"
REGION = "us-east-1"


def log(msg: str) -> None:
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd: list[str]) -> None:
    log("$ " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=ROOT, text=True)
    if proc.returncode != 0:
        sys.exit(f"Command failed with exit code {proc.returncode}")


def version() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001 - version is cosmetic
        sha = "local"
    base = (ROOT / "VERSION").read_text().strip() if (ROOT / "VERSION").exists() else "0.0.0"
    return f"{base}+{sha}"


def campus_params(campus: str, account: str) -> dict:
    path = CAMPUSES / f"{campus}.json"
    if not path.exists():
        sys.exit(f"No parameter file {path}. Copy an existing one and edit it.")
    params = json.loads(path.read_text())
    if "LabRoleArn:" in TEMPLATE.read_text():
        params.setdefault("LabRoleArn", f"arn:aws:iam::{account}:role/LabRole")
    return params


def ensure_artifact_bucket(s3, account: str) -> str:
    name = f"cels-artifacts-{account}-{REGION}"
    try:
        s3.head_bucket(Bucket=name)
    except Exception:  # noqa: BLE001
        log(f"Creating artifact bucket {name}")
        s3.create_bucket(Bucket=name)
        s3.put_public_access_block(Bucket=name, PublicAccessBlockConfiguration={
            "BlockPublicAcls": True, "IgnorePublicAcls": True,
            "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    return name


def clear_failed_create(cfn, campus: str) -> None:
    """A stack whose FIRST creation failed is left in ROLLBACK_COMPLETE: it holds no resources and
    CloudFormation refuses to update it, so the only way forward is to delete it and create it again."""
    name = f"cels-{campus}"
    try:
        status = cfn.describe_stacks(StackName=name)["Stacks"][0]["StackStatus"]
    except cfn.exceptions.ClientError:
        return  # no stack yet
    if status == "ROLLBACK_COMPLETE":
        log(f"{name} is in ROLLBACK_COMPLETE (its first creation failed); deleting the empty stack")
        cfn.delete_stack(StackName=name)
        cfn.get_waiter("stack_delete_complete").wait(StackName=name)


def deploy_infra(campus: str, params: dict, bucket: str, preview: bool) -> None:
    BUILD.mkdir(exist_ok=True)
    packaged = BUILD / f"packaged-{campus}.yaml"
    # --region on every CLI call: the CLI otherwise uses ~/.aws/config, which may name another region.
    run(["aws", "cloudformation", "package", "--region", REGION, "--template-file", str(TEMPLATE),
         "--s3-bucket", bucket, "--s3-prefix", f"cels/{campus}", "--output-template-file", str(packaged)])
    cmd = ["aws", "cloudformation", "deploy", "--region", REGION, "--template-file", str(packaged),
           "--stack-name", f"cels-{campus}", "--capabilities", "CAPABILITY_AUTO_EXPAND",
           "--no-fail-on-empty-changeset", "--tags", "app=cels", f"campus={campus}",
           "--parameter-overrides", *[f"{k}={v}" for k, v in params.items()]]
    if preview:
        cmd.append("--no-execute-changeset")
    run(cmd)


def stack_outputs(cfn, campus: str) -> dict:
    stack = cfn.describe_stacks(StackName=f"cels-{campus}")["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def build_site(outputs: dict, params: dict) -> bytes:
    site = BUILD / "site"
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(ROOT / "frontend", site)
    config = {
        "campusId": params["CampusId"],
        "campusName": params.get("CampusName", params["CampusId"]),
        "version": version(),
        # Longest loan a student may choose here; the API enforces the same LoanDays value.
        "maxLoanDays": int(params.get("LoanDays", 7)),
    }
    # Only present once the backend exists (Part 2 onwards).
    for key, out in [("apiUrl", "ApiUrl"), ("cognitoDomain", "CognitoDomain"),
                     ("cognitoClientId", "UserPoolClientId"), ("siteUrl", "SiteUrl")]:
        if out in outputs:
            config[key] = outputs[out]
    (site / "config.json").write_text(json.dumps(config, indent=2))
    log(f"config.json: {json.dumps(config)}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(site.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(site).as_posix())
    return buf.getvalue()


def deploy_site(amplify, app_id: str, zip_bytes: bytes) -> None:
    # A previous upload that died part-way leaves a PENDING job, which blocks new deployments.
    for job in amplify.list_jobs(appId=app_id, branchName="main", maxResults=10)["jobSummaries"]:
        if job["status"] in ("PENDING", "PROVISIONING", "RUNNING"):
            log(f"Cancelling unfinished Amplify job {job['jobId']} ({job['status']})")
            amplify.stop_job(appId=app_id, branchName="main", jobId=job["jobId"])
    for attempt in range(1, 4):
        dep = amplify.create_deployment(appId=app_id, branchName="main")
        log(f"Uploading site bundle ({len(zip_bytes) // 1024} KB) for Amplify job {dep['jobId']} (attempt {attempt})")
        try:
            put = requests.put(dep["zipUploadUrl"], data=zip_bytes, headers={"Content-Type": "application/zip"},
                               timeout=120)
            put.raise_for_status()
            break
        except requests.RequestException as exc:
            # A dropped connection here happened once in testing; a new deployment job is safe to retry.
            log(f"Upload failed ({exc.__class__.__name__}); retrying")
            try:
                amplify.stop_job(appId=app_id, branchName="main", jobId=dep["jobId"])
            except Exception:  # noqa: BLE001 - a job that never started cannot be stopped
                pass
            time.sleep(5 * attempt)
    else:
        sys.exit("Site upload failed 3 times")
    amplify.start_deployment(appId=app_id, branchName="main", jobId=dep["jobId"])
    for _ in range(60):
        status = amplify.get_job(appId=app_id, branchName="main", jobId=dep["jobId"])["job"]["summary"]["status"]
        if status in ("SUCCEED", "FAILED", "CANCELLED"):
            log(f"Amplify deployment {status}")
            if status != "SUCCEED":
                sys.exit(1)
            return
        time.sleep(3)
    sys.exit("Timed out waiting for Amplify deployment")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    ap.add_argument("--site-only", action="store_true")
    ap.add_argument("--preview", action="store_true", help="create a change set but do not execute it")
    args = ap.parse_args()

    session = boto3.Session(region_name=REGION)
    account = session.client("sts").get_caller_identity()["Account"]
    params = campus_params(args.campus, account)
    log(f"Campus {args.campus} -> stack cels-{args.campus} in {account}/{REGION}, version {version()}")

    if not args.site_only:
        bucket = ensure_artifact_bucket(session.client("s3"), account)
        if not args.preview:
            clear_failed_create(session.client("cloudformation"), args.campus)
        deploy_infra(args.campus, params, bucket, args.preview)
        if args.preview:
            return

    # Learner Lab can leave the stream triggers disabled after a session ends (see campus.py).
    from campus import enable_stream_triggers
    for fixed in enable_stream_triggers(args.campus):
        log(f"Re-enabled stream trigger {fixed}")

    outputs = stack_outputs(session.client("cloudformation"), args.campus)
    deploy_site(session.client("amplify"), outputs["AmplifyAppId"], build_site(outputs, params))
    log("Stack outputs:")
    for k, v in sorted(outputs.items()):
        print(f"    {k:28} {v}")


if __name__ == "__main__":
    main()
