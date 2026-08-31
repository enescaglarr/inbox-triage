"""Local web UI for simulating a single scheduled run of the Gmail AI Organizer.

Pick a run slot (morning / afternoon / evening) and a provider (Groq or Gemini),
then watch the pipeline execute live: fetch from Gmail, group into threads,
classify, label, draft and summarise.

Run with:  python web_app.py     then open http://127.0.0.1:8000
"""

import json
import logging
import os
import queue
import threading
import time
from datetime import datetime
from typing import Dict, Generator

import pytz
from flask import Flask, Response, jsonify, render_template, request

from src import config
from src.config import TIMEZONE, TZ_LABEL, TOKEN_FILE, CREDENTIALS_FILE
from src.llm_providers import current_provider, set_provider, LLMProvider
from src.utils import TIME_SLOTS, resolve_slot
from src.workflow import process_email_workflow_by_time

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Human-readable description of each run slot, shown in the UI
SLOT_INFO = {
    'morning':   {'label': 'Morning',   'clock': '09:00', 'covers': '17:00 yesterday to 09:00 today'},
    'afternoon': {'label': 'Afternoon', 'clock': '14:00', 'covers': '09:00 to 14:00 today'},
    'evening':   {'label': 'Evening',   'clock': '17:00', 'covers': '14:00 to 17:00 today'},
}

# Only the two hosted providers are offered in the UI; Ollama and Bedrock still
# work from the CLI via LLM_PROVIDER in .env.
WEB_PROVIDERS = ('groq', 'gemini')

# Demo mode replays a recorded run instead of calling Gmail and an LLM, so the
# simulator can be shown to someone who has neither an OAuth client nor an API
# key. The fixture is real model output, recorded by scripts/make_demo_fixture.py.
DEMO_MODE = os.environ.get('DEMO_MODE', '').lower() in ('1', 'true', 'yes')
DEMO_FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'demo', 'demo_run.json')
# Pace the replay so the pipeline reads as a sequence of steps rather than a dump
DEMO_STEP_SECONDS = float(os.environ.get('DEMO_STEP_SECONDS', '0.35'))


def load_demo_run() -> Dict:
    """Read the recorded run, or explain what is missing."""
    if not os.path.exists(DEMO_FIXTURE):
        raise FileNotFoundError(
            f"{DEMO_FIXTURE} not found. Record one with: "
            f"python scripts/make_demo_fixture.py"
        )
    with open(DEMO_FIXTURE, 'r', encoding='utf-8') as handle:
        return json.load(handle)


def _provider_ready(name: str) -> bool:
    """Whether the given provider has the credentials it needs."""
    if DEMO_MODE:
        return True  # the replay needs no keys
    if name == 'groq':
        return bool(config.GROQ_API_KEY)
    if name == 'gemini':
        return bool(config.GEMINI_API_KEY)
    return False


@app.route('/')
def index():
    """Serve the simulator page."""
    now = datetime.now(pytz.timezone(TIMEZONE))
    demo = load_demo_run() if DEMO_MODE else None
    return render_template(
        'index.html',
        slots=SLOT_INFO,
        current_slot=(demo['slot'] if demo else resolve_slot(now)),
        providers=[
            {
                'id': name,
                'label': 'Groq' if name == 'groq' else 'Gemini',
                'model': config.GROQ_MODEL if name == 'groq' else config.GEMINI_MODEL,
                'ready': _provider_ready(name),
            }
            for name in WEB_PROVIDERS
        ],
        default_provider=(demo['provider'] if demo
                          else (current_provider() if current_provider() in WEB_PROVIDERS else 'groq')),
        timezone=TIMEZONE,
        tz_label=TZ_LABEL,
        gmail_authorized=True if DEMO_MODE else os.path.exists(TOKEN_FILE),
        credentials_present=True if DEMO_MODE else os.path.exists(CREDENTIALS_FILE),
        now=now.strftime('%d %B %Y, %H:%M'),
        demo_mode=DEMO_MODE,
        demo=demo,
    )


@app.route('/api/status')
def api_status():
    """Report whether Gmail and the providers are configured."""
    return jsonify({
        'demo_mode': DEMO_MODE,
        'gmail_authorized': True if DEMO_MODE else os.path.exists(TOKEN_FILE),
        'credentials_present': True if DEMO_MODE else os.path.exists(CREDENTIALS_FILE),
        'timezone': TIMEZONE,
        'providers': {name: _provider_ready(name) for name in WEB_PROVIDERS},
    })


