"""The plain-text run summary, shared by both entry points."""

from src.reporting import format_summary

RUN = {
    'start_datetime': '2026-08-30T17:00:00+03:00',
    'end_datetime': '2026-08-31T09:00:00+03:00',
    'summary': {
        'total_emails': 11, 'total_threads': 7,
        'categories': {'urgent': 1, 'important': 3, 'promotions': 3},
        'responses_drafted': 2, 'skipped': 2,
        'classification_failures': 0, 'already_processed': 0, 'errors': [],
    },
    'executive_summary': {
        'overview': {'key_themes': 'A contract deadline dominates the window.'},
        'urgent_items': [{'sender': 'Legal', 'context': 'Renewal needs signing.',
                          'action': 'Sign and return', 'deadline': 'Friday'}],
        'important_items': [],
    },
}


def test_every_category_is_reported():
    text = format_summary(RUN)
    for probe in ('Urgent', 'Important', 'Promotions', 'Skipped', 'Drafts written'):
        assert probe in text


def test_urgent_items_carry_their_deadline():
    text = format_summary(RUN)
    assert 'Legal' in text and '(deadline: Friday)' in text


def test_the_window_is_optional():
    """CloudWatch needs it; a terminal you just typed into does not."""
    assert 'Window' not in format_summary(RUN)
    assert 'Window' in format_summary(RUN, include_window=True)


def test_counts_that_are_zero_stay_quiet():
    text = format_summary(RUN)
    assert 'Already handled' not in text
    assert 'Classification failed' not in text


def test_a_degraded_run_says_so():
    run = {**RUN, 'summary': {**RUN['summary'],
                              'classification_failures': 2, 'already_processed': 3,
                              'errors': ['thread t9 blew up']}}
    text = format_summary(run)
    assert 'Classification failed on 2' in text
    assert 'Already handled  : 3' in text
    assert '1 thread(s) failed to process' in text


def test_an_empty_run_does_not_crash():
    text = format_summary({'summary': {}, 'executive_summary': {}})
    assert 'Emails processed : 0' in text
