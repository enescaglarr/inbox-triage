"""The pipeline's own behaviour: run windows, skip handling, dry runs."""

from datetime import datetime

import pytest
import pytz

from src.utils import TIME_SLOTS, determine_time_range, resolve_slot
from src.workflow import process_email_workflow_by_time


# --------------------------------------------------------------------------
# Run windows
# --------------------------------------------------------------------------

def test_each_slot_covers_a_different_window():
    windows = {slot: determine_time_range(slot) for slot in TIME_SLOTS}
    assert len(set(windows.values())) == 3


def test_windows_are_contiguous_so_no_email_is_missed_or_seen_twice():
    """Morning ends where afternoon starts, and so on."""
    _, morning_end = determine_time_range('morning')
    afternoon_start, afternoon_end = determine_time_range('afternoon')
    evening_start, _ = determine_time_range('evening')

    assert morning_end == afternoon_start
    assert afternoon_end == evening_start


def test_windows_use_the_configured_timezone():
    start, end = determine_time_range('evening')
    assert datetime.fromisoformat(start).tzinfo is not None
    # Europe/Istanbul is UTC+3 year round
    assert datetime.fromisoformat(start).utcoffset().total_seconds() == 3 * 3600
    assert datetime.fromisoformat(end).hour == 17


def test_unknown_slot_is_rejected():
    with pytest.raises(ValueError, match='Unknown slot'):
        determine_time_range('noon')


@pytest.mark.parametrize('hour,expected', [
    (0, 'morning'), (9, 'morning'), (13, 'morning'),
    (14, 'afternoon'), (16, 'afternoon'),
    (17, 'evening'), (23, 'evening'),
])
def test_slot_is_derived_from_the_clock(hour, expected):
    now = datetime.now(pytz.timezone('Europe/Istanbul')).replace(hour=hour)
    assert resolve_slot(now) == expected


# --------------------------------------------------------------------------
# Processing
# --------------------------------------------------------------------------

def test_skip_threads_are_excluded_from_everything(fake_pipeline):
    """A 'skip' thread must not be labelled, drafted, counted or summarised."""
    results = process_email_workflow_by_time(slot='morning')
    summary = results['summary']

    assert summary['categories'] == {'urgent': 1, 'important': 1, 'promotions': 1}
    assert summary['skipped'] == 1
    assert 't4' not in results['processed_threads']
    assert all(tid != 't4' for tid, _ in fake_pipeline.labels)


def test_labels_and_drafts_are_written_when_applying(fake_pipeline):
    process_email_workflow_by_time(slot='morning')

    assert fake_pipeline.labels == [
        ('t1', 'urgent'), ('t2', 'important'), ('t3', 'promotions')
    ]
    # Only the thread whose classification asked for a reply
    assert [tid for tid, _ in fake_pipeline.drafts] == ['t1']


def test_dry_run_writes_nothing_to_gmail(fake_pipeline):
    results = process_email_workflow_by_time(slot='morning', apply_changes=False)

    assert fake_pipeline.labels == []
    assert fake_pipeline.drafts == []
    # ...but the draft text is still generated so it can be previewed
    assert results['processed_threads']['t1']['generated_content']['draft']
    assert 'drafted_response_preview' in results['processed_threads']['t1']['actions_taken']


def test_progress_events_describe_the_run(fake_pipeline):
    events = []
    process_email_workflow_by_time(
        slot='evening', progress=lambda name, data: events.append((name, data))
    )
    names = [name for name, _ in events]

    assert names[0] == 'start'
    assert 'auth' in names and 'range' in names and 'threads' in names
    assert names[-1] == 'done'

    done = [data for name, data in events if name == 'thread_done']
    assert len(done) == 4                                  # skip included
    assert sum(1 for d in done if d['skipped']) == 1       # ...and flagged


def test_a_classification_error_degrades_one_thread_not_the_run(fake_pipeline, monkeypatch):
    """The thread falls back to a flagged 'important'; the others are untouched."""
    from src import utils

    calls = {'n': 0}
    real = utils.classify_thread_with_llm

    def explode_on_second(thread_data):
        calls['n'] += 1
        if calls['n'] == 2:
            raise RuntimeError('provider exploded')
        return real(thread_data)

    monkeypatch.setattr(utils, 'classify_thread_with_llm', explode_on_second)

    results = process_email_workflow_by_time(slot='morning')

    assert results['summary']['classification_failures'] == 1
    # every non-skip thread still reached a decision, the failed one included
    assert results['summary']['total_threads'] == 3
    assert results['summary']['skipped'] == 1
    failed = [t for t in results['processed_threads'].values() if t['classification_failed']]
    assert len(failed) == 1


def test_a_gmail_error_on_one_thread_does_not_kill_the_run(fake_pipeline, monkeypatch):
    """Labelling is per-thread, so a failure there must stay contained."""
    from src import workflow

    def explode_on_t2(service, thread_id, category):
        if thread_id == 't2':
            raise RuntimeError('Gmail rejected the label')
        fake_pipeline.labels.append((thread_id, category))
        return True

    monkeypatch.setattr(workflow, 'apply_colored_label', explode_on_t2)

    results = process_email_workflow_by_time(slot='morning')

    assert len(results['summary']['errors']) == 1
    assert 't2' in results['summary']['errors'][0]
    assert results['summary']['total_threads'] == 2   # t1 and t3 still went through


def test_a_fallback_classification_is_marked_not_reported_as_a_result(fake_pipeline, monkeypatch):
    """A failed LLM call defaults to 'important'; that must be visible."""
    from src import utils

    monkeypatch.setattr(utils, 'classify_thread_with_llm', lambda td: {
        'label': 'important', 'priority': 'medium', 'requires_response': False,
        'tasks': ['apply_label'], 'reasoning': 'Fallback due to error',
        'content_summary': 'Classification failed - manual review needed',
        'failed': True, 'error': '429 rate limited',
    })

    events = []
    results = process_email_workflow_by_time(
        slot='morning', progress=lambda n, d: events.append((n, d))
    )

    assert results['summary']['classification_failures'] == 4
    assert all(t['classification_failed'] for t in results['processed_threads'].values())
    assert all(d['classification_failed'] for n, d in events if n == 'thread_done')


def test_empty_window_finishes_cleanly(fake_pipeline, monkeypatch):
    from src import workflow
    monkeypatch.setattr(workflow, 'fetch_emails_for_time_range', lambda svc, a, b: [])

    events = []
    results = process_email_workflow_by_time(
        slot='morning', progress=lambda n, d: events.append((n, d))
    )

    assert results['summary']['total_threads'] == 0
    assert ('done', {'empty': True}) in events