def _sse(event: str, payload: Dict) -> str:
    """Format one Server-Sent Event frame."""
    return f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"



def _stream_demo(slot: str, provider: str, apply_changes: bool) -> Generator[str, None, None]:
    """Replay the recorded run as Server-Sent Events, paced to read as steps."""
    run = load_demo_run()

    yield _sse('open', {'slot': slot, 'provider': provider,
                        'apply_changes': apply_changes, 'demo': True})
    time.sleep(DEMO_STEP_SECONDS)
    yield _sse('auth', {'message': 'Authenticating with Gmail'})
    time.sleep(DEMO_STEP_SECONDS)
    yield _sse('range', {'slot': run['slot'],
                         'start_datetime': run['start_datetime'],
                         'end_datetime': run['end_datetime']})
    time.sleep(DEMO_STEP_SECONDS)
    yield _sse('fetched', {'count': run['email_count']})
    yield _sse('threads', {'count': run['email_count']})
    time.sleep(DEMO_STEP_SECONDS)

    for name, payload in run['events']:
        yield _sse(name, payload)
        if name == 'thread_done':
            time.sleep(DEMO_STEP_SECONDS)

    yield _sse('summarizing', {'threads': run['summary']['total_threads']})
    time.sleep(DEMO_STEP_SECONDS * 2)

    threads = run['threads']
    if not apply_changes:
        # A dry run generates the same drafts but writes nothing to Gmail
        threads = [
            {**t, 'actions_taken': ['drafted_response_preview']
                if 'drafted_response' in t.get('actions_taken', []) else []}
            for t in threads
        ]

    yield _sse('result', {
        'summary': run['summary'],
        'executive_summary': run['executive_summary'],
        'slot': run['slot'],
        'start_datetime': run['start_datetime'],
        'end_datetime': run['end_datetime'],
        'threads': threads,
    })
    yield _sse('close', {})


@app.route('/api/simulate')
def api_simulate():
    """Run one slot of the pipeline, streaming progress as Server-Sent Events."""

    slot = request.args.get('slot', 'morning')
    provider = request.args.get('provider', 'groq').lower()
    apply_changes = request.args.get('apply', '1') == '1'

    if slot not in TIME_SLOTS:
        return jsonify({'error': f"Unknown slot '{slot}'"}), 400

    if DEMO_MODE:
        # Replay the recorded run through the same event stream the real
        # pipeline uses, so the page cannot tell the difference.
        return Response(
            _stream_demo(slot, provider, apply_changes),
            mimetype='text/event-stream',
            headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
        )
    if provider not in WEB_PROVIDERS:
        return jsonify({'error': f"Unknown provider '{provider}'"}), 400
    if not _provider_ready(provider):
        key = 'GROQ_API_KEY' if provider == 'groq' else 'GEMINI_API_KEY'
        return jsonify({'error': f"{key} is not set. Add it to your .env file."}), 400

    events: "queue.Queue[tuple]" = queue.Queue()

    def on_progress(event: str, payload: Dict) -> None:
        events.put((event, payload))

    def run() -> None:
        """Execute the workflow on a worker thread, feeding the event queue."""
        try:
            set_provider(provider)
            results = process_email_workflow_by_time(
                slot=slot,
                progress=on_progress,
                apply_changes=apply_changes,
            )
            events.put(('result', {
                'summary': results.get('summary', {}),
                'executive_summary': results.get('executive_summary', {}),
                'slot': results.get('slot', slot),
                'start_datetime': results.get('start_datetime'),
                'end_datetime': results.get('end_datetime'),
                'threads': list(results.get('processed_threads', {}).values()),
            }))
        except Exception as exc:
            logging.exception("Simulation failed")
            events.put(('error', {'message': str(exc)}))
        finally:
            events.put((None, None))  # sentinel: stream is finished

    threading.Thread(target=run, daemon=True).start()

    def stream() -> Generator[str, None, None]:
        yield _sse('open', {'slot': slot, 'provider': provider, 'apply_changes': apply_changes})
        while True:
            event, payload = events.get()
            if event is None:
                break
            yield _sse(event, payload)
        yield _sse('close', {})

    return Response(
        stream(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',  # don't let a proxy buffer the stream
        },
    )


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8000))
    print(f"Gmail AI Organizer simulator -> http://127.0.0.1:{port}")
    # threaded=True so the SSE stream and the worker thread can run together
    app.run(host='127.0.0.1', port=port, debug=False, threaded=True)
