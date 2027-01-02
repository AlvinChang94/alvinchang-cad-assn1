# IT3122 Campus Equipment Loan System: solution draft

> **Draft for the student to review, rewrite in their own words and complete.**
> Items marked **[YOU]** must be written by you (the brief asks for your own decisions and
> explanations). Screenshots marked **[SCREENSHOT]** must be taken by you from your own
> account. Every figure below comes from a log in `evidence/logs/`, produced by scripts in
> this repo running against account 862378119939 in us-east-1.

**Cover page**

| | |
|---|---|
| Name / Admin no / Module group | **[YOU]** |
| AWS account ID and region | 862378119939, us-east-1 |
| Demo video link | **[YOU]** |
| Git repository | https://github.com/AlvinChang94/alvinchang-cad-assn1 (grant your lecturer access) |
| Live sites | Campus `sit`: https://main.d28im492gfq67y.amplifyapp.com · Campus `east`: https://main.d3lren1s9ptq9e.amplifyapp.com |

**Learner Lab constraints found on day one** (`evidence/logs` and the feasibility probe):
CloudFront, SES, X-Ray and CodeBuild are blocked for the lab role. The design therefore uses
Amplify Hosting (which runs on a managed CDN) instead of CloudFront, SNS instead of SES,
CloudWatch metrics/logs/alarms instead of X-Ray, and a scripted release pipeline instead of
CodeBuild/CodePipeline. All compute uses the provided `LabRole`.

---

## Part 1: Initial website (7%)

### (a) Screenshots [SCREENSHOT]

Take each from `https://main.d28im492gfq67y.amplifyapp.com` with the address bar visible:

1. Home page (`/index.html`): "How borrowing works" four steps and loan rules.
2. Catalogue (`/catalogue.html`), all items; then filtered to one category; then a search (e.g. "camera").
3. The item details dialog.
4. Help & Contact (`/help.html`) with an FAQ expanded.
5. The custom "page not found" page (open any wrong URL, e.g. `/nope`).
6. The site at phone width (browser dev tools, 375 px) to show the responsive layout.
7. Optional but strong: a Lighthouse report (Chrome DevTools → Lighthouse → Accessibility + Best practices).

Supporting terminal evidence: `evidence/logs/part1-02-hosting-checks.log` (HTTP→HTTPS 301,
security headers, Brotli compression 9.8 KB → 2.8 KB).

### (b) How and where the website is hosted (target 100–150 words)

The website is hosted on AWS Amplify Hosting in us-east-1, created by a CloudFormation
template rather than by hand. The site is static HTML, CSS and JavaScript, so it needs no
web server: a deploy script zips the files and uploads them to an Amplify branch, which
serves them from a managed content delivery network. I chose this because it gives HTTPS by
default (plain HTTP is redirected), compression, edge caching and automatic scaling, with
no servers to patch and almost no cost. Security headers (HSTS, Content-Security-Policy,
X-Frame-Options, nosniff, Referrer-Policy) are set in the template. I first planned a
private S3 bucket behind CloudFront, but the Learner Lab blocks CloudFront, and an S3
website endpoint would be HTTP-only and need a public bucket. An EC2 web server would cost
money every hour and need patching.

*(≈135 words; recount after editing.)*

### (c) Zip

`Part 1.zip` = the repository at tag `part-1` (`frontend/`, `infra/`, `scripts/`).

### (d) AI-assisted work

**What AI helped with (factual, keep):** the page layouts and CSS, the catalogue filter and
search script, the SVG illustration generator and sample data, the Amplify CloudFormation
resource and the deploy script were generated with Claude Code (Claude, in VS Code), from my
assignment brief and my own planning document. I reviewed and tested the output
(curl checks in `evidence/logs/part1-02-hosting-checks.log`).

