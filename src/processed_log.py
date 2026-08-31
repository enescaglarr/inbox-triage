"""Remember which threads have already been handled.

Without this, re-running a window does the work twice: a second identical draft
lands in the Drafts folder and the label is re-applied. That is easy to trigger
by accident — a retried Lambda invocation, a manual run after a scheduled one,
or simply clicking Run twice in the simulator.

The log records a thread id together with the category it was given, so a
thread whose classification *changed* is still re-labelled; only genuinely
repeated work is skipped.

Storage mirrors the token store: a JSON file locally, SSM Parameter Store on
Lambda, where the filesystem does not survive between invocations.
"""

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from .config import (
    PROCESSED_LOG_FILE, PROCESSED_LOG_PARAMETER, PROCESSED_LOG_RETENTION_DAYS,
    TOKEN_STORE, AWS_REGION,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

def _read_file() -> str:
    if os.path.exists(PROCESSED_LOG_FILE):
        with open(PROCESSED_LOG_FILE, 'r', encoding='utf-8') as handle:
            return handle.read()
    return ''


def _write_file(raw: str) -> None:
    with open(PROCESSED_LOG_FILE, 'w', encoding='utf-8') as handle:
        handle.write(raw)


def _ssm_client():
    import boto3
    return boto3.client('ssm', region_name=AWS_REGION)


def _read_ssm() -> str:
    client = _ssm_client()
    try:
        return client.get_parameter(Name=PROCESSED_LOG_PARAMETER)['Parameter']['Value']
    except client.exceptions.ParameterNotFound:
        return ''


def _write_ssm(raw: str) -> None:
    _ssm_client().put_parameter(
        Name=PROCESSED_LOG_PARAMETER, Value=raw, Type='String', Overwrite=True
    )


def _read() -> str:
    return _read_ssm() if TOKEN_STORE.lower() == 'ssm' else _read_file()


def _write(raw: str) -> None:
    if TOKEN_STORE.lower() == 'ssm':
        _write_ssm(raw)
    else:
        _write_file(raw)


# --------------------------------------------------------------------------
# Public interface
# --------------------------------------------------------------------------

def load() -> Dict[str, Dict]:
    """Read the log, dropping entries older than the retention window.

    Failing to read it must not stop a run — the worst case of an empty log is
    a duplicate draft, which is far better than skipping the day's email.
    """
    try:
        raw = _read()
    except Exception as exc:
        logging.warning(f"Could not read the processed-thread log: {exc}")
        return {}

    if not raw:
        return {}

    try:
        entries = json.loads(raw)
    except json.JSONDecodeError:
        logging.warning("Processed-thread log is not valid JSON; starting fresh")
        return {}

    cutoff = _now() - timedelta(days=PROCESSED_LOG_RETENTION_DAYS)
    kept = {}
    for thread_id, entry in entries.items():
        try:
            if datetime.fromisoformat(entry['at']) >= cutoff:
                kept[thread_id] = entry
        except (KeyError, ValueError):
            continue  # malformed entry, let it expire
    return kept


def save(entries: Dict[str, Dict]) -> None:
    """Persist the log. A write failure is logged, never fatal."""
    try:
        _write(json.dumps(entries, indent=2, default=str))
    except Exception as exc:
        logging.warning(f"Could not write the processed-thread log: {exc}")


def already_done(entries: Dict[str, Dict], thread_id: str, category: str) -> bool:
    """True when this thread was already handled with this same category.

    A thread whose classification changed is not 'already done' — the new
    category still needs applying.
    """
    entry = entries.get(thread_id)
    return bool(entry) and entry.get('category') == category


def record(entries: Dict[str, Dict], thread_id: str, category: str,
           drafted: bool = False) -> None:
    """Note that this thread has been handled."""
    entries[thread_id] = {
        'category': category,
        'drafted': drafted,
        'at': _now().isoformat(),
    }
