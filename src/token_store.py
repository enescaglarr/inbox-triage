"""Where the Gmail OAuth token is kept.

Locally the token is a JSON file next to the code. On Lambda the filesystem is
wiped between invocations, so a refreshed token would be lost — there it lives
in SSM Parameter Store instead, which is free for standard parameters.

Both backends store the same thing: the JSON produced by
`google.oauth2.credentials.Credentials.to_json()`.
"""

import json
import logging
import os
import pickle
from typing import Optional

from google.oauth2.credentials import Credentials

from .config import (
    SCOPES, TOKEN_STORE, TOKEN_FILE, LEGACY_TOKEN_FILE,
    SSM_TOKEN_PARAMETER, AWS_REGION,
)


class TokenStoreError(RuntimeError):
    """Raised when the token cannot be read from or written to its backend."""


# --------------------------------------------------------------------------
# File backend
# --------------------------------------------------------------------------

def _read_file() -> Optional[str]:
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'r', encoding='utf-8') as handle:
            return handle.read()

    # Migrate a token.pickle written by an earlier version of this project
    if os.path.exists(LEGACY_TOKEN_FILE):
        logging.info(f"Migrating legacy token {LEGACY_TOKEN_FILE} -> {TOKEN_FILE}")
        with open(LEGACY_TOKEN_FILE, 'rb') as handle:
            creds = pickle.load(handle)
        raw = creds.to_json()
        _write_file(raw)
        return raw

    return None


def _write_file(raw: str) -> None:
    with open(TOKEN_FILE, 'w', encoding='utf-8') as handle:
        handle.write(raw)
    # The token grants access to the mailbox; keep it owner-readable only
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


# --------------------------------------------------------------------------
# SSM Parameter Store backend
# --------------------------------------------------------------------------

def _ssm_client():
    import boto3
    return boto3.client('ssm', region_name=AWS_REGION)


def _read_ssm() -> Optional[str]:
    client = _ssm_client()
    try:
        response = client.get_parameter(Name=SSM_TOKEN_PARAMETER, WithDecryption=True)
        return response['Parameter']['Value']
    except client.exceptions.ParameterNotFound:
        return None


def _write_ssm(raw: str) -> None:
    client = _ssm_client()
    client.put_parameter(
        Name=SSM_TOKEN_PARAMETER,
        Value=raw,
        Type='SecureString',
        Overwrite=True,
    )


# --------------------------------------------------------------------------
# Public interface
# --------------------------------------------------------------------------

def load_credentials() -> Optional[Credentials]:
    """Read the stored token, or None if there isn't one yet."""
    backend = TOKEN_STORE.lower()

    if backend == 'file':
        raw = _read_file()
    elif backend == 'ssm':
        raw = _read_ssm()
    else:
        raise TokenStoreError(f"Unknown TOKEN_STORE '{TOKEN_STORE}'. Use 'file' or 'ssm'.")

    if not raw:
        return None

    return Credentials.from_authorized_user_info(json.loads(raw), SCOPES)


def save_credentials(creds: Credentials) -> None:
    """Persist the token, so a refreshed one survives to the next run."""
    backend = TOKEN_STORE.lower()
    raw = creds.to_json()

    if backend == 'file':
        _write_file(raw)
    elif backend == 'ssm':
        _write_ssm(raw)
    else:
        raise TokenStoreError(f"Unknown TOKEN_STORE '{TOKEN_STORE}'. Use 'file' or 'ssm'.")

    logging.info(f"OAuth token saved to {backend} store")


def describe_store() -> str:
    """Human-readable location of the token, for logs and error messages."""
    if TOKEN_STORE.lower() == 'ssm':
        return f"SSM parameter {SSM_TOKEN_PARAMETER} ({AWS_REGION})"
    return f"file {TOKEN_FILE}"


def token_exists() -> bool:
    """Whether a token is already stored, without parsing it."""
    try:
        if TOKEN_STORE.lower() == 'ssm':
            return _read_ssm() is not None
        return _read_file() is not None
    except Exception as exc:
        logging.warning(f"Could not check the token store: {exc}")
        return False
