"""Create (or rebuild) a complete campus with ONE command.

    python scripts/new-campus.py --campus east

Steps: validate the template -> deploy the stack (all infrastructure) ->
upload the website with this campus's config.json -> seed the catalogue ->
create demo accounts -> run smoke tests. Safe to re-run: every step is idempotent.
The campus parameter file infra/campuses/<campus>.json must exist.
"""
import argparse
import subprocess
import sys
import time

import deploy
import smoke
from campus import ROOT


def step(title: str) -> None:
    print(f"\n==== {title} ====", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    args = ap.parse_args()
    t0 = time.time()
    py = sys.executable

    step("1/5 Validate template (cfn-lint)")
    if subprocess.run(["cfn-lint", "infra/template.yaml"], cwd=ROOT).returncode != 0:
        sys.exit("Template failed validation; nothing was deployed.")
    print("template OK")

    step("2/5 Deploy infrastructure and website")
    if subprocess.run([py, "scripts/deploy.py", "--campus", args.campus], cwd=ROOT).returncode != 0:
        sys.exit("Deployment failed (CloudFormation rolled back any partial change).")

    step("3/5 Seed sample catalogue")
    subprocess.run([py, "scripts/seed.py", "--campus", args.campus], cwd=ROOT, check=True)

    step("4/5 Create demo staff and student accounts")
    subprocess.run([py, "scripts/users.py", "--campus", args.campus, "demo-accounts"], cwd=ROOT, check=True)

    step("5/5 Smoke tests")
    ok = smoke.smoke(args.campus, expect_version=deploy.version())
    print(f"\nCampus {args.campus} {'READY' if ok else 'DEPLOYED BUT UNHEALTHY'} in {time.time() - t0:.0f} s")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
