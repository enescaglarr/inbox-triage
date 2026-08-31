# Setup

Running Inbox Triage against your own Gmail account.

See the [README](../readme.md) for what the project is and how it works.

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

