#!/usr/bin/env python3
"""Put realistic test emails into your own mailbox, then take them out again.

Uses the Gmail API's messages.insert, which appends straight to your mailbox
like IMAP APPEND — nothing is sent to anyone, no second account is needed, and
no real correspondent is involved. Every seeded message gets an
`organizer-test` label and its id is recorded locally, so cleanup removes
exactly what was added and nothing else.

The messages are dated inside the run window you pick, so the slot you select
in the simulator actually finds them.

Usage:
    python scripts/seed_test_emails.py --slot morning     # insert
    python scripts/seed_test_emails.py --list             # what is seeded
    python scripts/seed_test_emails.py --cleanup          # move them to Trash
"""

import argparse
import base64
import json
import os
import sys
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.utils import format_datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import config  # noqa: E402  (loads .env)
from src.utils import authenticate_gmail, determine_time_range, TIME_SLOTS  # noqa: E402

TEST_LABEL = 'organizer-test'
RECORD_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           '.seeded_test_emails.json')

# Each entry exercises a specific documented behaviour of the classifier.
# `expect` is what the pipeline should decide; `why` says what it is testing.
TEST_EMAILS = [
    {
        'expect': 'urgent',
        'why': 'a live deadline in the near future',
        'from': 'Legal Team <legal@northwind-partners.com>',
        'subject': 'Contract renewal - signature needed by Friday',
        'body': (
            "Hi,\n\n"
            "The renewal for our service agreement is attached. We need your signature "
            "back by Friday 17:00 at the latest, otherwise the current terms lapse and "
            "we have to re-open negotiation.\n\n"
            "Let me know if anything needs changing before you sign.\n\n"
            "Best regards,\nMaria Feldt\nLegal Team"
        ),
    },
    {
        'expect': 'urgent',
        'why': 'a production incident needing action now',
        'from': 'Monitoring <alerts@status.internal>',
        'subject': '[P1] Payment service error rate at 34%',
        'body': (
            "ALERT: payment-api error rate crossed the P1 threshold 12 minutes ago.\n\n"
            "Current error rate : 34.2%\n"
            "Affected endpoint  : POST /v1/charges\n"
            "Started            : 02:14\n"
            "On-call            : unacknowledged\n\n"
            "Customer checkouts are failing. Someone needs to acknowledge this."
        ),
    },
    {
        'expect': 'important',
        'why': 'a colleague expecting a considered reply, but no hard deadline',
        'from': 'Deniz Aktas <deniz@northwind-partners.com>',
        'subject': 'Q4 roadmap - your take on the data migration item?',
        'body': (
            "Hey,\n\n"
            "I've drafted the Q4 roadmap and there's one item I'm unsure about: whether "
            "the data migration belongs in Q4 or should slip to Q1. You know that codebase "
            "better than I do.\n\n"
            "What's your read? No rush, but I'd like to lock the roadmap next week.\n\n"
            "Thanks,\nDeniz"
        ),
    },
    {
        'expect': 'important',
        'why': 'a system report that shows failures (the special rule for logs)',
        'from': 'CI <ci@builds.internal>',
        'subject': 'Nightly build report - 3 failures',
        'body': (
            "Nightly build completed with failures.\n\n"
            "Passed  : 412\n"
            "Failed  : 3\n"
            "  - test_invoice_rounding (assertion error)\n"
            "  - test_webhook_retry (timeout after 30s)\n"
            "  - test_locale_tr (unexpected date format)\n\n"
            "Full log: https://builds.internal/run/8821"
        ),
    },
    {
        'expect': 'skip',
        'why': 'a system report showing normal operation - nothing to do',
        'from': 'Backup <backup@storage.internal>',
        'subject': 'Nightly backup completed successfully',
        'body': (
            "Backup completed with no errors.\n\n"
            "Volumes  : 4/4\n"
            "Size     : 214 GB\n"
            "Duration : 41 minutes\n"
            "Errors   : 0\n\n"
            "No action required."
        ),
    },
    {
        'expect': 'promotions',
        'why': 'marketing bulk mail',
        'from': 'Kitapyurdu <kampanya@e.kitapyurdu.com>',
        'subject': 'Son 48 saat: tum yabanci dil kitaplarinda %50 indirim',
        'body': (
            "Bu haftaya ozel!\n\n"
            "Tum yabanci dil kitaplarinda %50 indirim firsatini kacirmayin. "
            "Kampanya Pazar gunu sona eriyor.\n\n"
            "Hemen incele: https://example.com/kampanya\n\n"
            "Listeden cikmak icin tiklayin."
        ),
    },
    {
        'expect': 'important (not urgent - the date already passed)',
        'why': 'tests that a past deadline is downgraded rather than staying urgent',
        'from': 'Ayse Yilmaz <ayse@northwind-partners.com>',
        'subject': 'Reminder: quarterly review meeting yesterday 10:00',
        'body': (
            "Just a reminder that the quarterly review was scheduled for yesterday "
            "at 10:00 in Room B.\n\n"
            "If you couldn't make it, the notes are in the shared drive and I can walk "
            "you through them whenever suits.\n\n"
            "Ayse"
        ),
    },
]


