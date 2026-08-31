# Inbox Triage

[![CI](https://github.com/enescaglarr/inbox-triage/actions/workflows/ci.yml/badge.svg)](https://github.com/enescaglarr/inbox-triage/actions/workflows/ci.yml)

Inbox Triage is an AI email assistant that triages your inbox on a schedule. Three times a day it fetches the mail that arrived since the last run, groups it into threads, and asks an LLM to classify each thread as **urgent**, **important**, **promotions** or **skip** — then applies a colour-coded Gmail label, saves a draft reply where one is expected, and produces an executive summary of the window. It pairs a Python pipeline (Gmail API + Groq / Gemini / Ollama / Bedrock) with a Flask web simulator for replaying any single run by hand, plus an optional AWS deployment for hands-free daily operation.

## Measured accuracy

The classifier is evaluated against a 23-email corpus whose correct label is known, covering the cases that are easy to get wrong: a deadline that has already passed, a system report showing failures versus one showing success, marketing that contains a real deadline, an incident that resolved itself.

| Provider | Model | Accuracy | Time | Rate-limit waits |
|---|---|---|---|---|
| Gemini | `gemini-3.5-flash-lite` | **22/23 (96%)** | 43s | 0 |
| Groq | `openai/gpt-oss-120b` | 20/23 (87%) | 222s | 20 |

Those numbers came from actually running the eval, and it earned its keep: the first run scored 78% and 83%, and the report showed *why* — the prompt defined "urgent" almost entirely in terms of dates, so it missed a live production incident with no date in it, and over-promoted deadlines that were weeks away. Tightening the urgent/important boundary to two explicit rules moved Gemini from 18/23 to 22/23 and Groq from 19/23 to 20/23.

Reproduce it with `python scripts/benchmark_providers.py`; see [Benchmarking the providers](#benchmarking-the-providers).

## Quick Start

For anyone who just wants the commands — see the [Detailed Setup Guide](#detailed-setup-guide) below for explanations, verification steps, and troubleshooting.

```sh
# 1. Clone and install
git clone https://github.com/enescaglarr/inbox-triage.git
cd inbox-triage
python3.12 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. Add your Gmail OAuth client
# Download it from Google Cloud Console and save it as credentials.json in this folder

# 3. Configure environment
cp .env.example .env
# open .env and fill in GROQ_API_KEY (or GEMINI_API_KEY) — see the AI Provider Guide below

# 4. Authorize Gmail once (opens a browser consent screen)
python main.py

# 5. Run the web simulator
python web_app.py
```

Open http://127.0.0.1:8000. AWS is not needed for the simulator — labelling, drafting and summarising all work with just a Gmail OAuth client and one LLM API key.

## Detailed Setup Guide

### 1. Install prerequisites

You need Python 3.12 and Git. A Google account is required for the Gmail API; everything else is optional.

| Tool | Check if installed | Install if missing |
|---|---|---|
| Python 3.12 | `python3.12 --version` | [python.org/downloads](https://www.python.org/downloads/) |
| Git | `git --version` | [git-scm.com/downloads](https://git-scm.com/downloads) |
| Ollama *(optional, for fully local runs)* | `ollama --version` | [ollama.com](https://ollama.com) |

If you have several Python versions installed, use the launcher to pin 3.12 explicitly: `py -3.12 -m venv venv` on Windows, `python3.12 -m venv venv` on macOS/Linux.

### 2. Clone the repo and install Python dependencies

```sh
git clone https://github.com/enescaglarr/inbox-triage.git
cd inbox-triage
python3.12 -m venv venv
```

Activate the virtual environment (you'll need to repeat this activate line every time you open a new terminal to work on the project):

```sh
source venv/bin/activate        # macOS / Linux
venv\Scripts\activate           # Windows (cmd/PowerShell)
```

Then install dependencies:

```sh
pip install -r requirements.txt
```

This installs Flask, the Google API client libraries, requests, boto3, pytz and python-dotenv into the virtual environment only — your system Python is untouched.

### 3. Set up the Gmail API

The project needs an OAuth **desktop** client so it can read your mail, apply labels and create drafts on your behalf.

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create a project (or select an existing one).
2. Navigate to **APIs & Services → Library**, search for **Gmail API**, and click **Enable**.
3. Go to **APIs & Services → OAuth consent screen** and configure it:
   - User type: **External** (or **Internal** for a Google Workspace account)
   - App name: `Gmail AI Organizer`, with your email as both support and developer contact
   - Under **Test users**, add your own Gmail address — an unpublished External app only lets test users sign in.
4. Go to **Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Name: `Gmail Organizer Desktop`
5. Download the JSON, rename it to `credentials.json`, and place it in the project root.

The only scope used is `https://www.googleapis.com/auth/gmail.modify` — enough to read, label and draft, but **not** enough to send mail. Drafts are only ever saved to your Drafts folder.

### 4. Configure environment variables

```sh
cp .env.example .env
```

Open `.env` in an editor and fill in:

| Variable | What it is | Required? |
|---|---|---|
| `LLM_PROVIDER` | `groq`, `gemini`, `ollama` or `bedrock` | Yes |
| `GROQ_API_KEY` | From [console.groq.com/keys](https://console.groq.com/keys) | Only when `LLM_PROVIDER=groq` |
| `GEMINI_API_KEY` | From [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Only when `LLM_PROVIDER=gemini` |
| `TIMEZONE` | Drives the run windows and the "current time" given to the model. Defaults to `Europe/Istanbul` | No |
| `TZ_LABEL` | Short label shown in logs and prompts, e.g. `TRT` | No |
| `AWS_*`, `S3_BUCKET`, `SNS_TOPIC_ARN` | S3 archiving and SNS alerts | Only for the AWS deployment |
| `CREDENTIALS_FILE` / `TOKEN_FILE` | Paths to the Gmail OAuth client and cached token | No |
| `TOKEN_STORE` | `file` locally, `ssm` on Lambda | No |
| `ENABLE_S3_ARCHIVE` | Archive each run to S3; `false` keeps you fully inside the free tier | No |

`.env` is gitignored — your real credentials never get committed. `.env.example` (with placeholder values) is the template that ships in the repo. Non-secret defaults such as the Gmail label colours and OAuth scopes stay in `src/config.py`.

### 5. Authorize Gmail (one time)

```sh
python main.py
```

The first run opens a browser consent screen. Approve it, and the resulting token is cached to `token.json` so no later run needs a browser. You'll see a "Google hasn't verified this app" warning — that's expected for your own unpublished OAuth client; continue via **Advanced → Go to Gmail AI Organizer**.

> `main.py` is the full scheduled pipeline and will also try to archive the run to S3. If you haven't configured AWS yet it still labels, drafts and summarises — it just logs errors for the S3 and SNS steps.

Verify it worked:

```sh
ls token.json
```

### 6. Run the web simulator

```sh
python web_app.py
```

You should see:

```
Gmail AI Organizer simulator -> http://127.0.0.1:8000
 * Running on http://127.0.0.1:8000
```

Open http://127.0.0.1:8000 in your browser. To stop the server, press Ctrl+C in that terminal.

On the page you:

1. **Pick a run** — Morning (09:00), Afternoon (14:00) or Evening (17:00). Each covers a different window, but all three run the identical pipeline; the slot only decides which emails get fetched.
2. **Pick a model** — Groq or Gemini. A provider with no API key in `.env` is shown disabled.
3. **Choose whether to write to Gmail** — leave *Write changes to Gmail* checked to actually apply labels and save drafts. Uncheck it for a dry run: the LLM still classifies and drafts, and you see everything it produced, but nothing is written to your mailbox.
4. **Run** — the pipeline streams live, thread by thread, then renders the counts, the executive summary, and a card per thread with its category, summary, actions taken and draft reply.

**Troubleshooting:**

| Symptom | Cause | Fix |
|---|---|---|
| `Address already in use` / port 8000 busy | Another process is bound to port 8000 | `lsof -i :8000` to find the PID, then `kill <pid>` — or start on another port with `PORT=8080 python web_app.py` |
| Banner: *credentials.json is missing* | The OAuth client hasn't been downloaded yet | Revisit Step 3 and save the file as `credentials.json` in the project root |
| Banner: *Gmail is not authorized yet* | `token.json` doesn't exist | Run `python main.py` once from a terminal to complete the consent flow (Step 5) |
| Model shown as *API key missing* | The matching `*_API_KEY` is empty in `.env` | Fill it in and restart `web_app.py` — `.env` is read at startup |
| `GROQ_API_KEY is not set` returned by the run | Same as above, caught server-side | As above |
| Run finishes with 0 emails | No mail actually arrived in that window | Pick a different slot, or check the window shown in the live log against your mailbox |
| Gemini run fails with *empty text (finishReason=MAX_TOKENS)* | A 2.5-series model spent the output budget on reasoning | Set `GEMINI_THINKING_BUDGET=0` in `.env` (the default) |

## Demo Mode

You can see the whole pipeline without a Google account, an OAuth client or an API key:

```sh
DEMO_MODE=true python web_app.py
```

The page replays a run that was genuinely recorded against `gemini-3.5-flash-lite` over the benchmark corpus, streamed through the same events the live pipeline emits — every classification, summary and draft on screen is real model output, not a mock-up. Re-record it after changing the prompt or the model:

```sh
python scripts/make_demo_fixture.py
```

## Testing With a Clean Mailbox

If you keep your inbox tidy, a run window may simply be empty — nothing to classify, nothing to look at. `scripts/seed_test_emails.py` puts a controlled set of test emails into your own mailbox so you can see the whole pipeline work.

It uses the Gmail API's `messages.insert`, which appends to your mailbox the way IMAP APPEND does. **Nothing is sent to anyone**, no second account is needed, and no real correspondent is involved. The messages are dated inside the run window you choose, so the slot you pick in the simulator actually finds them.

```sh
python scripts/seed_test_emails.py --slot morning   # insert
python scripts/seed_test_emails.py --list           # see what is seeded
python scripts/seed_test_emails.py --cleanup        # remove it all again
```

The seven messages cover every documented classifier behaviour:

| Expected | What it tests |
|---|---|
| `urgent` | A contract with a live Friday deadline |
| `urgent` | A P1 production incident |
| `important` | A colleague asking for your opinion — reply expected, no deadline |
| `important` | A build report **with failures** (the special rule for system reports) |
| `skip` | A backup report showing **normal operation** — excluded entirely |
| `promotions` | Marketing bulk mail |
| `important`, not `urgent` | A meeting that already happened — checks that a passed deadline is downgraded |

Every seeded message gets an `organizer-test` label and its id is recorded in `.seeded_test_emails.json`, so `--cleanup` removes exactly what was added and nothing else. Cleanup also deletes any draft replies the pipeline wrote onto those threads, then moves the messages to Trash (recoverable for 30 days).

Run it with the simulator's *Write changes to Gmail* box **unchecked** first — you'll see the classifications and drafts without anything touching your mailbox.

## AI Provider Guide

Pick one provider and set `LLM_PROVIDER` in `.env` accordingly. All four go through the same `call_llm(system_prompt, user_prompt)` interface in `src/llm_providers.py`, so switching is a one-line change.

### Groq (free tier, fast — but a tight 8,000 tokens/minute)

1. Go to [console.groq.com/keys](https://console.groq.com/keys) and sign in.
2. Click **Create API Key** and copy it.
3. Add to `.env`:

```
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key_here
GROQ_MODEL=openai/gpt-oss-120b
GROQ_REASONING_EFFORT=low
```

Groq exposes an OpenAI-compatible chat completions endpoint, so no extra SDK is needed — the project calls it over plain HTTP with `requests`.

`GROQ_REASONING_EFFORT` matters for the `gpt-oss` models: they reason before answering and those tokens come out of the same budget as the answer, so a high effort with a small `max_tokens` returns an empty response. `low` is ample for classification and keeps runs fast. Leave it empty for models that don't accept the parameter.

Groq's model catalogue changes over time. To see what your account can actually use:

```sh
curl -s https://api.groq.com/openai/v1/models \
  -H "Authorization: Bearer $GROQ_API_KEY" | python3 -m json.tool | grep '"id"'
```

### Gemini (recommended — best measured accuracy, generous free tier)

1. Go to [Google AI Studio](https://aistudio.google.com/apikey).
2. Click **Create API key** — a Google account is enough, no billing required for the free tier.
3. Add to `.env`:

```
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_THINKING_BUDGET=0
```

`GEMINI_THINKING_BUDGET=0` matters: Gemini 2.5 models spend part of the output budget on internal reasoning, which can truncate the JSON answer. Setting it to 0 gives the whole budget to the response.

### Ollama (fully local, no API key)

```sh
# macOS / Linux
curl -fsSL https://ollama.com/install.sh | sh
ollama pull llama3.1:latest
ollama serve
```

On Windows, download the installer from [ollama.com](https://ollama.com), then run `ollama pull llama3.1:latest` and `ollama serve`.

```
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:latest
```

Ollama is CLI-only — the web simulator offers Groq and Gemini, since a local 8B model is noticeably weaker at the classification task.

### AWS Bedrock (paid)

1. AWS Console → **Amazon Bedrock** → **Model access** → **Request model access**.
2. Select **Meta → Llama 3.3 70B Instruct** and submit (approval can take up to 48 hours).
3. Add to `.env`:

```
LLM_PROVIDER=bedrock
BEDROCK_REGION=us-east-1
BEDROCK_MODEL_ID=us.meta.llama3-3-70b-instruct-v1:0
```

Bedrock uses your ambient AWS credentials (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` in `.env`, or an IAM role when running on EC2).

### Cost summary

| Service | Cost | Needed? |
|---|---|---|
| Gmail API | Free | Yes |
| Gemini free tier | Free — 15 req/min, 250K tokens/min, 500 req/day | Pick one |
| Groq free tier | Free — 8,000 tokens/min, which throttles a big inbox | Pick one |
| Ollama | Free — runs on your own hardware | Alternative |
| AWS Lambda | 1M requests + 400,000 GB-s/month, **always free** — 3 runs/day uses ~2.7% | Only for the AWS deployment |
| AWS EventBridge Scheduler | 14M invocations/month free | Only for the AWS deployment |
| AWS SNS (email) | 1,000 deliveries/month, **always free** — 3 runs/day uses ~90 | Only for the AWS deployment |
| AWS SSM Parameter Store | Standard parameters are free | Only for the AWS deployment |
| AWS S3 | Pennies at this volume — set `ENABLE_S3_ARCHIVE=false` for a hard zero | Optional |
| AWS Bedrock | Paid per token | Alternative |

Running locally with Groq or Gemini's free tier costs nothing, and the AWS deployment stays inside the *perpetual* free allowances — these are the always-free monthly quotas, not the 12-month trial that EC2's allowance came from. (AWS replaced the old 12-month free tier with a credit-based plan for accounts created after mid-2025; the always-free quotas above are unaffected.)

### Benchmarking the providers

`scripts/benchmark_providers.py` runs the real classification prompt over a fixed corpus of 24 emails whose correct label is known, once per provider, and writes a comparison report. It doesn't touch Gmail — it exercises the one part of the pipeline that actually differs between providers.

```sh
python scripts/benchmark_providers.py                     # groq + gemini
python scripts/benchmark_providers.py --providers gemini  # one provider
python scripts/benchmark_providers.py --limit 5           # quick check
```

Output lands in `benchmark/`: a `report-<timestamp>.md` with accuracy per category, where each provider missed and why (including the model's own reasoning), where the two providers disagreed with each other, and a full result table — plus a `results-<timestamp>.json` with every raw classification.

The corpus deliberately includes the cases that are easy to get wrong: a deadline that has already passed (must be downgraded from urgent), a system report showing failures versus one showing success, marketing that contains a real deadline, an incident that resolved itself, and a multi-message thread whose last message asks the question.

Use it when you change the prompt, switch models, or want to justify a provider choice with something other than a hunch.

### Batching classification

One LLM call per email is the simplest thing that works, but it re-sends the shared instructions every time — and free tiers count the whole prompt against a per-minute budget. `CLASSIFY_BATCH_SIZE` classifies several threads in one call instead:

```
CLASSIFY_BATCH_SIZE=6
```

Measured on the same 23-email corpus with `gemini-3.5-flash-lite`:

| Batch size | Accuracy | LLM calls | Time |
|---|---|---|---|
| 1 (default) | 22/23 | 23 | 91s |
| 6 | 21/23 | 4 | 12s |

Six times fewer calls and seven times faster, for one case in twenty-three. The default stays at 1 because accuracy shouldn't be traded away silently — turn batching on when the per-minute limit is the thing hurting you, which on Groq's 8,000 TPM it usually is. A batch that comes back malformed or the wrong length falls back to one call per thread, so this is a throughput setting and never a correctness risk.

### Not doing the same work twice

Re-running a window would otherwise write a second identical draft: easy to trigger with a retried Lambda invocation, a manual run after a scheduled one, or simply clicking Run twice. The pipeline keeps a log of threads it has already handled, alongside the category it gave them, and skips repeats.

A thread whose classification *changed* is still re-labelled — only genuinely repeated work is skipped. Entries expire after `PROCESSED_LOG_RETENTION_DAYS` (7 by default). Dry runs neither read nor write the log, so a preview never convinces the real run that the work is done. Set `SKIP_PROCESSED=false` to reprocess everything.

The log lives beside the OAuth token: a JSON file locally, SSM Parameter Store on Lambda.

## AWS Deployment Guide (Optional)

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

## Tests

```sh
pip install -r requirements-dev.txt
pytest
```

85 tests, no network, no credentials, no Gmail — the suite fakes the mailbox and the model so it exercises the pipeline's own logic: which threads get labelled, what a dry run actually withholds, whether a skipped thread stays out of the summary, how a rate-limited call is retried, that a failed classification is *flagged* rather than reported as a result, and that re-running a window doesn't draft twice.

CI runs the suite on Python 3.12 and 3.13, then builds the Lambda package and checks it still imports and fits under the 50 MB direct-upload limit.

## Description of Files and Folders

**`src/`**

- `config.py` — Central configuration. Loads `.env` via python-dotenv and exposes every setting (provider choice, models, timezone, AWS, Gmail paths). Secrets come from the environment; non-secret constants like the Gmail label colours and OAuth scopes live here.
- `llm_providers.py` — Unified interface across Groq, Gemini, Ollama and Bedrock behind a single `call_llm()` call. The client is built lazily and can be switched at runtime via `set_provider()`, which is how the simulator lets you pick a model per run.
- `prompts.py` — The three prompts: classification (with the current date/time injected so the model can tell a passed deadline from an upcoming one), reply drafting, and the executive summary.
- `utils.py` — Gmail API integration: OAuth with token refresh, run-window calculation, time-filtered fetching, thread consolidation, content extraction, coloured label creation, draft saving and summary generation.
- `workflow.py` — The pipeline that ties it together, with per-thread error handling so one bad email never kills a run. Accepts an optional progress callback (used to stream the simulator's live log) and an `apply_changes` flag (used for dry runs).
- `cloud_storage.py` — AWS side: S3 archiving of summaries and logs, SNS success/failure notifications, and log setup and cleanup.
- `processed_log.py` — Remembers which threads have already been labelled and drafted, so a repeated run doesn't write a second identical draft. Same storage split as the token: a JSON file locally, SSM on Lambda.
- `token_store.py` — Where the Gmail OAuth token lives. Locally that's a JSON file; on Lambda it's SSM Parameter Store, since the container filesystem is wiped between invocations and a refreshed token would otherwise be lost. A `token.pickle` from an earlier version is migrated automatically on first read.

**`templates/index.html`** — The single-page simulator UI: slot and model pickers, the write/dry-run toggle, the live event log, stat tiles, executive summary and per-thread cards. Plain HTML, CSS and JavaScript with no build step; it consumes the backend's Server-Sent Events stream directly.

**`web_app.py`** — Flask server for the simulator. Serves the page, reports which providers and credentials are configured, and exposes `/api/simulate` as a Server-Sent Events stream that runs the pipeline on a worker thread and pushes each step to the browser as it happens.

**`main.py`** — Local entry point. Runs one slot from your own machine, prints the summary, and optionally archives to S3. This is also what you use to complete the Gmail consent flow the first time.

**`lambda_function.py`** — AWS entry point, invoked by EventBridge. Runs one slot inside Lambda, emails the summary over SNS, and re-raises on failure so the invocation is recorded as an error. Accepts `{"slot": "morning"}` to replay a specific window.

**`scripts/build_lambda.sh`** — Builds the deployment zip, downloading Linux wheels so it works from macOS without Docker.

**`scripts/upload_token.py`** — Publishes your local OAuth token to SSM Parameter Store so Lambda can use it. `--check` inspects what's currently stored.

**`scripts/benchmark_providers.py`** — Runs the classification prompt over the labelled corpus once per provider and writes an accuracy report to `benchmark/`. `scripts/benchmark_corpus.py` holds the corpus itself, shared with the demo recorder so the demo shows the same cases the numbers are measured on.

**`scripts/seed_test_emails.py`** — Inserts realistic test emails straight into your own mailbox (nothing is sent to anyone) and takes them out again, so you can exercise the pipeline with a clean inbox.

**`scripts/make_demo_fixture.py`** — Records one real run into `demo/demo_run.json` for the credential-free demo mode.

**`tests/`** — The pytest suite. No network and no credentials: the mailbox and the model are faked so the tests exercise the pipeline's own decisions.

**`.github/workflows/ci.yml`** — Runs the tests on 3.12 and 3.13, then builds the Lambda package and verifies it imports and fits under the upload limit.

**`requirements.txt`** — Python dependencies (Flask, google-api-python-client, google-auth\*, requests, boto3, pytz, python-dateutil, python-dotenv).

**`.env.example`** — Template for every environment variable the project reads. Copy it to `.env` and fill in your own values — `.env` itself is gitignored and never committed.

**`.gitignore`** — Keeps secrets and generated artifacts out of the repo: `.env`, `credentials.json`, `token.json`, `*.pem`, virtual environments, `build/`, `logs/`, status JSON files and `__pycache__`.

**`logs/`** — Per-run log files. Uploaded to S3 and deleted locally at the end of a scheduled run.

**`readme.md`** — Documentation for the project.

## Features

### Email Processing

- **Time-windowed fetching** — Each run covers only the window since the previous one, so no email is processed twice and none is missed. Sent mail is excluded at the query level.
- **Thread consolidation** — Messages are grouped by Gmail thread and classified as a conversation, not one message at a time.
- **Four-way classification** — `urgent` (a live deadline or a real problem), `important` (needs attention, not time-critical), `promotions` (marketing and bulk), `skip` (nothing to do — routine confirmations and healthy system reports). Threads classified `skip` are excluded from labelling, drafting and the summary entirely.
- **Date-aware urgency** — The current date and time are injected into the classification prompt, so a meeting that already happened is downgraded from urgent to important instead of being flagged forever.
- **System-report handling** — A log or monitoring email showing errors is classified `important` with the failure summarised; the same report showing normal operation is skipped.

### Gmail Actions

- **Colour-coded labels** — `Urgent` in red, `Important` in orange, `Promotions` in grey, created automatically on first use and applied to both the thread and its messages.
- **Draft replies** — When the model judges that the sender expects an answer, a short professional reply is generated and saved to your Drafts folder. Nothing is ever sent; the OAuth scope in use cannot send mail.

### Reporting

- **Executive summary** — A structured JSON summary of each window: key themes across threads, urgent and important items with sender, context, required action and deadline, a promotions roll-up, busiest senders, common topics and response rate.
- **S3 archive and SNS alerts** — Every run's summary and logs are persisted, with an email notification on success or failure.

### Web Simulator

- **Run any slot on demand** — Replay the morning, afternoon or evening run without waiting for the clock.
- **Provider switching per run** — Choose Groq or Gemini from the page; providers without an API key are shown disabled rather than failing mid-run.
- **Dry-run mode** — Classify, draft and summarise while writing nothing to Gmail, so you can see exactly what the pipeline would do first.
- **Live progress** — Each step streams to the browser as it happens: authentication, the fetch window, thread count, then each thread's classification and the actions taken.
- **Results view** — Category counts as stat tiles backed by a text table, the executive summary, and a card per thread showing its category, priority, summary, actions and the full draft reply.

## Technical Details

### Pipeline

```
lambda_function.py ──┐   (EventBridge, 3x daily)
main.py            ──┤──> workflow.process_email_workflow_by_time(...)
web_app.py (UI)    ──┘         │
                            ├─ determine_time_range(slot)        pick the window
                            ├─ fetch_emails_for_time_range()     Gmail query + exact time filter
                            ├─ club_threads_together()           group messages into threads
                            ├─ for each thread:
                            │    ├─ classify_thread_with_llm()   urgent | important | promotions | skip
                            │    ├─ apply_colored_label()        skipped when apply_changes is False
                            │    └─ draft_response_with_llm()    saved via save_gmail_draft()
                            ├─ generate_daily_summary()          structured JSON summary
                            └─ save_status()                     local JSON snapshot
```

Run windows, in whatever `TIMEZONE` is set to:

| Slot | Clock | Covers |
|---|---|---|
| Morning | 09:00 | 17:00 yesterday → 09:00 today |
| Afternoon | 14:00 | 09:00 → 14:00 today |
| Evening | 17:00 | 14:00 → 17:00 today |

`determine_time_range(slot)` derives the slot from the current time when called with no argument — that's what the scheduled Lambda runs do — and honours an explicit slot when the simulator or a Lambda test event passes one.

### LLM Integration

- **One interface, four backends.** `LLMProvider.call_llm()` takes a system prompt, a user prompt, a token budget and a temperature, and returns text. Groq goes through its OpenAI-compatible `/chat/completions` endpoint, Gemini through `generateContent` with `systemInstruction`, Ollama through its local `/api/chat`, and Bedrock through `invoke_model` with Llama-format prompt tokens.
- **No SDK lock-in.** Groq, Gemini and Ollama are all called over plain HTTP with `requests`, so adding another provider means one method, not another dependency.
- **Tolerant JSON parsing.** Model output is stripped of markdown fences and sliced between the first `{` and last `}` before parsing, and every LLM step has a fallback so a malformed response downgrades one thread instead of failing the run.
- **Lazy client construction.** The provider client is built on first use, so importing the package never fails just because the credentials for some other provider are missing.

### Web Layer

- **Server-Sent Events.** `/api/simulate` runs the workflow on a worker thread that pushes events onto a queue, which the request generator drains into an SSE stream. The browser consumes it with `EventSource`, so progress appears as it happens instead of after a long silent request.
- **No build step, no framework.** One HTML template with plain CSS and JavaScript. Light and dark themes come from CSS custom properties and `prefers-color-scheme`.
- **Accessible category encoding.** Category colours mirror Gmail's own label palette, and every coloured element is paired with a text label — plus a plain table of the same counts — so nothing depends on colour alone.

### Security

- Secrets live only in `.env`, which is gitignored, and are read through `os.environ`. Nothing is hardcoded in source.
- The Gmail scope is `gmail.modify`: read, label and draft. It cannot send mail, so a bad classification can never email anyone.
- The simulator binds to `127.0.0.1` only and is not meant to be exposed publicly.
- On Lambda the OAuth token is an SSM `SecureString`, encrypted with the AWS-managed key, and the execution role can reach that one parameter and nothing else.
- The token is stored as JSON rather than a pickle: unpickling executes code, so a tampered token file would have been a code-execution path.

## Example Usage

**Simulate an evening run before trusting it with your inbox**

Start `python web_app.py`, select **Evening**, select **Groq**, and **uncheck** *Write changes to Gmail*. The run fetches everything between 14:00 and 17:00, classifies it, and shows you the categories and draft replies it would have produced — with your mailbox untouched. Re-run with the box checked once the output looks right.

**Catch up on overnight mail**

Select **Morning** and run it. The window spans 17:00 yesterday to 09:00 today. Urgent threads get a red label, anything expecting a reply gets a draft waiting in your Drafts folder, and the executive summary tells you which senders need you first.

**Switch models to compare**

Run the same slot twice, once with Groq and once with Gemini, and compare the classifications and summaries. Because the slot fixes the time window, both runs see exactly the same emails.

**Go hands-free**

Follow the [AWS Deployment Guide](#aws-deployment-guide-optional). EventBridge invokes the Lambda three times a day, it reads the OAuth token from SSM and runs the same pipeline, and the summary arrives by email via SNS. No servers to manage, and it fits inside AWS's perpetual free allowances.

## Credits

Enes Çağlar
