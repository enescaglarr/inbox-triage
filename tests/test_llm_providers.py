"""Provider layer: selection, retry policy, and the empty-response guard."""

import json
import types

import pytest

from src import llm_providers
from src.llm_providers import LLMProvider, _retry_delay, current_provider, set_provider


class FakeResponse:
    def __init__(self, status_code=200, headers=None, body=None, text=''):
        self.status_code = status_code
        self.headers = headers or {}
        self._body = body if body is not None else {}
        self.text = text or json.dumps(self._body)

    def json(self):
        return self._body


# --------------------------------------------------------------------------
# Provider selection
# --------------------------------------------------------------------------

def test_supported_providers():
    assert set(LLMProvider.SUPPORTED) == {'bedrock', 'ollama', 'groq', 'gemini'}


def test_unsupported_provider_is_rejected_with_the_valid_options():
    with pytest.raises(ValueError, match='Choose one of'):
        set_provider('openai')


def test_switching_provider_drops_the_cached_client(monkeypatch):
    monkeypatch.setattr(llm_providers, '_llm', object())
    set_provider('gemini')
    assert llm_providers._llm is None
    assert current_provider() == 'gemini'
    set_provider('groq')


def test_missing_api_key_fails_with_an_actionable_message(monkeypatch):
    monkeypatch.setattr(llm_providers, 'GROQ_API_KEY', '')
    provider = LLMProvider.__new__(LLMProvider)
    provider.provider = 'groq'
    with pytest.raises(ValueError, match=r'GROQ_API_KEY.*\.env'):
        provider._setup_client()


# --------------------------------------------------------------------------
# Retry policy
#
# Providers disagree on where the wait goes: Groq uses the standard
# Retry-After header, Gemini buries a RetryInfo block in the JSON body.
# Guessing with plain backoff fails the thread, so both must be read.
# --------------------------------------------------------------------------

def test_groq_style_retry_after_header_is_honoured():
    response = FakeResponse(429, headers={'retry-after': '7'})
    assert _retry_delay(response, 0) == 8.0   # plus a second of slack