def get_or_create_label(service) -> str:
    """Return the id of the test label, creating it if needed."""
    existing = service.users().labels().list(userId='me').execute().get('labels', [])
    for label in existing:
        if label['name'].lower() == TEST_LABEL:
            return label['id']

    body = {
        'name': TEST_LABEL,
        'labelListVisibility': 'labelShow',
        'messageListVisibility': 'show',
        # Gmail only accepts colours from its own fixed palette; this purple is
        # on it, and is distinct from the urgent/important/promotions colours.
        'color': {'backgroundColor': '#a479e2', 'textColor': '#ffffff'},
    }

    try:
        created = service.users().labels().create(userId='me', body=body).execute()
    except Exception as exc:
        if 'color' not in str(exc).lower():
            raise
        # A colour rejection must not block seeding - make the label plain
        print(f"Label colour rejected by Gmail, creating '{TEST_LABEL}' without one")
        body.pop('color')
        created = service.users().labels().create(userId='me', body=body).execute()

    print(f"Created label '{TEST_LABEL}'")
    return created['id']


def build_raw(spec: dict, when: datetime, to_address: str) -> str:
    """Build a base64url-encoded RFC 2822 message."""
    message = MIMEText(spec['body'], 'plain', 'utf-8')
    message['To'] = to_address
    message['From'] = spec['from']
    message['Subject'] = spec['subject']
    message['Date'] = format_datetime(when)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