**One design decision I made myself: availability badges and an "Available now" filter.**
*(Draft built from my own notes; reword before submitting.)*
I identified the main user need as "what can I borrow today?". Each card only ended with a
plain line such as "3 of 3 available", so a student had to read all 17 cards to find
something on the shelf. I designed a badge with three states (Available, Only N left when 1–2
units remain, Currently out), each with a colour, an icon and words, so it does not rely on
colour alone, with the "3 of 3" count kept in smaller text. An "Available now" checkbox hides
items with no units. The filters are kept in the URL (`?category=Cameras&available=1`), so a
filtered view can be shared as a link and the Back button works, and the result count is
announced to screen readers. I rejected sorting by availability because it would break up the
category grouping, and still leave students reading numbers instead of scanning a badge.
AI wrote the code to my specification; I checked colour contrast (all badges above 4.5:1) and
tested the filter, the URL and the Back button.

---

## Part 2: Equipment, loans and a database (5%)

### (e) Screenshots [SCREENSHOT]

**Before you start.** Refresh the Learner Lab credentials, then create the demo logins
(one staff, two students). The passwords go to `.build/demo-accounts-sit.json`, which is
git-ignored; never paste them into this document.

```
python scripts/reset_demo.py --campus sit --yes      # optional: clean catalogue, no old loans
python scripts/users.py --campus sit demo-accounts
```

Use a normal browser window for one account and a private (incognito) window for the
other, so two people can be signed in at once. Keep the address bar visible in every
screenshot, so it is clear that each page came from the AWS address.

**Features (staff and catalogue)**

1. Staff (`staff.demo@…`) → **Staff** → *Add equipment*: choose a JPEG or PNG. Screenshot the
   preview and the suggested category, then the "Added … to the catalogue" message.
2. *View in catalogue* → the new item's details. DevTools (F12) → Network → click the photo
   request: the URL has `X-Amz-Signature` and `X-Amz-Expires`, so the photo came from the private
   bucket through a short-lived signed URL. Paste the same URL without the part after `?` into
   a new tab: S3 answers `AccessDenied`. Screenshot both.
3. The catalogue filtered by one category, then searched (e.g. "camera"), then with
   *Available now* ticked.

**Requirement: each loan is recorded with the borrower, item, request date, due date and status**

4. Student (`student.demo@…`) → open an item → choose *Collect on* and *Return by* → *Request
   this item*. Screenshot the form with the dates, then the message "1 unit has been requested
   and held for you while staff approve it". The stock badge drops by one.
5. Show the date rules: choose a collection date less than 3 days away, or a return date on or
   before the collection date, and press *Request this item*. Screenshot the browser's refusal.
   The API applies the same rules (checked in `api_test.py`).
6. Student → **My Loans**: the loan shows the item, *Requested*, the request date, the
   collection date and the due date.
7. Staff → **Staff** → *Loan queue*, *Requested* tab: the same loan with the borrower's name and
   email. Screenshot.
8. AWS console → DynamoDB → Tables → `cels-sit-loans` → *Explore table items* → open the loan.
   Screenshot the whole record: `borrowerId`, `borrowerName`, `borrowerEmail` (borrower);
   `equipmentId`, `equipmentName` (item); `requestDate`; `startDate`; `dueDate`; `loanStatus`.
