# Hosting the demo

Demo mode replays `demo/demo_run.json` instead of calling Gmail or an LLM, so the hosted page needs **no credentials at all** — that is what makes it safe to put on a public URL.

## Render (free plan)

1. Push this repo to GitHub.
2. Go to [dashboard.render.com/blueprints](https://dashboard.render.com/blueprints) → **New Blueprint Instance**.
3. Pick this repository. Render reads `render.yaml` and needs nothing else — no environment variables to fill in, no secrets to paste.
4. Deploy. You get a URL like `https://inbox-triage-demo.onrender.com`.

Then put that URL at the top of the README, replacing the commented-out line.

**A free-plan service sleeps after 15 minutes idle**, and the first request after that takes roughly 50 seconds to wake it. Worth a line next to the link so a visitor doesn't think it's broken.

## Anywhere else

The demo is a plain WSGI app with one environment variable:

```sh
DEMO_MODE=true gunicorn web_app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4
```

`--threads` matters: the run streams over Server-Sent Events, so a worker has to hold one connection open while serving the page to anyone else.

## Re-recording the fixture

The demo shows whatever the model actually produced when the fixture was recorded. After changing the prompt or the default model, record it again so the demo doesn't drift from the real behaviour:

```sh
python scripts/make_demo_fixture.py
```

A test asserts the fixture carries the model name and timestamp it was recorded with, so it stays traceable rather than turning into hand-written fiction.
