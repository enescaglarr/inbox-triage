"""The AWS entry point: event handling, reporting, and failure semantics."""

import pytest


@pytest.fixture
def handler(monkeypatch, fake_pipeline):
    import lambda_function
    from src.workflow import process_email_workflow_by_time

    monkeypatch.setattr(lambda_function, 'process_email_workflow_by_time',
                        process_email_workflow_by_time)
    monkeypatch.setattr(lambda_function, 'ENABLE_S3_ARCHIVE', False)
    monkeypatch.setattr(lambda_function, 'SNS_TOPIC_ARN', '')
    return lambda_function


def test_lambda_defaults_are_set_for_the_runtime(monkeypatch):
    """The container filesystem is wiped between runs and only /tmp is writable.

    Loaded with nothing preset, the handler must pick the SSM token store and a
    writable status directory on its own.
    """
    import importlib
    import os

    monkeypatch.delenv('TOKEN_STORE', raising=False)
    monkeypatch.delenv('STATUS_DIR', raising=False)

    import lambda_function
    importlib.reload(lambda_function)

    assert os.environ['TOKEN_STORE'] == 'ssm'
    assert os.environ['STATUS_DIR'] == '/tmp'


def test_a_file_token_store_is_flagged_as_unusable_in_lambda(monkeypatch, caplog):
    """A stray .env could set this; losing the token every run would be silent."""
    import importlib
    import logging

    from src import config

    monkeypatch.setenv('TOKEN_STORE', 'file')
    # The handler reads config.TOKEN_STORE, and reloading the handler alone
    # leaves config holding whatever it was imported with.
    importlib.reload(config)

    import lambda_function
    with caplog.at_level(logging.WARNING):
        importlib.reload(lambda_function)

    assert any('cannot persist across Lambda' in r.message for r in caplog.records)


def test_an_empty_event_derives_the_slot_from_the_clock(handler):
    result = handler.lambda_handler({}, None)
    assert result['statusCode'] == 200
    assert result['slot'] in ('morning', 'afternoon', 'evening')


def test_an_explicit_slot_replays_that_window(handler):
    assert handler.lambda_handler({'slot': 'morning'}, None)['slot'] == 'morning'


def test_an_unknown_slot_is_rejected_without_running(handler):
    result = handler.lambda_handler({'slot': 'noon'}, None)
    assert result['statusCode'] == 400
    assert "Unknown slot 'noon'" in result['error']


def test_a_none_event_is_tolerated(handler):
    assert handler.lambda_handler(None, None)['statusCode'] == 200


def test_the_response_summarises_the_run(handler):
    result = handler.lambda_handler({'slot': 'evening'}, None)
    assert result['categories'] == {'urgent': 1, 'important': 1, 'promotions': 1}
    assert result['skipped'] == 1
    assert result['drafts'] == 1
    assert result['errors'] == 0


def test_sns_is_notified_on_success(handler, monkeypatch):
    sent = []
    monkeypatch.setattr(handler, 'SNS_TOPIC_ARN', 'arn:aws:sns:us-east-1:1:topic')
    monkeypatch.setattr(handler, 'send_sns_notification',
                        lambda subject, body, success=True: sent.append((subject, success)))

    handler.lambda_handler({'slot': 'morning'}, None)

    assert len(sent) == 1 and sent[0][1] is True


def test_no_sns_call_when_no_topic_is_configured(handler, monkeypatch):
    sent = []
    monkeypatch.setattr(handler, 'send_sns_notification',
                        lambda *a, **k: sent.append(a))
    handler.lambda_handler({'slot': 'morning'}, None)
    assert sent == []


def test_a_failure_notifies_then_re_raises(handler, monkeypatch):
    """Re-raising is what makes Lambda record the invocation as an error."""
    sent = []

    def explode(**kwargs):
        raise RuntimeError('Gmail unreachable')

    monkeypatch.setattr(handler, 'process_email_workflow_by_time', explode)
    monkeypatch.setattr(handler, 'SNS_TOPIC_ARN', 'arn:aws:sns:us-east-1:1:topic')
    monkeypatch.setattr(handler, 'send_sns_notification',
                        lambda subject, body, success=True: sent.append((subject, success)))

    with pytest.raises(RuntimeError, match='Gmail unreachable'):
        handler.lambda_handler({}, None)

    assert sent == [('Run failed', False)]


def test_s3_archiving_can_be_switched_off(handler, monkeypatch):
    saved = []
    monkeypatch.setattr(handler, 'save_summary_to_s3',
                        lambda data, period: saved.append(period) or True)

    handler.lambda_handler({'slot': 'morning'}, None)
    assert saved == []

    monkeypatch.setattr(handler, 'ENABLE_S3_ARCHIVE', True)
    handler.lambda_handler({'slot': 'morning'}, None)
    assert len(saved) == 1


def test_summary_text_covers_the_categories(handler):
    from src.workflow import process_email_workflow_by_time

    results = process_email_workflow_by_time(slot='morning')
    report = handler.format_summary(results)

    for probe in ('Urgent', 'Important', 'Promotions', 'Skipped', 'Drafts written'):
        assert probe in report
    assert 'Key themes' in report


def test_the_lambda_import_path_needs_nothing_the_package_lacks():
    """Guards against a module-level import that only exists on a dev machine.

    The deployment package carries a deliberately small dependency set, and
    anything imported at module scope has to be in it — a missing one is not a
    test failure but a crash on the first real invocation. `boto3` is allowed
    because the Lambda runtime provides it; `google_auth_oauthlib` is not,
    which is why the browser consent flow imports it inside the function.
    """
    import ast
    import pathlib

    packaged = {
        'requests', 'pytz', 'google', 'googleapiclient', 'httplib2',
        'uritemplate', 'boto3', 'botocore',
        'src',   # the project's own package, copied into the zip by the build
    }
    stdlib = {
        'json', 'os', 'sys', 'logging', 'datetime', 'typing', 'base64', 'email',
        'pathlib', 'time', 'queue', 'threading', 'pickle', 'glob', 'argparse',
        'importlib', 'subprocess', 're', 'collections', 'functools', 'itertools',
    }
    optional = {'dotenv'}   # config.py already guards this one with try/except

    root = pathlib.Path(__file__).parent.parent
    modules = [root / 'lambda_function.py'] + sorted((root / 'src').glob('*.py'))

    offenders = []
    for path in modules:
        for node in ast.parse(path.read_text()).body:   # module scope only
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split('.')[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split('.')[0]]
            for name in names:
                if name not in packaged | stdlib | optional:
                    offenders.append(f'{path.name}: {name}')

    assert not offenders, (
        'module-level imports the Lambda package does not ship: '
        + ', '.join(offenders)
        + ' — either add it to scripts/build_lambda.sh or import it lazily'
    )