def load_record() -> list:
    if os.path.exists(RECORD_FILE):
        with open(RECORD_FILE, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    return []


def save_record(entries: list) -> None:
    with open(RECORD_FILE, 'w', encoding='utf-8') as handle:
        json.dump(entries, handle, indent=2)


def seed(slot: str) -> None:
    service = authenticate_gmail()
    profile = service.users().getProfile(userId='me').execute()
    to_address = profile['emailAddress']

    start_iso, end_iso = determine_time_range(slot)
    start = datetime.fromisoformat(start_iso)
    end = datetime.fromisoformat(end_iso)
    now = datetime.now(start.tzinfo)

    # Spread the messages across the window, but never date one in the future
    latest = min(end, now) - timedelta(minutes=2)
    span = latest - start
    if span.total_seconds() <= 0:
        raise SystemExit(
            f"The '{slot}' window ({start:%d %b %H:%M} - {end:%d %b %H:%M}) hasn't "
            f"started yet. Pick a slot whose window is already underway."
        )
    step = span / (len(TEST_EMAILS) + 1)

    label_id = get_or_create_label(service)
    record = load_record()

    print(f"\nSeeding {len(TEST_EMAILS)} messages into the '{slot}' window")
    print(f"  {start:%d %b %H:%M} -> {end:%d %b %H:%M}  (recipient: {to_address})\n")

    for index, spec in enumerate(TEST_EMAILS, start=1):
        when = start + step * index
        inserted = service.users().messages().insert(
            userId='me',
            internalDateSource='dateHeader',   # the Date header sets the timestamp
            body={
                'raw': build_raw(spec, when, to_address),
                'labelIds': ['INBOX', 'UNREAD', label_id],
            },
        ).execute()

        record.append({
            'id': inserted['id'],
            'threadId': inserted['threadId'],
            'subject': spec['subject'],
            'expect': spec['expect'],
            'seeded_at': datetime.now().isoformat(),
        })
        print(f"  {index}. [{spec['expect']:<12}] {when:%d %b %H:%M}  {spec['subject'][:52]}")
        print(f"     {spec['why']}")

    save_record(record)
    print(f"\nDone. {len(TEST_EMAILS)} messages inserted (nothing was sent to anyone).")
    print(f"Ids recorded in {os.path.basename(RECORD_FILE)}\n")
    print("Now run the simulator and pick the same slot:")
    print("    python web_app.py     ->  http://127.0.0.1:8000\n")
    print("When you're done:")
    print("    python scripts/seed_test_emails.py --cleanup")


def show() -> None:
    record = load_record()
    if not record:
        print("Nothing seeded. Run with --slot morning|afternoon|evening to insert.")
        return
    print(f"{len(record)} seeded message(s):\n")
    for entry in record:
        print(f"  [{entry['expect']:<12}] {entry['subject'][:60]}")
        print(f"     id={entry['id']}  seeded {entry['seeded_at'][:16]}")


def cleanup() -> None:
    record = load_record()
    if not record:
        print("Nothing recorded to clean up.")
        return

    service = authenticate_gmail()

    # The pipeline may have written draft replies onto these threads. A draft
    # is a separate object, so trashing the message would leave it behind.
    seeded_threads = {entry['threadId'] for entry in record}
    drafts_removed = 0
    try:
        drafts = service.users().drafts().list(userId='me', maxResults=500).execute().get('drafts', [])
        for draft in drafts:
            if draft.get('message', {}).get('threadId') in seeded_threads:
                service.users().drafts().delete(userId='me', id=draft['id']).execute()
                drafts_removed += 1
    except Exception as exc:
        print(f"Could not check drafts: {exc}\n")

    if drafts_removed:
        print(f"Deleted {drafts_removed} draft repl{'y' if drafts_removed == 1 else 'ies'} "
              f"the pipeline wrote for these threads.\n")

    print(f"Moving {len(record)} seeded message(s) to Trash...\n")

    remaining = []
    for entry in record:
        try:
            service.users().messages().trash(userId='me', id=entry['id']).execute()
            print(f"  trashed: {entry['subject'][:60]}")
        except Exception as exc:
            if 'notFound' in str(exc) or '404' in str(exc):
                print(f"  gone already: {entry['subject'][:60]}")
            else:
                print(f"  FAILED: {entry['subject'][:60]} ({exc})")
                remaining.append(entry)

    save_record(remaining)

    if remaining:
        print(f"\n{len(remaining)} message(s) could not be trashed; they stay recorded.")
    else:
        print("\nAll seeded messages are in Trash (recoverable for 30 days).")
        print(f"The '{TEST_LABEL}' label and the Urgent/Important/Promotions labels are")
        print("left in place - delete them from Gmail yourself if you don't want them.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--slot', choices=TIME_SLOTS, help="Insert test emails into this run window")
    group.add_argument('--list', action='store_true', dest='show', help="Show what is currently seeded")
    group.add_argument('--cleanup', action='store_true', help="Move every seeded message to Trash")
    args = parser.parse_args()

    if args.show:
        show()
    elif args.cleanup:
        cleanup()
    else:
        seed(args.slot)


if __name__ == '__main__':
    main()
