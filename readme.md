# Inbox Triage

[![CI](https://github.com/enescaglarr/inbox-triage/actions/workflows/ci.yml/badge.svg)](https://github.com/enescaglarr/inbox-triage/actions/workflows/ci.yml)

An AI email assistant that triages your Gmail on a schedule. Three times a day it fetches the mail that arrived since the last run, groups it into threads, and asks an LLM to classify each one as **urgent**, **important**, **promotions** or **skip** — then applies a colour-coded Gmail label, saves a draft reply where one is expected, and writes an executive summary of the window.

It can't send mail. The OAuth scope is `gmail.modify`: read, label and draft, nothing else.

![The run simulator](docs/images/simulator.png)

## See it without installing anything

<!-- Once deployed, put the URL here: **[Live demo](https://inbox-triage-demo.onrender.com)** -->

```sh
DEMO_MODE=true python web_app.py
```

No Google account, no OAuth client, no API key. The page replays a run genuinely recorded against `gemini-3.5-flash-lite` over the test corpus, streamed through the same events the live pipeline emits — every classification, summary and draft on screen is real model output.

Because it needs no secrets, the demo is safe to host publicly — `render.yaml` deploys it as-is. See [docs/DEMO.md](docs/DEMO.md).

![The executive summary](docs/images/summary.png)

![Per-thread results](docs/images/threads.png)

## Measured accuracy

The classifier is evaluated against a corpus of 23 emails whose correct label is known, deliberately weighted toward the cases that are easy to get wrong: a deadline that has already passed, a system report showing failures versus one showing success, marketing that contains a real deadline, an incident that resolved itself, a thread whose last message asks the question.

| Provider | Model | Accuracy | Time | Rate-limit waits |
|---|---|---|---|---|
| Gemini | `gemini-3.5-flash-lite` | **22/23 (96%)** | 43s | 0 |
| Groq | `openai/gpt-oss-120b` | 20/23 (87%) | 222s | 20 |

**The eval earned its keep.** The first run scored 78% and 83%, and the report showed *why*: the prompt defined "urgent" almost entirely in terms of dates, so it missed a live production incident that mentioned none, and promoted deadlines that were weeks away. Rewriting that boundary as two explicit rules — a deadline inside 3 days, *or* something actively going wrong — moved Gemini from 18/23 to 22/23 and Groq from 19/23 to 20/23. Both reports are in [`benchmark/`](benchmark/).

**What these numbers are not.** The corpus is 23 cases, hand-written for this project, and I assigned the labels myself — so it partly encodes my own judgement about what "urgent" means, and one disagreement moves the score by four points. It is a regression test for prompt changes, not a claim about real inboxes. Treat it as "this prompt got measurably better", not "this is 96% correct on your mail".

Reproduce it with `python scripts/benchmark_providers.py`.

## How it works

```
EventBridge (3x daily) ──> Lambda ──┐
                    python main.py ──┤──> the same pipeline
                   web_app.py (UI) ──┘
                                      │
   1. determine_time_range(slot)      pick the window since the last run
   2. fetch_emails_for_time_range()   Gmail query + exact time filter
   3. club_threads_together()         group messages into threads
   4. classify_thread_with_llm()      urgent | important | promotions | skip
   5. apply_colored_label()           red / orange / grey, in Gmail
   6. draft_response_with_llm()       saved to Drafts, never sent
   7. generate_daily_summary()        structured JSON executive summary
```

| Slot | Clock | Covers |
|---|---|---|
| Morning | 09:00 | 17:00 yesterday → 09:00 today |
| Afternoon | 14:00 | 09:00 → 14:00 today |
| Evening | 17:00 | 14:00 → 17:00 today |

The windows are contiguous, so no email is processed twice or missed. The current date and time go into the classification prompt, which is how a meeting that already happened gets downgraded instead of staying flagged forever.

## Design notes

**Four providers, one interface.** Groq, Gemini, Ollama and AWS Bedrock behind a single `call_llm()`, all over plain HTTP — adding one is a method, not a dependency. Switching is a line in `.env`, or a click in the simulator.

**Rate limits are handled, not hoped past.** Providers disagree on where they put the retry delay: Groq uses the standard `Retry-After` header, Gemini buries a `RetryInfo` block in the response body. Reading only the header means backing off for 8 seconds when the server asked for 59, which fails the thread. Both are parsed.

**A reasoning model that runs out of budget returns an empty string.** Passing that back would make every email fall back to "important" while looking like it worked, so an empty response raises instead. The same class of bug, caught once, is why `max_tokens` for classification is 1000 and not 3000: providers count the *requested* budget against the per-minute limit, so over-asking throttles you for nothing.

**Dry runs.** The simulator can classify and draft while writing nothing to your mailbox, so you can see what it would do before letting it near real mail.

**Repeated runs don't duplicate work.** A retried Lambda invocation or a second click would otherwise write a second identical draft. A processed-thread log prevents that — but a thread whose classification *changed* is still re-labelled.

**Batching is available and measured.** `CLASSIFY_BATCH_SIZE=6` cuts the calls from 23 to 4 and the time from 91s to 12s, and costs one case in twenty-three. It stays off by default because accuracy shouldn't be traded away silently.

## Quick start

```sh
git clone https://github.com/enescaglarr/inbox-triage.git
cd inbox-triage
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env      # add GROQ_API_KEY or GEMINI_API_KEY
python main.py            # authorize Gmail once, in a browser
python web_app.py         # http://127.0.0.1:8000
```

You'll also need a Gmail OAuth desktop client saved as `credentials.json`.

- **[docs/SETUP.md](docs/SETUP.md)** — Gmail API, environment variables, troubleshooting
- **[docs/PROVIDERS.md](docs/PROVIDERS.md)** — picking a model, free-tier limits, costs
- **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** — the scheduled AWS setup

## Tests

```sh
pip install -r requirements-dev.txt
pytest
```

85 tests, no network, no credentials, no Gmail — the suite fakes the mailbox and the model so it exercises the pipeline's own logic: which threads get labelled, what a dry run actually withholds, whether a skipped thread stays out of the summary, how a rate-limited call is retried, that a failed classification is *flagged* rather than reported as a result, and that re-running a window doesn't draft twice.

CI runs the suite on Python 3.12 and 3.13, then builds the Lambda package and checks it still imports and fits under the 50 MB direct-upload limit.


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


## Security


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

Follow the [deployment guide](docs/DEPLOYMENT.md). EventBridge invokes the Lambda three times a day, it reads the OAuth token from SSM and runs the same pipeline, and the summary arrives by email via SNS. No servers to manage, and it fits inside AWS's perpetual free allowances.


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


## Credits

Enes Çağlar
