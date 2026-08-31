"""Re-running a window must not label or draft the same thread twice."""

import importlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from src.workflow import process_email_workflow_by_time


@pytest.fixture
def log_file(monkeypatch, tmp_path):
    """Point the processed-thread log at a temporary file."""
    from src import config, processed_log, workflow

    path = tmp_path / 'processed.json'
    monkeypatch.setenv('PROCESSED_LOG_FILE', str(path))
    monkeypatch.setenv('TOKEN_STORE', 'file')
    importlib.reload(config)
    importlib.reload(processed_log)
    monkeypatch.setattr(workflow, 'processed_log', processed_log)
    monkeypatch.setattr(workflow, 'SKIP_PROCESSED', True)
    yield path
    importlib.reload(config)
    importlib.reload(processed_log)


def test_a_second_run_over_the_same_window_writes_nothing_again(fake_pipeline, log_file):
    process_email_workflow_by_time(slot='morning')
    first_labels = list(fake_pipeline.labels)
    first_drafts = list(fake_pipeline.drafts)
    assert first_labels and first_drafts

    fake_pipeline.reset()
    results = process_email_workflow_by_time(slot='morning')

    assert fake_pipeline.labels == [], 'labels must not be re-applied'
    assert fake_pipeline.drafts == [], 'a duplicate draft must not be created'
    assert results['summary']['already_processed'] == 3


def test_the_log_records_what_was_done(fake_pipeline, log_file):
    process_email_workflow_by_time(slot='morning')

    entries = json.loads(log_file.read_text())
    assert entries['t1']['category'] == 'urgent'
    assert entries['t1']['drafted'] is True
    assert entries['t2']['drafted'] is False
    assert 't4' not in entries, 'skipped threads are never acted on'


def test_a_re_classified_thread_is_processed_again(fake_pipeline, log_file, monkeypatch):
    """Only genuinely repeated work is skipped, not a changed decision."""
    from src import utils

    process_email_workflow_by_time(slot='morning')
    fake_pipeline.reset()

    original = utils.classify_thread_with_llm

    def reclassify_t1(thread_data):
        outcome = original(thread_data)
        if thread_data['subject'].startswith('Contract renewal'):
            outcome = {**outcome, 'label': 'important'}
        return outcome

    monkeypatch.setattr(utils, 'classify_thread_with_llm', reclassify_t1)
    process_email_workflow_by_time(slot='morning')

    assert ('t1', 'important') in fake_pipeline.labels


def test_a_dry_run_neither_reads_nor_writes_the_log(fake_pipeline, log_file):
    """A preview must not make the real run think the work is already done."""
    process_email_workflow_by_time(slot='morning', apply_changes=False)
    assert not log_file.exists()

    process_email_workflow_by_time(slot='morning')
    assert fake_pipeline.labels, 'the real run still has work to do'


def test_the_guard_can_be_switched_off(fake_pipeline, log_file, monkeypatch):
    from src import workflow

    process_email_workflow_by_time(slot='morning')
    fake_pipeline.reset()

    monkeypatch.setattr(workflow, 'SKIP_PROCESSED', False)
    process_email_workflow_by_time(slot='morning')

    assert fake_pipeline.labels, 'with the guard off, everything is reprocessed'


def test_old_entries_expire(log_file, monkeypatch):
    from src import processed_log

    stale = (datetime.now(timezone.utc) - timedelta(days=99)).isoformat()
    fresh = datetime.now(timezone.utc).isoformat()
    log_file.write_text(json.dumps({
        'old': {'category': 'urgent', 'drafted': True, 'at': stale},
        'new': {'category': 'urgent', 'drafted': True, 'at': fresh},
    }))

    entries = processed_log.load()

    assert 'new' in entries and 'old' not in entries


def test_a_corrupt_log_does_not_stop_a_run(fake_pipeline, log_file):
    """Losing the log costs a duplicate draft; refusing to run costs the day's email."""
    log_file.write_text('{ this is not json')

    results = process_email_workflow_by_time(slot='morning')

    assert results['summary']['total_threads'] == 3
    assert fake_pipeline.labels
