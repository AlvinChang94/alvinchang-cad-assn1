# Campus Equipment Loan System (CELS)

IT3122 Cloud Application Development project. A serverless web application, built in the
AWS Academy Learner Lab (us-east-1), where students borrow equipment and staff manage
equipment and loans. One CloudFormation (SAM) stack is one campus.

| Part | What | Where in this repo | Git tag |
|------|------|--------------------|---------|
| 1 | Static site on Amplify Hosting | `frontend/` (static mode), `infra/template.yaml` (hosting) | `part-1` |
| 2 | DynamoDB, loans API, Cognito sign-in, photo uploads | `backend/src/`, `frontend/js/`, `tests/` | `part-2` |
| 3 | Roles, notifications, sweep, audit, photo recognition, observability | `backend/src/`, `infra/template.yaml` | `part-3` |
| 4 | One-command campus roll-out and safe release | `scripts/`, `infra/campuses/` | `part-4` |

## Architecture

```mermaid
flowchart LR
  U[Student / staff browser] -->|HTTPS| AMP[Amplify Hosting<br/>static site + CDN]
  U -->|sign in: code + PKCE| COG[Cognito user pool<br/>groups: staff, students]
  U -->|HTTPS + JWT| API[API Gateway HTTP API<br/>JWT authoriser, throttling]
  U -->|presigned POST / GET| S3[(S3 photos bucket<br/>private, versioned)]
  COG -.->|PreSignUp / PostConfirmation| TRIG[Lambda triggers]
  API --> LF[Lambda: equipment, loans,<br/>uploads, preferences, audit API]
  LF --> DDB[(DynamoDB: equipment, loans,<br/>users, audit, uploads)]
  S3 -->|ObjectCreated| PC[Lambda photo-check] --> REK[Rekognition] 
  PC --> DDB
  EB[EventBridge hourly rule] --> SW[Lambda sweeper]
  SW --> DDB
  DDB -->|Streams| NI[Lambda new-item alerts]
  DDB -->|Streams| AU[Lambda audit writer] --> DDB
  SW & NI & LF --> SNS[SNS topics: user notifications,<br/>staff alerts]
  SNS -->|email, filtered per user| U
  SNS --> ARC[SQS notification archive]
  SW & NI & AU & PC -.->|after retries| DLQ[SQS dead-letter queue]
  CW[CloudWatch dashboard + alarms] --> OPS[SNS ops alarms]
```

## Prerequisites

* Python 3.12 with `pip install boto3 requests pillow cfn-lint`
* AWS CLI v2, with Learner Lab credentials in the environment (`AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`) or a named profile. **Never commit them.**
* Region `us-east-1`. The scripts look up the account id and use the existing `LabRole`.

## Deploy or update a campus (one command)

```bash
python scripts/new-campus.py --campus sit          # first time: stack + seed + demo users + smoke tests
python scripts/deploy.py --campus sit              # later: infrastructure + website
python scripts/deploy.py --campus sit --site-only  # website only (about 20 s)
python scripts/deploy.py --campus sit --preview    # show the change set, change nothing
python scripts/reset_demo.py --campus sit          # show what a reset to the demo data would delete
python scripts/reset_demo.py --campus sit --yes    # reset: no loans, only the sample items, no uploaded photos
```

Campus settings live in `infra/campuses/<campus>.json`. The template and code are the same
for every campus; the parameter file is the only difference.

## Tests (run against a deployed campus)

```bash
python tests/api_test.py --campus sit                       # 31 functional / role / state checks
python tests/concurrency_test.py --campus sit --units 1 --requests 100
python tests/naive_baseline.py --campus sit                 # negative control: oversells
python tests/part3_test.py --campus sit                     # notifications, sweep, audit, photos
python tests/load_test.py --campus sit --workers 25 --seconds 60
python -m pytest tests/unit -q                              # offline unit tests (moto)
```

Raw outputs of every run used in the report are in `evidence/logs/`.

## Accounts

* Students self-register on the hosted sign-in page with a school email address
  (`AllowedEmailDomains`), and are put in the `students` group automatically.
* Staff are created or promoted only with AWS credentials:
  `python scripts/users.py --campus sit add-staff someone@school.edu.sg "Name"` or `promote`.
* `python scripts/users.py --campus sit demo-accounts` creates demo staff/student logins;
  their passwords are written to `.build/` (git-ignored).

## Remove a campus

```bash
python scripts/remove-campus.py --campus np2   # empties the photos bucket, deletes the stack
```

## Learner Lab constraints and how the design handles them

| Constraint | Effect on the design |
|------------|----------------------|
| CloudFront not permitted | Static site on Amplify Hosting (HTTPS, managed CDN, custom headers). |
| SES not permitted | All email through SNS with per-subscriber filter policies. |
| No IAM role creation | Every function uses `LabRole` (template parameter `LabRoleArn`). |
| X-Ray, CodeBuild not permitted | Observability via CloudWatch metrics, JSON logs, dashboard, alarms; releases via scripted pipeline. |
| US$50 budget | Serverless and on-demand only: nothing is billed per hour while idle. |
