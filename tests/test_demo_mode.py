"""Demo mode: the simulator runs with no Gmail account and no API key."""

import importlib
import json

import pytest


@pytest.fixture
def demo_client(monkeypatch):
    monkeypatch.setenv('DEMO_MODE', 'true')
    monkeypatch.setenv('DEMO_STEP_SECONDS', '0')      # no need to pace a test
    monkeypatch.delenv('GROQ_API_KEY', raising=False)   # prove no key is needed
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)

    import web_app
    importlib.reload(web_app)
    web_app.app.config['TESTING'] = True
    yield web_app.app.test_client()

    monkeypatch.delenv('DEMO_MODE', raising=False)
    importlib.reload(web_app)


def parse_sse(raw):
    events = []
    for block in raw.strip().split('\n\n'):
        name = data = None
        for line in block.split('\n'):
            if line.startswith('event: '):
                name = line[7:]
            elif line.startswith('data: '):
                data = json.loads(line[6:])
        if name:
            events.append((name, data))
    return events


def test_the_page_says_it_is_a_demo(demo_client):
    html = demo_client.get('/').get_data(as_text=True)
    assert 'Demo mode' in html
    assert 'This is a demo' in html


def test_no_credentials_are_required(demo_client):
    """Without this the page would show 'Gmail not authorized' and refuse to run."""
    status = demo_client.get('/api/status').get_json()
    assert status['demo_mode'] is True
    assert status['gmail_authorized'] is True
    assert all(status['providers'].values())


def test_the_replay_uses_the_same_event_stream_as_a_real_run(demo_client):
    response = demo_client.get('/api/simulate?slot=morning&provider=gemini&apply=1')
    assert response.mimetype == 'text/event-stream'

    events = parse_sse(response.get_data(as_text=True))
    names = [name for name, _ in events]

    for expected in ('open', 'auth', 'range', 'fetched', 'threads',
                     'thread_done', 'summarizing', 'result', 'close'):
        assert expected in names, f'missing {expected}'


def test_the_replayed_result_is_a_complete_run(demo_client):
    events = parse_sse(
        demo_client.get('/api/simulate?slot=morning&provider=gemini').get_data(as_text=True)
    )
    result = next(data for name, data in events if name == 'result')

    assert sum(result['summary']['categories'].values()) > 0
    assert result['summary']['skipped'] > 0, 'the corpus includes skip cases'
    assert result['executive_summary']['overview']['key_themes']
    assert any(t['generated_content'].get('draft') for t in result['threads'])


def test_skipped_threads_stay_out_of_the_replayed_results(demo_client):
    events = parse_sse(
        demo_client.get('/api/simulate?slot=morning&provider=gemini').get_data(as_text=True)
    )
    result = next(data for name, data in events if name == 'result')

    assert all(t['category'] != 'skip' for t in result['threads'])
    done = [d for name, d in events if name == 'thread_done']
    assert sum(1 for d in done if d['skipped']) == result['summary']['skipped']


def test_dry_run_is_reflected_in_the_replay(demo_client):
    events = parse_sse(
        demo_client.get('/api/simulate?slot=morning&provider=gemini&apply=0').get_data(as_text=True)
    )
    result = next(data for name, data in events if name == 'result')

    actions = [a for t in result['threads'] for a in t['actions_taken']]
    assert 'drafted_response' not in actions
    assert 'applied_label' not in actions


def test_a_bad_slot_is_still_rejected_in_demo_mode(demo_client):
    response = demo_client.get('/api/simulate?slot=noon&provider=gemini')
    assert response.status_code == 400


def test_the_fixture_is_real_recorded_output(demo_client):
    """The demo must not drift into hand-written fiction."""
    import web_app

    run = web_app.load_demo_run()
    assert run['model'], 'the fixture records which model produced it'
    assert run['recorded_at']
    assert run['email_count'] == len(run['events']) / 2, 'one start + one done per email'
