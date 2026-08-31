import json
import time
import boto3
import logging
import requests
from typing import Dict, Optional

from .config import (
    LLM_PROVIDER, BEDROCK_REGION, MODEL_ID,
    OLLAMA_BASE_URL, OLLAMA_MODEL,
    GROQ_API_KEY, GROQ_BASE_URL, GROQ_MODEL, GROQ_REASONING_EFFORT,
    GEMINI_API_KEY, GEMINI_BASE_URL, GEMINI_MODEL, GEMINI_THINKING_BUDGET
)


# Free tiers are rate limited by tokens-per-minute, and the wait is usually only
# a few seconds. Retrying beats failing the thread and falling back to a default
# label, which looks like a successful classification but isn't one.
MAX_RETRIES = 4
# Gemini's per-minute quota can ask for a full 60s window to reset
MAX_RETRY_WAIT = 65.0

# Set by the workflow so a rate-limit wait shows up in the live log instead of
# looking like the run has frozen. One run at a time, so a module global is fine.
_rate_limit_observer = None


def set_rate_limit_observer(callback) -> None:
    """Register (or clear, with None) a callback(provider, wait, attempt, total)."""
    global _rate_limit_observer
    _rate_limit_observer = callback


def _retry_delay(response, attempt: int) -> float:
    """How long to wait before retrying a rate-limited request.

    Providers disagree on where they put this. Groq uses the standard
    Retry-After header; Gemini omits it and puts a RetryInfo block in the JSON
    body instead. Guessing with plain backoff is not good enough — Gemini's
    per-minute quota can need a full 60s, and backing off for 8s just burns
    the retry budget and fails the thread.
    """
    header = response.headers.get('retry-after')
    if header:
        try:
            # A second of slack, since the server's clock is the one that counts
            return min(float(header) + 1.0, MAX_RETRY_WAIT)
        except ValueError:
            pass

    # Gemini: error.details[] contains {"@type": ".../RetryInfo", "retryDelay": "59s"}
    try:
        details = response.json().get('error', {}).get('details', [])
        for detail in details:
            if 'RetryInfo' in detail.get('@type', '') and detail.get('retryDelay'):
                seconds = float(str(detail['retryDelay']).rstrip('s'))
                return min(seconds + 1.0, MAX_RETRY_WAIT)
    except (ValueError, AttributeError):
        pass

    return min(2.0 ** attempt, MAX_RETRY_WAIT)


def _post_with_retry(url: str, headers: Dict, payload: Dict, timeout: int, provider: str):
    """POST, retrying while the provider says we are rate limited."""
    response = None
    for attempt in range(MAX_RETRIES + 1):
        response = requests.post(url, headers=headers, json=payload, timeout=timeout)

        if response.status_code != 429 or attempt == MAX_RETRIES:
            return response

        wait = _retry_delay(response, attempt)
        logging.warning(
            f"{provider} rate limited, waiting {wait:.1f}s "
            f"(retry {attempt + 1}/{MAX_RETRIES})"
        )
        if _rate_limit_observer:
            try:
                _rate_limit_observer(provider, wait, attempt + 1, MAX_RETRIES)
            except Exception:
                pass  # never let reporting break the run
        time.sleep(wait)

    return response