9. Walk the status through its life, screenshotting the loan queue tab and My Loans each time:
   - *Approve* → **On loan** (the student's row says when to collect).
   - *Record return* → **Returned**.
   - **Overdue:** request and approve a second loan. In DynamoDB, edit its `dueDate` to yesterday,
     e.g. `2026-12-31T09:30:00Z`. Then run the hourly job now:
     `aws lambda invoke --function-name cels-sit-sweeper --region us-east-1 sweep.json`.
     The loan moves to the *Overdue* tab. Say in the caption that you moved the due date to
     demonstrate the rule.
10. Staff → *Details* on that loan: the full record (borrower's email, request time, collection
    and due dates, loan length, who approved it) and its *History*, i.e. every status change with
    who made it and when (the audit trail in Part 3).

**Requirement: the same unit cannot be lent to two students, even at the same moment**

11. In the UI: staff adds an item with **1 unit**. Both students open it in their own window,
    and both see "Only 1 left". Student 1 requests it (success). Student 2, whose page still
    says 1 left, then requests it and gets "Sorry, no units of this item are available right
    now." Screenshot both windows side by side.
12. Truly simultaneous requests (clicking cannot be simultaneous, so a script does it). Each
    request comes from a real signed-in test student and goes through the live API:
    ```
    python tests/concurrency_test.py --campus sit --requests 100 --units 1 --keep | tee evidence/v2/part2-concurrency-1.log
    python tests/concurrency_test.py --campus sit --requests 100 --units 5 | tee evidence/v2/part2-concurrency-5.log
    ```
    Screenshot the summary lines (1 and 5 successes, the rest `409 NO_UNITS`). With `--keep`,
    also screenshot that item in DynamoDB: `availableUnits` is 0, never negative, and
    `cels-sit-loans` holds exactly one loan for it.
13. The control experiment: the same race against a deliberately naive read-then-write version.
    ```
    python tests/naive_baseline.py --campus sit | tee evidence/v2/part2-naive.log
    ```
    It hands the single unit to many students, which shows why the transaction is needed.
14. Code: screenshot `request_loan` in `backend/src/common/loanops.py`. It is one
    `TransactWriteItems` call with `availableUnits >= :one` on the item and
    `attribute_not_exists(loanId)` on the loan.
15. The full API test (33 checks, including staff refused, bad dates refused, double request
    with the same token giving the same loan, and the second student refused):
    `python tests/api_test.py --campus sit | tee evidence/v2/part2-api.log`.

### (f) Database design [SCREENSHOT DynamoDB console: each table's keys, indexes, capacity mode, PITR]

| Table | Partition key | Sort key | Indexes | Purpose |
|-------|---------------|----------|---------|---------|
| `cels-sit-equipment` | `equipmentId` | – | `category-name-index` (PK `category`, SK `nameLower`) | catalogue by category, sorted by name |
| `cels-sit-loans` | `loanId` | – | `borrower-index` (`borrowerId`, `requestDate`); `status-due-index` (`loanStatus`, `dueDate`); `equipment-index` (`equipmentId`, `requestDate`, INCLUDE projection) | my loans; staff queue and due/overdue sweeps; history of an item |
| `cels-sit-users` (Part 3) | `userId` | – | – | alert preferences + SNS subscription |
| `cels-sit-audit` (Part 3) | `entityKey` | `eventKey` | TTL `expireAt` | append-only change history |
| `cels-sit-uploads` (Part 3) | `imageKey` | – | TTL `expireAt` | photo check / Rekognition results |

All tables: on-demand capacity, encryption at rest, point-in-time recovery (except the
short-lived uploads table).

| Access pattern | How it is served |
|----------------|------------------|
| Browse a category | Query `category-name-index` (already sorted by name) |
| Browse all | Five category queries in parallel (no table scan) |
| Search | Same queries + `contains(searchText, :q)` filter on a lower-case name+description field |
| My Loans | Query `borrower-index` with the user id taken from the verified token |
| Staff queue | Query `status-due-index` for one status |
| Due soon / overdue | Query `status-due-index` with a `dueDate` range (Part 3 sweep) |

### (g) Database choice, design and double-lending (target 150–250 words)

I chose Amazon DynamoDB with on-demand capacity. The access patterns are few and known in
advance, and each is served by a key or index query rather than a scan: equipment by
category (sorted by name), a student's loans, the staff queue by status, and loans due
before a date. On-demand capacity scales with traffic and costs nothing when idle.
Relational RDS would give joins and ad-hoc SQL, but bills every hour and needs a VPC.
OpenSearch was rejected on cost; a contains filter on a lower-case search field suffices.

Double lending is prevented by one TransactWriteItems call: decrement `availableUnits` only
if it is at least 1, and create the loan only if its id does not exist. Both succeed or
neither does. The loan id is a hash of borrower, item and a per-click request token, so a
double-click or retry returns the original loan instead of taking another unit. Rejecting,
cancelling, expiring and returning are also transactions, guarded so that stock can never
exceed `totalUnits`. A unit stays held from request to return, so an item with no stock
cannot be requested even for non-overlapping dates; per-date booking is future work (p).

Evidence: 100 simultaneous requests for one unit produced exactly one success and 99
"no units" responses; for five units, exactly five. A deliberately naive read-then-write
version, run against the same tables in the same way, gave one unit to all 50 students
(`part2-05`, `part2-06`). A further 33 functional checks all pass (`part2-04`).

*(≈246 words; recount after editing.)*

### (h) Zip

`Part 2.zip` = repository at tag `part-2`.

### (i) AI-assisted work

**Functions/queries AI helped with (factual):** `request_loan` and `transition` in
`backend/src/common/loanops.py` (the transactions), the equipment queries in
`backend/src/equipment.py`, the presigned upload in `uploads.py`, the Cognito PKCE sign-in in
`frontend/js/auth.js`, and the concurrency and naive-baseline test scripts. All were
generated with Claude Code and tested live (logs `part2-04` to `part2-06`).

**How one of them works, in your own words: [YOU]**

---

## Part 3: Enhancing the system (8%)

### (j) Architecture diagram

`docs/architecture.png` (source `docs/architecture.svg`). Consider redrawing it in draw.io
with the official AWS icons for the report.

### (k) Design per requirement

**1. Different types of users.** *Services:* Amazon Cognito user pool with `staff` and
`students` groups, hosted sign-in page (authorisation code + PKCE), PreSignUp trigger
(only school email domains may self-register), PostConfirmation trigger (new users join
`students`), API Gateway JWT authoriser, and a group check inside every Lambda. Staff can
only be created or promoted with an admin script that needs AWS credentials. Only students
can request loans: a staff account is refused with 403, so nobody can approve their own
request (the brief: "students may request … only staff may … approve"). Students' loan
lists always use the user id from the verified token. *Why:* managed, audited sign-in with
password policy, email verification and recovery; two independent layers of authorisation.
*Alternative considered:* a home-made users table with password hashing and session
tokens: more code to secure, nothing gained.
*Evidence:* `part2-04` (student refused with 403 on add equipment, approve, return, staff
queue; another student's loan returns 404), `part3-06` (non-school email refused; new
sign-up auto-added to `students`).

**2. Notifications.** *Services:* EventBridge hourly rule → `sweeper` Lambda; SNS topics;
DynamoDB Streams → `new-item-alerts` Lambda; SQS dead-letter queue. The sweep (a) expires
requests not approved in 48 h and releases the unit, (b) sends one reminder per loan due in
the next 48 h, (c) marks overdue loans and alerts the staff topic. Each step is a conditional
write, so a retry or second run sends nothing twice (run #2: 0/0/0). Each user has a single
email subscription to the user topic, whose **filter policy** selects messages addressed to
them *or* new items in categories they follow; the stream Lambda publishes new items with a
`category` attribute, and SNS does the fan-out. *Why:* event-driven, no polling or loops over
subscribers, near-zero cost. SES is blocked in the Learner Lab, so SNS email is used.
*Alternatives:* one EventBridge Scheduler entry per loan (exact timing but many schedules to
manage), Step Functions wait states, SES with my own subscriber loop.
*Evidence:* `part3-06` (reminder, overdue, expiry, approval and new-item messages captured
from the SQS archive queue). **[SCREENSHOT]** also subscribe your own school email on the
**Alerts** page, confirm it, and screenshot a real reminder / new-item email; set
`AlertEmail` in `infra/campuses/sit.json` to receive staff/ops emails.

**3. Reliability, scalability, performance.**

| Concern | Implementation | Evidence |
|---------|----------------|----------|
| Scale | Lambda, DynamoDB on-demand, Amplify CDN scale automatically; API throttling 100 rps / burst 200 protects the backend | load test: 5,629 requests in 60 s (93 req/s), 0 errors (`part3-07`) |
| Speed | API p50 280 ms, p95 315 ms from Singapore (≈200 ms of that is the round trip to us-east-1); SDK clients created once per container; parallel category queries; 15 s public cache on catalogue responses; Brotli compression; arm64 functions | `part3-07`, `part1-02` |
| Contention | server retries TransactionConflict with backoff + jitter; client retries 429/5xx with backoff; POST retries are safe because of the idempotency token | first-attempt 503s in `part2-05` resolved to clean 409s |
| Fail gracefully | errors returned as friendly JSON (never stack traces); a failure in one function does not affect others | failure drill: loans function disabled → 503 for loans, catalogue still 200, alarm in ALARM within about a minute, restored (`part3-08`) |
| No data loss | PITR on all tables, S3 versioning, SQS DLQ after retries, partial-batch retries on streams | template |

*Alternatives:* DAX/ElastiCache (hourly cost, not needed at this latency), provisioned
concurrency (paid; cold starts are acceptable here), multi-region (beyond the brief and
the lab is limited to us-east-1).

**4. Further improvements (substantial).**

* **Approval workflow with automatic expiry:** requests hold a unit until staff approve or
  reject; unapproved requests expire after 48 h and the unit is released; the borrower is
  notified at each step.
* **Audit trail:** DynamoDB Streams on loans and equipment → `audit-writer` → append-only
  audit table (who, what, before, after, when; kept 1 year by TTL). Staff see a loan's
  history from the queue. Evidence: `part3-06` (REQUESTED → ON_LOAN → OVERDUE → RETURNED,
  with `system:sweeper` as the actor for the automatic step).
* **Smart, safe photo uploads:** an S3 event triggers `photo-check`, which verifies the real
  file signature (a renamed non-image is deleted), runs Rekognition moderation, and uses
  Rekognition labels to suggest a category on the staff form (staff confirm it). Evidence:
  `part3-06` (laptop photo → "Laptops"; fake JPEG rejected and cannot be saved).
* **Observability:** structured JSON logs (14-day retention), API access logs, a CloudWatch
  dashboard and five alarms (API 5xx, p95 latency, loans errors/throttles, sweeper errors,
  dead letters) that notify an ops SNS topic.

### (l) Screenshots of code, settings and proof [SCREENSHOT]

Suggested set: Cognito user pool → Groups and Lambda triggers; API Gateway → Authorization
(JWT); a student's 403 response (browser dev tools, or `part2-04`); EventBridge rule
`cels-sit-loan-sweep`; SNS topic subscriptions with a filter policy; a real reminder email;
the staff overdue alert; DynamoDB audit table items; the Staff page loan History panel; the
photo suggestion on the Add equipment form; the CloudWatch dashboard `cels-sit`; the alarm
history after the failure drill; plus the code: `loanops.py` transaction, `sweeper.py`,
`notify.filter_policy`, `photo_check.py`.

### (m) Monthly cost estimate and staying within budget

Assumptions per campus: 2,000 students, 50,000 API requests, 8 GB of site traffic, 5,000
emails, 200 photos a month. Prices are us-east-1 list prices without free tier;
**recheck in the AWS Pricing Calculator before submitting.**

| Service | Basis | Estimate / month |
|---------|-------|------------------|
| Amplify Hosting | 8 GB served × $0.15 + storage | ≈ $1.20 |
| API Gateway HTTP API | 50k × $1.00 per million | ≈ $0.05 |
| Lambda (arm64, 512 MB) | ≈ 60k invocations, ≈ 10k GB-s | ≈ $0.15 |
| DynamoDB on-demand + PITR | < 1M request units, < 1 GB | ≈ $0.30 |
| S3 photos | < 1 GB + requests | ≈ $0.05 |
| Cognito | < 10,000 monthly active users | $0.00 |
| SNS email | 5,000 × $2 per 100k | ≈ $0.10 |
| SQS, EventBridge schedule | well inside free allowances | ≈ $0.00 |
| Rekognition | 200 × (labels + moderation) $0.001 each | ≈ $0.40 |
| CloudWatch | 1 dashboard ($3, or free as one of the first 3), ≈ 6 alarm metrics, ≈ 0.3 GB logs | ≈ $0.75–$3.75 |
| **Total per campus** | | **≈ $3–$6** |

How it stays in budget: nothing bills by the hour while idle (no EC2, RDS, NAT gateway, load
balancer, OpenSearch, ElastiCache or WAF); on-demand capacity; 14-day log retention; TTL
removes temporary data; one dashboard per campus; test data is deleted by the test scripts;
`scripts/remove-campus.py` removes a whole campus. **[SCREENSHOT]** the Learner Lab budget
panel showing the amount used.

### (n) AI-assisted work

**Feature AI helped with most (factual):** the notification design and code: SNS filter
policies, the hourly sweep and the stream consumers (Claude Code).

**One setting or line you checked or changed: [YOU]**

---

## Part 4: Automation and multi-campus roll-out (5%)

### (o) Automation design and steps

* **One template, one stack per campus.** `infra/template.yaml` (AWS SAM / CloudFormation)
  defines everything: Amplify app, DynamoDB tables, S3 bucket, Cognito pool, groups and
  triggers, HTTP API, 11 Lambda functions, EventBridge rule, SNS topics, SQS queues,
  log groups, alarms and dashboard. Every name contains the campus id, so campuses coexist
  in one account. `LabRoleArn` is a parameter because the lab cannot create IAM roles.
* **Consistency.** The only difference between campuses is the parameter file
  `infra/campuses/<campus>.json` (name, loan days, reminder window, email domains, alert
  email). Every campus is built from the same commit. `scripts/drift.py` runs CloudFormation
  drift detection on every campus.
* **New campus in one command:** `python scripts/new-campus.py --campus east` → lint →
  deploy stack and website (config.json generated from stack outputs) → seed catalogue →
  demo accounts → 7 smoke tests.
* **Evidence:** second campus `east` created in **219 s** with 7/7 smoke checks
  (`part4-01`); the full 30-check API suite passed on `east` (`part4-02`); isolation check:
  a loan at `east` does not appear at `sit`, stock changed only at `east`, and a `sit` token
  is rejected by the `east` API (`part4-03`).
* **Drift:** the first drift check reported two resources as modified on both campuses
  (`part4-04`). Investigation showed false positives from representation differences
  (Amplify stores the headers as compact JSON; API Gateway stores the log ARN without `:*`).
  Release 1.1.0 rewrites both in the stored form. **[TO RE-RUN]** after deploying 1.1.0,
  run `python scripts/drift.py` and screenshot the IN_SYNC result.
* **[SCREENSHOT]** CloudFormation console with `cels-sit` and `cels-east`; both sites side
  by side (different campus names in the header); key sections of the template; the
  terminal output of `new-campus.py`.

### (p) Testing and delivering updates, and the future plan (target 150–250 words)

Every change goes through `scripts/release.py`. Stage one runs offline unit tests (moto
mocks DynamoDB) on the loan rules and the photo-category mapping, and lints the template;
any failure stops the release before AWS is touched. Stage two creates and prints a
CloudFormation change set for every campus, so the exact resources that will change are
visible first. Stage three deploys to a canary campus (the pilot, `east`) and runs the
smoke tests plus the 33-check API suite. Stage four rolls out to the remaining campuses one
at a time, smoke-testing each and stopping at the first failure. If a campus fails its
tests, the script automatically redeploys the last good commit for that campus (recorded
in SSM Parameter Store); a failed CloudFormation update is already rolled back by
CloudFormation. Each site's config.json records the released version, which the smoke tests check.

Future enhancements: QR-code labels for scan-to-borrow and scan-to-return; date-based reservations (today a request holds a unit until it
is returned, so an item with no stock cannot be booked for later dates) and waiting lists; single sign-on with each campus's identity provider through
Cognito federation; CodePipeline with a manual approval gate and Lambda traffic shifting
(CodeDeploy canaries) when a full AWS account is available; StackSets for one account per
campus; and usage analytics with Athena to guide purchasing.

*(≈222 words; recount after editing.)*

### (q) AI-assisted work

**[YOU]**: describe one thing AI got wrong or missed in the automation and how it was fixed
(see the suggestions given separately; all of the candidates are real and appear in the
commit history).

---

## (r) Demo video (≤ 5 min, your own voice) [YOU]

| Time | Show |
|------|------|
| 0:00–0:30 | Problem and the architecture diagram |
| 0:30–1:15 | Public site over HTTPS, catalogue filter and search |
| 1:15–2:15 | Student sign-in and request; staff adds equipment with photo (suggested category), approves, records return |
| 2:15–3:00 | Student refused a staff action; run `tests/concurrency_test.py` (1 winner of 100) |
| 3:00–3:45 | Notification emails, audit history, CloudWatch dashboard |
| 3:45–4:45 | `new-campus.py` output and both campuses side by side |
| 4:45–5:00 | Cost and next steps |

---

## Appendix A: AI use log (draft rows; complete the last two columns yourself)

| Date | Part | Tool | What you asked for | What you kept | What you changed, and why | How you checked it |
|------|------|------|--------------------|---------------|---------------------------|--------------------|
| 2026-12-21 | 1 | Claude Code (Claude Opus 5.5, VS Code) | Build and deploy the initial website from the brief and my plan; Learner Lab service check | Pages, CSS, catalogue script, SVG generator, Amplify template, deploy script | AI found CloudFront blocked and switched hosting to Amplify. **[YOU: your own changes]** | curl checks (`part1-02`), **[YOU: browser/Lighthouse checks]** |
| 2026-12-21 | 2 | Claude Code | DynamoDB design, loans API with transactions, Cognito sign-in, uploads, tests | Tables/indexes, Lambda code, frontend pages, test scripts | Fixed during testing: Lambda code was packaged empty because `aws cloudformation package` ignores SAM Globals. **[YOU]** | 30/30 API checks, concurrency test, naive baseline (`part2-*`) |
| 2026-12-21 | 3 | Claude Code | Roles, notifications, sweep, audit, Rekognition, alarms/dashboard | Template resources and Lambda code | Fixed after the first live test run: sweeper crash (empty key value), wrong photo category (generic parent labels), fixture attribution. **[YOU]** | 10/19 then 19/19 checks (`part3-04`, `part3-06`), load test, failure drill |
| 2026-12-21 | 4 | Claude Code | One-command campus, release pipeline with rollback, drift check | Scripts, second campus parameters | Fixed: stale Amplify job blocking deploys; false drift (header format, log ARN). **[YOU]** | Second campus 7/7 smoke + 30/30 API, isolation test, drift result |
| 2026-12-21 | All | Claude Code | Draft of this solution document and diagram | Structure and factual sections | **[YOU: rewrite explanations in your own words]** | Checked each figure against `evidence/logs` |
| 2026-12-29 | 1, 3, 4 | Claude Code | Rebuild in a new Learner Lab account; fix the failed deploy; build my availability badge and filter design; Singapore time in emails | Region and Amplify headers fixes, automatic clean-up of a failed first stack, badge/filter code, help page fixes | AI's 1.1.0 headers change had dropped the required `customHeaders` key (broke every new campus); deploy script relied on the CLI's default region. **[YOU]** | Stack events, cfn-lint, unit tests, headless-browser test of filters and Back button, contrast check, **[YOU: your own browser check]** |
| 2027-01-01 | 2, 3 | Claude Code | My design changes: only students borrow; students choose collection and return dates (at least 3 days' notice, at least 1 day long); staff add-equipment flow; demo reset script | Role check, date rules (server and form), tests, reset script | **[YOU: e.g. the limits you chose, the wording you changed]** | Unit tests (26), headless-browser tests with a mock API, **[YOU: live api_test run and browser check]** |

## Appendix B: AI declaration [YOU]

Tick the second box ("I used AI tools…"), sign and date it, but only after you have read,
tested and can explain every part (the declaration says so).
