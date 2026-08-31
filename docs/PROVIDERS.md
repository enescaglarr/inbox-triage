# LLM Providers

Choosing and configuring the model that does the classifying.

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

