#!/usr/bin/env python3
"""Publish the local Gmail OAuth token to SSM Parameter Store.

Lambda cannot run the browser consent flow, so you authorize once on your own
machine (python main.py) and then push the resulting token here. Lambda reads
it from SSM on every run and writes it back whenever it refreshes.

Usage:
    python scripts/upload_token.py              # upload the local token
    python scripts/upload_token.py --check      # show what is currently stored
"""

import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import config  # noqa: E402  (loads .env)
from src.config import SSM_TOKEN_PARAMETER, AWS_REGION  # noqa: E402


def read_local_token() -> str:
    """Read the token from the local file store, whatever format it is in."""
    os.environ['TOKEN_STORE'] = 'file'
    import importlib
    from src import token_store
    importlib.reload(config)
    importlib.reload(token_store)

    creds = token_store.load_credentials()
    if creds is None:
        raise SystemExit(
            f"No local token found ({token_store.describe_store()}).\n"
            f"Run `python main.py` once to complete the browser consent flow first."
        )
    return creds.to_json()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true',
                        help="Show what is stored in SSM instead of uploading")
    args = parser.parse_args()

    import boto3
    client = boto3.client('ssm', region_name=AWS_REGION)

    if args.check:
        try:
            response = client.get_parameter(Name=SSM_TOKEN_PARAMETER, WithDecryption=True)
        except client.exceptions.ParameterNotFound:
            raise SystemExit(f"Nothing stored at {SSM_TOKEN_PARAMETER} in {AWS_REGION}.")

        stored = json.loads(response['Parameter']['Value'])
        modified = response['Parameter'].get('LastModifiedDate')
        print(f"Parameter    : {SSM_TOKEN_PARAMETER} ({AWS_REGION})")
        print(f"Version      : {response['Parameter']['Version']}")
        if isinstance(modified, datetime):
            print(f"Last modified: {modified.astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}")
        print(f"Account      : {stored.get('account') or '(not recorded)'}")
        print(f"Scopes       : {', '.join(stored.get('scopes', []))}")
        print(f"Refresh token: {'present' if stored.get('refresh_token') else 'MISSING'}")
        return

    raw = read_local_token()

    if not json.loads(raw).get('refresh_token'):
        raise SystemExit(
            "The local token has no refresh_token, so Lambda could never renew it.\n"
            "Delete token.json, revoke the app at https://myaccount.google.com/permissions, "
            "then run `python main.py` again to get a fresh consent."
        )

    client.put_parameter(
        Name=SSM_TOKEN_PARAMETER,
        Value=raw,
        Type='SecureString',
        Overwrite=True,
        Description='Gmail AI Organizer OAuth token',
    )
    print(f"Token uploaded to {SSM_TOKEN_PARAMETER} ({AWS_REGION}).")
    print("Lambda will read it from there and write back any refresh.")


if __name__ == '__main__':
    main()
