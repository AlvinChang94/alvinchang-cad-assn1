"""Release the current commit to every campus, safely.

    python scripts/release.py                 # all campuses in infra/campuses/rollout.json
    python scripts/release.py --dry-run       # tests + change-set previews only

Stages
  1. Test      unit tests (moto) and template lint. Any failure stops the release.
  2. Preview   a CloudFormation change set per campus is created and printed.
  3. Canary    deploy to the first campus in the rollout list (the pilot), then
               smoke tests + the live API test suite.
  4. Roll out  remaining campuses one at a time, smoke-tested after each one;
               stop at the first failure.
  5. Rollback  if a campus fails its smoke tests, the last good commit for that
               campus is redeployed automatically from a temporary git worktree.
  6. Record    the released commit is saved per campus in SSM Parameter Store and
               shown in each site's footer (config.json version).
A failed CloudFormation update is already rolled back by CloudFormation itself.
"""
import argparse
import json
import shutil
import subprocess
import sys

import deploy
import smoke
from campus import ROOT, session

ssm = session.client("ssm")


def sh(cmd: list, cwd=ROOT) -> bool:
    print("$ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd).returncode == 0


def last_good(campus: str) -> str | None:
    try:
        return ssm.get_parameter(Name=f"/cels/{campus}/released-commit")["Parameter"]["Value"]
    except ssm.exceptions.ParameterNotFound:
        return None


def record(campus: str, commit: str) -> None:
    ssm.put_parameter(Name=f"/cels/{campus}/released-commit", Value=commit, Type="String", Overwrite=True)


def head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def rollback(campus: str) -> None:
    good = last_good(campus)
    if not good:
        print(f"!! No previous release recorded for {campus}; manual action needed.")
        return
    print(f"!! Rolling {campus} back to {good[:7]}")
    wt = ROOT / ".build" / "rollback"
    if wt.exists():
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=ROOT)
    sh(["git", "worktree", "add", "--detach", str(wt), good])
    try:
        sh([sys.executable, "scripts/deploy.py", "--campus", campus], cwd=wt)
        print(f"!! {campus} rolled back to {good[:7]}; smoke test after rollback:")
        smoke.smoke(campus)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=ROOT)
        shutil.rmtree(wt, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    campuses = json.loads((ROOT / "infra" / "campuses" / "rollout.json").read_text())["order"]
    commit, version = head(), deploy.version()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "backend", "frontend", "infra"], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    if dirty and not args.dry_run:
        sys.exit("Commit your changes first: a release must be reproducible from a git commit.")
    print(f"Releasing {version} ({commit[:7]}) to {campuses}")

    print("\n==== Stage 1: tests ====")
    if not (sh([sys.executable, "-m", "pytest", "tests/unit", "-q"]) and sh(["cfn-lint", "infra/template.yaml"])):
        sys.exit("Stage 1 failed: nothing was deployed.")

    print("\n==== Stage 2: change-set preview ====")
    for c in campuses:
        sh([sys.executable, "scripts/deploy.py", "--campus", c, "--preview"])
        cs = session.client("cloudformation").list_change_sets(StackName=f"cels-{c}")["Summaries"]
        if cs:
            latest = sorted(cs, key=lambda s: s["CreationTime"])[-1]
            changes = session.client("cloudformation").describe_change_set(
                StackName=f"cels-{c}", ChangeSetName=latest["ChangeSetName"])["Changes"]
            print(f"  {c}: {len(changes)} resource change(s): " +
                  ", ".join(f"{x['ResourceChange']['Action']} {x['ResourceChange']['LogicalResourceId']}" for x in changes[:15]))
            session.client("cloudformation").delete_change_set(StackName=f"cels-{c}", ChangeSetName=latest["ChangeSetName"])
    if args.dry_run:
        print("\nDry run complete: nothing deployed.")
        return

    for i, c in enumerate(campuses):
        label = "Stage 3: canary" if i == 0 else f"Stage 4: roll out ({i + 1}/{len(campuses)})"
        print(f"\n==== {label} - campus {c} ====")
        deployed = sh([sys.executable, "scripts/deploy.py", "--campus", c])
        healthy = deployed and smoke.smoke(c, expect_version=version)
        if healthy and i == 0:
            healthy = sh([sys.executable, "tests/api_test.py", "--campus", c])
        if not healthy:
            rollback(c)
            sys.exit(f"Release stopped at campus {c}; later campuses were not touched.")
        record(c, commit)
        print(f"  {c} released at {commit[:7]}")

    print(f"\n==== Stage 6: recorded ====\nRelease {version} is live on {len(campuses)} campus(es).")


if __name__ == "__main__":
    main()