class LLMProvider:
    """Unified interface for different LLM providers."""

    SUPPORTED = ('bedrock', 'ollama', 'groq', 'gemini')

    def __init__(self, provider: Optional[str] = None):
        self.provider = (provider or LLM_PROVIDER).lower()
        self._setup_client()

    def _setup_client(self):
        """Initialize the appropriate client based on provider."""
        if self.provider == 'bedrock':
            self.client = boto3.client('bedrock-runtime', region_name=BEDROCK_REGION)
        elif self.provider == 'groq':
            if not GROQ_API_KEY:
                raise ValueError("GROQ_API_KEY is not set. Add it to your .env file.")
        elif self.provider == 'gemini':
            if not GEMINI_API_KEY:
                raise ValueError("GEMINI_API_KEY is not set. Add it to your .env file.")
        elif self.provider == 'ollama':
            # Ollama uses direct HTTP requests to a local server
            pass
        else:
            raise ValueError(
                f"Unsupported LLM provider: {self.provider}. "
                f"Choose one of: {', '.join(self.SUPPORTED)}"
            )

    def call_llm(self, system_prompt: str, user_prompt: str, max_tokens: int = 500, temperature: float = 0.1) -> str:
        """Call the configured LLM provider with given prompts."""

        if self.provider == 'bedrock':
            return self._call_bedrock(system_prompt, user_prompt, max_tokens, temperature)
        elif self.provider == 'ollama':
            return self._call_ollama(system_prompt, user_prompt, max_tokens, temperature)
        elif self.provider == 'groq':
            return self._call_groq(system_prompt, user_prompt, max_tokens, temperature)
        elif self.provider == 'gemini':
            return self._call_gemini(system_prompt, user_prompt, max_tokens, temperature)
        else:
            raise ValueError(f"Provider {self.provider} not implemented")

    def _call_bedrock(self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float) -> str:
        """Call AWS Bedrock Llama 3.3 70B."""
        try:
            request_body = {
                "prompt": f"<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n{system_prompt}<|eot_id|><|start_header_id|>user<|end_header_id|>\n{user_prompt}<|eot_id|><|start_header_id|>assistant<|end_header_id|>",
                "max_gen_len": max_tokens,
                "temperature": temperature,
                "top_p": 0.9
            }

            response = self.client.invoke_model(
                modelId=MODEL_ID,
                body=json.dumps(request_body)
            )

            response_body = json.loads(response['body'].read())
            return response_body['generation'].strip()

        except Exception as e:
            logging.error(f"Bedrock error: {e}")
            raise

    def _call_ollama(self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float) -> str:
        """Call local Ollama instance."""
        try:
            payload = {
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens
                },
                "stream": False
            }

            response = requests.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json=payload,
                timeout=60
            )

            if response.status_code == 200:
                result = response.json()
                return result['message']['content'].strip()
            else:
                raise Exception(f"Ollama API error: {response.status_code}")

        except Exception as e:
            logging.error(f"Ollama error: {e}")
            raise

    def _call_groq(self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float) -> str:
        """Call Groq via its OpenAI-compatible chat completions endpoint."""
        try:
            payload = {
                "model": GROQ_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": False
            }

            # Reasoning models spend part of max_tokens thinking before they
            # answer; capping that keeps the budget available for the response.
            if GROQ_REASONING_EFFORT:
                payload["reasoning_effort"] = GROQ_REASONING_EFFORT

            response = _post_with_retry(
                f"{GROQ_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json"
                },
                payload=payload,
                timeout=90,
                provider="Groq",
            )

            if response.status_code != 200:
                raise Exception(f"Groq API error {response.status_code}: {response.text}")

            result = response.json()
            choice = result['choices'][0]
            text = (choice['message'].get('content') or '').strip()

            if not text:
                # A reasoning model that used the whole budget thinking returns
                # an empty message. Failing here beats handing back '' and
                # letting the caller silently fall back to a default label.
                finish_reason = choice.get('finish_reason', 'unknown')
                raise Exception(
                    f"Groq returned empty content (finish_reason={finish_reason}). "
                    f"Raise max_tokens or lower GROQ_REASONING_EFFORT "
                    f"(currently '{GROQ_REASONING_EFFORT or 'unset'}')."
                )

            return text

        except Exception as e:
            logging.error(f"Groq error: {e}")
            raise

    def _call_gemini(self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float) -> str:
        """Call Google Gemini via the generateContent REST endpoint."""
        try:
            generation_config = {
                "temperature": temperature,
                "maxOutputTokens": max_tokens
            }

            # 2.5-series models spend output budget on reasoning unless told not to
            if GEMINI_MODEL.startswith('gemini-2.5'):
                generation_config["thinkingConfig"] = {"thinkingBudget": GEMINI_THINKING_BUDGET}

            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": generation_config
            }

            url = f"{GEMINI_BASE_URL}/models/{GEMINI_MODEL}:generateContent"
            headers = {
                "x-goog-api-key": GEMINI_API_KEY,
                "Content-Type": "application/json"
            }

            response = _post_with_retry(url, headers, payload, 90, "Gemini")

            # Not every model accepts thinkingConfig - the newer flash-lite ones
            # reject it outright and don't need it. Drop it and try once more
            # rather than failing on a parameter that was only an optimisation.
            if response.status_code == 400 and "thinkingConfig" in generation_config:
                logging.info(f"{GEMINI_MODEL} rejected thinkingConfig; retrying without it")
                generation_config.pop("thinkingConfig")
                response = _post_with_retry(url, headers, payload, 90, "Gemini")

            if response.status_code != 200:
                raise Exception(f"Gemini API error {response.status_code}: {response.text}")

            result = response.json()
            candidates = result.get('candidates', [])

            if not candidates:
                # Usually means the prompt was blocked by a safety filter
                raise Exception(f"Gemini returned no candidates: {json.dumps(result)}")

            candidate = candidates[0]
            parts = candidate.get('content', {}).get('parts', [])
            text = ''.join(part['text'] for part in parts if 'text' in part).strip()

            if not text:
                finish_reason = candidate.get('finishReason', 'UNKNOWN')
                raise Exception(
                    f"Gemini returned empty text (finishReason={finish_reason}). "
                    f"Try raising max_tokens or GEMINI_THINKING_BUDGET=0."
                )

            return text

        except Exception as e:
            logging.error(f"Gemini error: {e}")
            raise


# Global LLM instance, built on first use so that importing this module never
# fails just because the selected provider's credentials are missing.
_llm = None

# Provider currently in effect; starts from .env but can be overridden at runtime
# (the web simulator lets you pick a provider per run).
_active_provider = LLM_PROVIDER


def set_provider(name: str) -> None:
    """Switch the active LLM provider and drop the cached client."""
    global _llm, _active_provider
    name = name.lower()
    if name not in LLMProvider.SUPPORTED:
        raise ValueError(
            f"Unsupported LLM provider: {name}. "
            f"Choose one of: {', '.join(LLMProvider.SUPPORTED)}"
        )
    _active_provider = name
    _llm = None


def current_provider() -> str:
    """Name of the provider that calls will currently go to."""
    return _active_provider


def get_llm() -> LLMProvider:
    """Return the shared LLMProvider, creating it on first use."""
    global _llm
    if _llm is None:
        _llm = LLMProvider(_active_provider)
    return _llm


def call_llm(system_prompt: str, user_prompt: str, max_tokens: int = 500, temperature: float = 0.1) -> str:
    """Convenience function to call the configured LLM."""
    return get_llm().call_llm(system_prompt, user_prompt, max_tokens, temperature)
