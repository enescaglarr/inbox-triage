"""Where the OAuth token lives, and how authentication behaves without one."""

import json
import os
import pickle
import types

import pytest
from google.oauth2.credentials import Credentials

SCOPES = ['https://www.googleapis.com/auth/gmail.modify']


def make_credentials(token='access-token', refresh_token='rt-123'):
    return Credentials(
        token=token,
        refresh_token=refresh_token,
        token_uri='https://oauth2.googleapis.com/token',
        client_id='cid.apps.googleusercontent.com',
        client_secret='secret',
        scopes=SCOPES,
        account='someone@example.com',
    )


@pytest.fixture
def file_store(monkeypatch, tmp_path):
    """token_store pointed at a temporary JSON file."""
    import importlib
    from src import config, token_store

    monkeypatch.setenv('TOKEN_STORE', 'file')
    monkeypatch.setenv('TOKEN_FILE', str(tmp_path / 'token.json'))
    monkeypatch.setenv('LEGACY_TOKEN_FILE', str(tmp_path / 'token.pickle'))
    importlib.reload(config)
    importlib.reload(token_store)
    yield token_store, tmp_path
    importlib.reload(config)
    importlib.reload(token_store)


@pytest.fixture
def ssm_store(monkeypatch):
    """token_store pointed at a fake SSM Parameter Store."""
    import importlib
    from src import config, token_store

    monkeypatch.setenv('TOKEN_STORE', 'ssm')
    monkeypatch.setenv('SSM_TOKEN_PARAMETER', '/test/oauth-token')
    importlib.reload(config)
    importlib.reload(token_store)

    class ParameterNotFound(Exception):
        pass

    class FakeSSM:
        exceptions = types.SimpleNamespace(ParameterNotFound=ParameterNotFound)

        def __init__(self):
            self.store = {}
            self.puts = []

        def get_parameter(self, Name, WithDecryption=False):
            if Name not in self.store:
                raise ParameterNotFound(Name)
            return {'Parameter': {'Value': self.store[Name], 'Version': 1}}

        def put_parameter(self, Name, Value, Type, Overwrite, **kwargs):
            self.store[Name] = Value
            self.puts.append({'Name': Name, 'Type': Type, 'Overwrite': Overwrite})

    fake = FakeSSM()
    monkeypatch.setattr(token_store, '_ssm_client', lambda: fake)
    yield token_store, fake
    importlib.reload(config)
    importlib.reload(token_store)


# --------------------------------------------------------------------------
# File backend
# --------------------------------------------------------------------------

def test_empty_store_returns_none(file_store):
    store, _ = file_store
    assert store.load_credentials() is None


def test_round_trip(file_store):
    store, _ = file_store
    store.save_credentials(make_credentials())
    loaded = store.load_credentials()
    assert loaded.refresh_token == 'rt-123'
    assert loaded.token == 'access-token'


def test_token_is_written_as_json_not_pickle(file_store):
    """Unpickling executes code, so a tampered token file must not be a vector."""
    store, tmp_path = file_store
    store.save_credentials(make_credentials())
    data = json.loads((tmp_path / 'token.json').read_text())
    assert data['refresh_token'] == 'rt-123'


def test_token_file_is_owner_readable_only(file_store):
    store, tmp_path = file_store
    store.save_credentials(make_credentials())
    assert oct(os.stat(tmp_path / 'token.json').st_mode)[-3:] == '600'


def test_a_legacy_pickle_token_is_migrated_on_first_read(file_store):
    store, tmp_path = file_store
    with open(tmp_path / 'token.pickle', 'wb') as handle:
        pickle.dump(make_credentials(refresh_token='rt-legacy'), handle)

    loaded = store.load_credentials()

    assert loaded.refresh_token == 'rt-legacy'
    assert (tmp_path / 'token.json').exists(), 'migration should write the JSON form'


# --------------------------------------------------------------------------
# SSM backend
# --------------------------------------------------------------------------

def test_missing_parameter_returns_none(ssm_store):
    store, _ = ssm_store
    assert store.load_credentials() is None


def test_ssm_round_trip_stores_an_encrypted_parameter(ssm_store):
    store, fake = ssm_store
    store.save_credentials(make_credentials(refresh_token='rt-ssm'))

    assert fake.puts[-1]['Type'] == 'SecureString'
    assert fake.puts[-1]['Overwrite'] is True
    assert store.load_credentials().refresh_token == 'rt-ssm'


def test_describe_store_names_the_backend(ssm_store):
    store, _ = ssm_store
    assert 'SSM parameter' in store.describe_store()


def test_unknown_backend_is_rejected(monkeypatch):
    import importlib
    from src import config, token_store

    monkeypatch.setenv('TOKEN_STORE', 'dynamodb')
    importlib.reload(config)
    importlib.reload(token_store)
    try:
        with pytest.raises(token_store.TokenStoreError, match="Use 'file' or 'ssm'"):
            token_store.load_credentials()
    finally:
        importlib.reload(config)
        importlib.reload(token_store)


# --------------------------------------------------------------------------
# authenticate_gmail
# --------------------------------------------------------------------------

def test_headless_run_refuses_to_open_a_browser(file_store, monkeypatch):
    """Lambda has no browser: a missing token must fail fast, not hang."""
    from src import utils

    store, _ = file_store
    monkeypatch.setattr(utils, 'load_credentials', store.load_credentials)
    monkeypatch.setattr(utils, 'describe_store', store.describe_store)

    with pytest.raises(RuntimeError, match='upload_token.py'):
        utils.authenticate_gmail(allow_interactive=False)


def test_an_expired_token_is_refreshed_and_written_back(file_store, monkeypatch):
    """Otherwise every run would start from a stale token."""
    from src import utils

    store, _ = file_store
    store.save_credentials(make_credentials(token=None))

    refreshed = {'n': 0}

    def fake_refresh(self, request):
        refreshed['n'] += 1
        self.token = 'new-access-token'

    monkeypatch.setattr(Credentials, 'refresh', fake_refresh)
    monkeypatch.setattr(utils, 'load_credentials', store.load_credentials)
    monkeypatch.setattr(utils, 'save_credentials', store.save_credentials)
    monkeypatch.setattr(utils, 'build', lambda *a, **k: 'GMAIL_SERVICE')

    assert utils.authenticate_gmail(allow_interactive=False) == 'GMAIL_SERVICE'
    assert refreshed['n'] == 1
    assert store.load_credentials().token == 'new-access-token'


def test_a_valid_token_is_used_without_refreshing(file_store, monkeypatch):
    from src import utils

    store, _ = file_store
    store.save_credentials(make_credentials())

    monkeypatch.setattr(Credentials, 'valid', property(lambda self: True))
    monkeypatch.setattr(utils, 'load_credentials', store.load_credentials)
    monkeypatch.setattr(utils, 'build', lambda *a, **k: 'GMAIL_SERVICE')
    monkeypatch.setattr(Credentials, 'refresh',
                        lambda self, r: pytest.fail('should not refresh a valid token'))

    assert utils.authenticate_gmail(allow_interactive=False) == 'GMAIL_SERVICE'
