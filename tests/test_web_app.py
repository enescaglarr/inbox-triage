"""The simulator's HTTP surface and its Server-Sent Events stream."""

import json

import pytest


@pytest.fixture
def client(monkeypatch, fake_pipeline):
    import web_app

    # The page reports whether credentials/token exist; pretend they do
    monkeypatch.setattr(web_app.os.path, 'exists', lambda p: True)
    monkeypatch.setattr(web_app, 'process_email_workflow_by_time',
                        __import__('src.workflow', fromlist=['x']).process_email_workflow_by_time)
    web_app.app.config['TESTING'] = True
    return web_app.app.test_client()


def parse_sse(raw):
    """Turn a text/event-stream body into [(event, data), ...]."""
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


# --------------------------------------------------------------------------
# Page and status
# --------------------------------------------------------------------------

def test_page_offers_every_slot_and_provider(client):
    html = client.get('/').get_data(as_text=True)
    for probe in ('slot-morning', 'slot-afternoon', 'slot-evening',
                  'prov-groq', 'prov-gemini', 'Write changes to Gmail'):
        assert probe in html


def test_page_shows_the_configured_timezone(client):
    assert 'Europe/Istanbul' in client.get('/').get_data(as_text=True)


def test_status_endpoint_reports_configuration(client):
    body = client.get('/api/status').get_json()
    assert body['timezone'] == 'Europe/Istanbul'
    assert set(body['providers']) == {'groq', 'gemini'}


# --------------------------------------------------------------------------
# Validation — a bad request must not reach the pipeline
# --------------------------------------------------------------------------

@pytest.mark.parametrize('query,message', [
    ('slot=noon&provider=groq', "Unknown slot 'noon'"),
    ('slot=morning&provider=openai', "Unknown provider 'openai'"),
])
def test_bad_parameters_are_rejected(client, query, message):
    response = client.get('/api/simulate?' + query)
    assert response.status_code == 400
    assert message in response.get_json()['error']


def test_a_provider_without_an_api_key_is_refused_before_running(client, monkeypatch):
    import web_app
    monkeypatch.setattr(web_app.config, 'GROQ_API_KEY', '')

    response = client.get('/api/simulate?slot=morning&provider=groq')

    assert response.status_code == 400
    assert 'GROQ_API_KEY is not set' in response.get_json()['error']


# --------------------------------------------------------------------------
# The stream
# --------------------------------------------------------------------------

def test_simulate_streams_the_run(client, fake_pipeline):
    response = client.get('/api/simulate?slot=evening&provider=groq&apply=1')
    assert response.mimetype == 'text/event-stream'

    events = parse_sse(response.get_data(as_text=True))
    names = [name for name, _ in events]

    assert names[0] == 'open'
    assert names[-1] == 'close'
    assert 'result' in names

    result = next(data for name, data in events if name == 'result')
    assert result['summary']['categories'] == {'urgent': 1, 'important': 1, 'promotions': 1}
    assert result['summary']['skipped'] == 1
    assert len(result['threads']) == 3, 'the skipped thread must not be returned'


def test_dry_run_is_passed_through_and_writes_nothing(client, fake_pipeline):
    response = client.get('/api/simulate?slot=morning&provider=groq&apply=0')
    events = parse_sse(response.get_data(as_text=True))

    opened = next(data for name, data in events if name == 'open')
    assert opened['apply_changes'] is False
    assert fake_pipeline.labels == []
    assert fake_pipeline.drafts == []


def test_the_selected_slot_decides_the_window(client, fake_pipeline):
    windows = {}
    for slot in ('morning', 'afternoon', 'evening'):
        events = parse_sse(
            client.get(f'/api/simulate?slot={slot}&provider=groq&apply=0').get_data(as_text=True)
        )
        data = next(d for name, d in events if name == 'range')
        windows[slot] = (data['start_datetime'], data['end_datetime'])

    assert len(set(windows.values())) == 3


def test_a_failure_mid_run_is_streamed_rather_than_swallowed(client, monkeypatch):
    import web_app

    def explode(**kwargs):
        raise RuntimeError('Gmail unreachable')

    monkeypatch.setattr(web_app, 'process_email_workflow_by_time', explode)

    events = parse_sse(
        client.get('/api/simulate?slot=morning&provider=groq').get_data(as_text=True)
    )
    error = next(data for name, data in events if name == 'error')

    assert 'Gmail unreachable' in error['message']
