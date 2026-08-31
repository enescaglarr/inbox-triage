# AWS Deployment

Running the three daily jobs unattended, inside AWS's always-free allowances.

This section is only needed for unattended daily runs. Everything above works without any AWS account.

The pipeline runs **inside Lambda itself** — there is no EC2 instance to start, keep patched or shut down:

```
EventBridge Scheduler (3 rules, UTC)
      │  invokes 3x daily
      ▼
   Lambda: lambda_function.lambda_handler
      ├─ reads the OAuth token from SSM Parameter Store
      ├─ runs the pipeline (fetch → classify → label → draft → summarise)
      ├─ writes the refreshed token back to SSM
      ├─ archives the summary to S3       (optional)
      └─ emails the summary via SNS       (optional)
```

**Why this stays free.** Lambda's 1M requests + 400,000 GB-seconds per month and SNS's 1,000 email deliveries per month are *always free* — they don't expire after 12 months the way EC2's allowance does. EventBridge Scheduler gives 14M invocations/month free. Three runs a day is 90 invocations/month: at 1024 MB and ~2 minutes each that's roughly 10,800 GB-seconds, about **2.7% of the perpetual free allowance**. SSM standard parameters are free.

> The one line item that isn't perpetual is S3. At a few MB a month it rounds to pennies, but if you want a hard zero, set `ENABLE_S3_ARCHIVE=false` on the function — you still get the SNS email and the full run log in CloudWatch.

### Step 1 — Publish your OAuth app (do this first)

**If you skip this, the scheduled job dies after seven days.** While the OAuth consent screen is in **Testing** status, Google revokes refresh tokens after 7 days.

1. Google Cloud Console → **APIs & Services → OAuth consent screen**
2. Click **Publish app** and confirm

Because `gmail.modify` is a restricted scope you'll still see the "unverified app" warning when authorizing — that's fine for personal use with your own account. What matters is that the refresh token stops expiring.

### Step 2 — Authorize locally and upload the token

Lambda has no browser, so you complete the consent flow on your own machine and publish the result to SSM Parameter Store.

```sh
python main.py                        # completes consent, writes token.json
python scripts/upload_token.py        # pushes it to SSM as a SecureString
python scripts/upload_token.py --check   # confirm what is stored
```

