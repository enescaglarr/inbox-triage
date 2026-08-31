"""Shared fixtures.

Every test runs against a fake mailbox and a fake LLM: no network, no Gmail,
no API keys. The point is to exercise the pipeline's own logic — which threads
get labelled, what a dry run does, how failures propagate — not to re-test
somebody else's API client.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# Settings must be in place before src.config is imported anywhere
os.environ.setdefault('LLM_PROVIDER', 'groq')
os.environ.setdefault('GROQ_API_KEY', 'gsk_test')
os.environ.setdefault('GEMINI_API_KEY', 'gem_test')
os.environ.setdefault('TIMEZONE', 'Europe/Istanbul')
os.environ.setdefault('TZ_LABEL', 'TRT')
os.environ.setdefault('AWS_REGION', 'us-east-1')
os.environ.setdefault('ENABLE_S3_ARCHIVE', 'false')
os.environ.setdefault('SNS_TOPIC_ARN', '')


# The four categories, one thread each, so a test can assert on the whole
# taxonomy at once.
FAKE_THREADS = {
    't1': {
        'subject': 'Contract renewal - signature needed by Friday',
        'total_messages': 2,
        'participants': ['legal@acme.com'],
        'messages': [
            {'from': 'Legal <legal@acme.com>', 'to': 'me', 'content': 'Please sign by Friday.'},
            {'from': 'me', 'to': 'legal@acme.com', 'content': 'Looking at it.'},
        ],
    },
    't2': {
        'subject': 'Q3 roadmap review notes',
        'total_messages': 1,
        'participants': ['pm@acme.com'],
        'messages': [{'from': 'PM <pm@acme.com>', 'to': 'me', 'content': 'Notes attached.'}],
    },
    't3': {
        'subject': '50% off everything this weekend',
        'total_messages': 1,
        'participants': ['deals@shop.com'],
        'messages': [{'from': 'Shop <deals@shop.com>', 'to': 'me', 'content': 'Big sale!'}],
    },
    't4': {
        'subject': 'Nightly backup completed successfully',
        'total_messages': 1,
        'participants': ['cron@server'],
        'messages': [{'from': 'cron@server', 'to': 'me', 'content': 'OK, 0 errors.'}],
    },
}

CLASSIFICATIONS = {
    't1': ('urgent', 'high', True),
    't2': ('important', 'medium', False),
    't3': ('promotions', 'low', False),
    't4': ('skip', 'low', False),
}

EXECUTIVE_SUMMARY = {
    'date': '2026-08-31',
    'overview': {
        'total_emails': 4, 'urgent_count': 1, 'important_count': 1,
        'promotions_count': 1, 'responses_drafted': 1,
        'key_themes': 'One contract deadline dominates the window.',
    },
    'urgent_items': [{
        'sender': 'Legal', 'subject': 'Contract renewal',
        'context': 'Legal needs the renewal signed.',
        'action': 'Sign and return', 'deadline': 'Friday',
    }],
    'important_items': [{
        'sender': 'PM', 'subject': 'Q3 roadmap',
        'context': 'Roadmap notes to review.',
        'action': 'Read notes', 'priority_reason': 'Planning dependency',
    }],
    'promotions_summary': 'One retail sale email.',
    'insights': {'response_rate': '1 out of 3 emails needed responses'},
}


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch, tmp_path):
    """Keep every test's on-disk state to itself.

    The processed-thread log defaults to the project root; without this a test
    that runs the pipeline would leave a log behind and the next one would think
    the work was already done.
    """
    import importlib
    from src import config, processed_log

    monkeypatch.setenv('PROCESSED_LOG_FILE', str(tmp_path / 'processed.json'))
    monkeypatch.setenv('STATUS_DIR', str(tmp_path))
    importlib.reload(config)
    importlib.reload(processed_log)
    yield
    importlib.reload(config)
    importlib.reload(processed_log)


class GmailCalls:
    """Records what the pipeline tried to write to Gmail."""

    def __init__(self):
        self.labels = []
        self.drafts = []

    def reset(self):
        self.labels.clear()
        self.drafts.clear()


@pytest.fixture
def gmail_calls():
    return GmailCalls()


@pytest.fixture
def fake_pipeline(monkeypatch, gmail_calls, tmp_path):
    """Point the workflow at a fake mailbox and a fake classifier.

    `workflow` imports these names directly, so both modules have to be
    patched — patching only `utils` would leave the workflow using the real
    functions it bound at import time.
    """
    from src import utils, workflow

    monkeypatch.setenv('STATUS_DIR', str(tmp_path))

    def fake_classify(thread_data):
        tid = next(k for k, v in FAKE_THREADS.items()
                   if v['subject'] == thread_data['subject'])
        category, priority, needs_reply = CLASSIFICATIONS[tid]
        return {
            'label': category,
            'priority': priority,
            'requires_response': needs_reply,
            'tasks': ['apply_label'] + (['draft_response'] if needs_reply else []),
            'reasoning': f'because {category}',
            'content_summary': f'Summary of {thread_data["subject"]}.',
            'failed': False,
        }

    def fake_label(service, thread_id, category):
        gmail_calls.labels.append((thread_id, category))
        return True

    def fake_draft(service, thread_id, content, subject):
        gmail_calls.drafts.append((thread_id, subject))
        return True

    # Resolves classify_thread_with_llm at call time, so a test that overrides
    # it later is honoured through the batch path too.
    def fake_batch(threads):
        return [utils.classify_thread_with_llm(t) for t in threads]

    replacements = {
        'authenticate_gmail': lambda **kwargs: 'FAKE_SERVICE',
        'classify_threads_batch': fake_batch,
        'fetch_emails_for_time_range': lambda svc, a, b: [{'id': k} for k in FAKE_THREADS],
        'club_threads_together': lambda emails: FAKE_THREADS,
        'classify_thread_with_llm': fake_classify,
        'apply_colored_label': fake_label,
        'draft_response_with_llm': lambda td: 'Signing today and sending it back.',
        'save_gmail_draft': fake_draft,
        'save_status': lambda date, status: str(tmp_path / f'status_{date}.json'),
        'generate_daily_summary': lambda status: EXECUTIVE_SUMMARY,
    }

    for name, replacement in replacements.items():
        monkeypatch.setattr(utils, name, replacement)
        monkeypatch.setattr(workflow, name, replacement, raising=False)

    return gmail_calls