def test_gemini_style_retryinfo_body_is_honoured():
    body = {'error': {'details': [
        {'@type': 'type.googleapis.com/google.rpc.Help'},
        {'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '59s'},
    ]}}
    assert _retry_delay(FakeResponse(429, body=body), 0) == 60.0


def test_falls_back_to_exponential_backoff_when_told_nothing():
    assert _retry_delay(FakeResponse(429), 0) == 1.0
    assert _retry_delay(FakeResponse(429), 3) == 8.0


def test_wait_is_capped():
    response = FakeResponse(429, headers={'retry-after': '9999'})
    assert _retry_delay(response, 0) == llm_providers.MAX_RETRY_WAIT


def test_a_rate_limited_call_is_retried_then_succeeds(monkeypatch):
    calls = {'n': 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls['n'] += 1
        if calls['n'] == 1:
            return FakeResponse(429, headers={'retry-after': '0'})
        return FakeResponse(200, body={'ok': True})

    monkeypatch.setattr(llm_providers.requests, 'post', fake_post)
    monkeypatch.setattr(llm_providers.time, 'sleep', lambda s: None)

    response = llm_providers._post_with_retry('http://x', {}, {}, 10, 'Test')

    assert response.status_code == 200
    assert calls['n'] == 2


def test_retries_are_bounded(monkeypatch):
    calls = {'n': 0}

    def always_limited(url, headers=None, json=None, timeout=None):
        calls['n'] += 1
        return FakeResponse(429, headers={'retry-after': '0'})

    monkeypatch.setattr(llm_providers.requests, 'post', always_limited)
    monkeypatch.setattr(llm_providers.time, 'sleep', lambda s: None)

    response = llm_providers._post_with_retry('http://x', {}, {}, 10, 'Test')

    assert response.status_code == 429
    assert calls['n'] == llm_providers.MAX_RETRIES + 1


def test_waiting_is_reported_so_a_pause_does_not_look_like_a_hang(monkeypatch):
    seen = []
    monkeypatch.setattr(llm_providers.requests, 'post',
                        lambda *a, **k: FakeResponse(429, headers={'retry-after': '0'}))
    monkeypatch.setattr(llm_providers.time, 'sleep', lambda s: None)
    llm_providers.set_rate_limit_observer(
        lambda provider, wait, attempt, total: seen.append((provider, attempt))
    )
    try:
        llm_providers._post_with_retry('http://x', {}, {}, 10, 'Groq')
    finally:
        llm_providers.set_rate_limit_observer(None)

    assert seen == [('Groq', 1), ('Groq', 2), ('Groq', 3), ('Groq', 4)]


# --------------------------------------------------------------------------
# Empty responses
#
# Reasoning models can spend the whole token budget thinking and return no
# content. Returning '' silently would make every email fall back to
# 'important' while looking like it worked.
# --------------------------------------------------------------------------

def test_groq_empty_content_raises_instead_of_returning_nothing(monkeypatch):
    monkeypatch.setattr(llm_providers, 'GROQ_API_KEY', 'gsk_test')
    monkeypatch.setattr(llm_providers, '_post_with_retry',
                        lambda *a, **k: FakeResponse(200, body={
                            'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}]
                        }))
    provider = LLMProvider('groq')
    with pytest.raises(Exception, match='empty content'):
        provider._call_groq('sys', 'user', 100, 0.1)


def test_gemini_empty_text_raises(monkeypatch):
    monkeypatch.setattr(llm_providers, 'GEMINI_API_KEY', 'gem_test')
    monkeypatch.setattr(llm_providers, '_post_with_retry',
                        lambda *a, **k: FakeResponse(200, body={
                            'candidates': [{'content': {'parts': []}, 'finishReason': 'MAX_TOKENS'}]
                        }))
    provider = LLMProvider('gemini')
    with pytest.raises(Exception, match='empty text'):
        provider._call_gemini('sys', 'user', 100, 0.1)


def test_gemini_blocked_prompt_is_reported(monkeypatch):
    monkeypatch.setattr(llm_providers, 'GEMINI_API_KEY', 'gem_test')
    monkeypatch.setattr(llm_providers, '_post_with_retry',
                        lambda *a, **k: FakeResponse(200, body={'candidates': []}))
    provider = LLMProvider('gemini')
    with pytest.raises(Exception, match='no candidates'):
        provider._call_gemini('sys', 'user', 100, 0.1)


# --------------------------------------------------------------------------
# Request shape
# --------------------------------------------------------------------------

def test_groq_sends_system_and_user_roles_with_the_configured_model(monkeypatch):
    captured = {}

    def capture(url, headers, payload, timeout, provider):
        captured.update(url=url, headers=headers, payload=payload)
        return FakeResponse(200, body={'choices': [{'message': {'content': 'OK'}}]})

    monkeypatch.setattr(llm_providers, 'GROQ_API_KEY', 'gsk_test')
    monkeypatch.setattr(llm_providers, '_post_with_retry', capture)

    assert LLMProvider('groq')._call_groq('sys', 'user', 500, 0.1) == 'OK'
    assert [m['role'] for m in captured['payload']['messages']] == ['system', 'user']
    assert captured['headers']['Authorization'] == 'Bearer gsk_test'
    assert captured['payload']['model'] == llm_providers.GROQ_MODEL


def test_gemini_uses_system_instruction_and_the_api_key_header(monkeypatch):
    captured = {}

    def capture(url, headers, payload, timeout, provider):
        captured.update(url=url, headers=headers, payload=payload)
        return FakeResponse(200, body={
            'candidates': [{'content': {'parts': [{'text': 'OK'}]}, 'finishReason': 'STOP'}]
        })

    monkeypatch.setattr(llm_providers, 'GEMINI_API_KEY', 'gem_test')
    monkeypatch.setattr(llm_providers, '_post_with_retry', capture)

    assert LLMProvider('gemini')._call_gemini('sys', 'user', 500, 0.1) == 'OK'
    assert captured['payload']['systemInstruction']['parts'][0]['text'] == 'sys'
    assert captured['headers']['x-goog-api-key'] == 'gem_test'
    assert ':generateContent' in captured['url']


def test_gemini_retries_without_thinkingconfig_when_the_model_rejects_it(monkeypatch):
    """Newer flash-lite models 400 on thinkingConfig and don't need it."""
    attempts = []

    def capture(url, headers, payload, timeout, provider):
        attempts.append('thinkingConfig' in payload['generationConfig'])
        if attempts[-1]:
            return FakeResponse(400, body={'error': {'message': 'invalid argument'}})
        return FakeResponse(200, body={
            'candidates': [{'content': {'parts': [{'text': 'OK'}]}, 'finishReason': 'STOP'}]
        })

    monkeypatch.setattr(llm_providers, 'GEMINI_API_KEY', 'gem_test')
    monkeypatch.setattr(llm_providers, 'GEMINI_MODEL', 'gemini-2.5-flash')
    monkeypatch.setattr(llm_providers, '_post_with_retry', capture)

    assert LLMProvider('gemini')._call_gemini('sys', 'user', 500, 0.1) == 'OK'
    assert attempts == [True, False]