`--check` prints the account, scopes and whether a refresh token is present. If it reports the refresh token is missing, revoke the app at [myaccount.google.com/permissions](https://myaccount.google.com/permissions), delete `token.json`, and run `python main.py` again — Google only issues a refresh token on a fresh consent.

### Step 3 — Create the SNS topic (optional, for the summary email)

1. AWS Console → **SNS → Create topic**, type **Standard**, name `gmail-organizer-notifications`
2. **Create subscription** → Protocol **Email** → your address
3. Click the link in the confirmation email — without this no notification is ever delivered
4. Copy the Topic ARN; you'll set it as a Lambda environment variable

### Step 4 — Build the deployment package

```sh
./scripts/build_lambda.sh
```

This downloads Linux wheels regardless of the machine you build on, so it works from macOS without Docker. Output is `build/gmail-organizer-lambda.zip`, around 23 MB — comfortably under Lambda's 50 MB direct-upload limit.

`boto3` isn't packaged (the Lambda runtime already has it) and neither are Flask or python-dotenv (the simulator's dependencies; Lambda gets its settings from the function's own environment variables).

If your function uses arm64 rather than x86_64, build with `LAMBDA_PLATFORM=manylinux2014_aarch64 ./scripts/build_lambda.sh`.

### Step 5 — Create the Lambda function

AWS Console → **Lambda → Create function**:

| Setting | Value |
|---|---|
| Name | `gmail-organizer` |
| Runtime | **Python 3.12** |
| Architecture | `x86_64` (must match the build platform) |
| Handler | `lambda_function.lambda_handler` |
| Timeout | **15 min** (Configuration → General configuration) |
| Memory | **1024 MB** |

Upload the zip under **Code → Upload from → .zip file**.

Then set the environment variables under **Configuration → Environment variables**:

| Key | Value |
|---|---|
| `LLM_PROVIDER` | `groq` |
| `GROQ_API_KEY` | your key |
| `TIMEZONE` | `Europe/Istanbul` |
| `TZ_LABEL` | `TRT` |
| `SNS_TOPIC_ARN` | the ARN from Step 3 (omit to skip email) |
| `S3_BUCKET` | your bucket (only if archiving) |
| `ENABLE_S3_ARCHIVE` | `false` unless you created a bucket |

`TOKEN_STORE=ssm` and `STATUS_DIR=/tmp` are set by the handler itself, so you don't need to add them.

> Memory is worth tuning: Lambda scales CPU with memory, so 1024 MB often finishes faster *and cheaper* than 512 MB. Either way you're inside the free tier at this volume.

### Step 6 — Grant the function its permissions

**Configuration → Permissions** → click the execution role name → **Add permissions → Create inline policy** → JSON:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "TokenStore",
      "Effect": "Allow",
      "Action": ["ssm:GetParameter", "ssm:PutParameter"],
      "Resource": "arn:aws:ssm:us-east-1:YOUR_ACCOUNT_ID:parameter/gmail-organizer/oauth-token"
    },
    {
      "Sid": "TokenEncryption",
      "Effect": "Allow",
      "Action": ["kms:Decrypt", "kms:Encrypt"],
      "Resource": "*",
      "Condition": {
        "StringEquals": {"kms:ViaService": "ssm.us-east-1.amazonaws.com"}
      }
    },
    {
      "Sid": "Notifications",
      "Effect": "Allow",
      "Action": "sns:Publish",
      "Resource": "arn:aws:sns:us-east-1:YOUR_ACCOUNT_ID:gmail-organizer-notifications"
    }
  ]
}
```

Replace `YOUR_ACCOUNT_ID` and the region. Add an `s3:PutObject` statement for your bucket only if `ENABLE_S3_ARCHIVE=true`. The `kms:ViaService` condition scopes the key access to SSM, so this policy can't decrypt anything else in the account.

### Step 7 — Test it

**Test** tab → create an event with `{}` → **Test**.

An empty payload makes the handler derive the slot from the current time, exactly as the schedule will. To replay a specific window instead, use `{"slot": "morning"}`. The response looks like:

```json
{
  "statusCode": 200, "slot": "afternoon", "threads": 7, "emails": 11,
  "categories": {"urgent": 1, "important": 3, "promotions": 3},
  "skipped": 2, "drafts": 2, "errors": 0
}
```

The full executive summary is in the CloudWatch log for the invocation.

### Step 8 — Schedule the three runs

**EventBridge → Scheduler → Schedules → Create schedule**, three times. Cron expressions are **UTC** and EventBridge does not read your `TIMEZONE` variable — though EventBridge Scheduler does have its own timezone selector, which is simpler than converting by hand:

| Schedule name | Local time | Cron (if you pick Istanbul) | Cron (if you leave it UTC) |
|---|---|---|---|
| `gmail-organizer-morning` | 09:00 | `0 9 * * ? *` | `0 6 * * ? *` |
| `gmail-organizer-afternoon` | 14:00 | `0 14 * * ? *` | `0 11 * * ? *` |
| `gmail-organizer-evening` | 17:00 | `0 17 * * ? *` | `0 14 * * ? *` |

Pick **Europe/Istanbul** in the schedule's timezone dropdown and use the third column — then the AWS schedule and the pipeline's own windows stay in step automatically.

For each schedule: Target → **AWS Lambda → Invoke** → `gmail-organizer`. Leave the payload empty (or `{}`). Turn **off** the flexible time window so runs land on the hour.

> AWS cron has six fields: `minute hour day-of-month month day-of-week year`. Exactly one of day-of-month / day-of-week must be `?`.

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `No usable Gmail token in SSM parameter …` | The token was never uploaded, or the parameter name/region differs | Run `python scripts/upload_token.py`, then `--check` to confirm the name and region match the function's |
| `AccessDeniedException` on `ssm:GetParameter` | The inline policy is missing or the ARN doesn't match | Recheck Step 6 — the parameter ARN must match `SSM_TOKEN_PARAMETER` exactly |
| `invalid_grant: Token has been expired or revoked` | The consent screen is still in **Testing**, so Google revoked the refresh token after 7 days | Do Step 1, then re-authorize and re-upload the token |
| Works for a while, then fails after a password change | Changing your Google password revokes tokens holding Gmail scopes | Re-run `python main.py` and `python scripts/upload_token.py` |
| `Task timed out after 900.00 seconds` | A very large backlog of threads | Run more often so each window is smaller, or raise memory to speed up the LLM round-trips |
| `Unable to import module 'lambda_function'` | The zip was built for the wrong architecture, or the handler string is wrong | Handler must be `lambda_function.lambda_handler`; rebuild with the `LAMBDA_PLATFORM` matching the function |
| Runs succeed but no email arrives | The SNS subscription was never confirmed, or `SNS_TOPIC_ARN` isn't set | Confirm the subscription from your inbox; check the variable |
| Nothing runs at the scheduled time | The schedule's timezone doesn't match the cron you entered | Use the timezone dropdown and the local-time column in the table above |

