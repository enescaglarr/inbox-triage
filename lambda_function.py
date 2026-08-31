"""AWS Lambda entry point.

EventBridge invokes this three times a day. It runs one slot of the pipeline
directly inside Lambda — no EC2 involved — and reports the outcome over SNS.

The slot is normally derived from the current time, exactly as the local runs
do. An EventBridge target can override it by passing {"slot": "morning"} as the
event payload, which is also how you replay a specific run from the console.

Environment (set these on the Lambda function, not in a .env file):
    TOKEN_STORE=ssm          the container filesystem is wiped between runs
    STATUS_DIR=/tmp          the only writable path in Lambda
    LLM_PROVIDER, GROQ_API_KEY / GEMINI_API_KEY, TIMEZONE, SNS_TOPIC_ARN
"""

import logging
import os
from typing import Dict

# Lambda pre-configures the root logger; make sure our level is what we want
logging.getLogger().setLevel(logging.INFO)

# Defaults that are always right inside Lambda, applied before config is read
os.environ.setdefault('TOKEN_STORE', 'ssm')
os.environ.setdefault('STATUS_DIR', '/tmp')

from src import config  # noqa: E402  (must follow the env defaults above)

# A file-backed token store cannot work here: the container filesystem is wiped
# between invocations, so a refreshed token would be lost and every run would
# fail on an expired one. This is reachable if a stray .env got packaged.
if config.TOKEN_STORE.lower() == 'file':
    logging.warning(
        "TOKEN_STORE is 'file', which cannot persist across Lambda invocations. "
        "Set TOKEN_STORE=ssm on the function (or remove the .env from the package)."
    )

from src.config import ENABLE_S3_ARCHIVE, SNS_TOPIC_ARN
from src.utils import TIME_SLOTS
from src.workflow import process_email_workflow_by_time
from src.cloud_storage import save_summary_to_s3, send_sns_notification


def format_summary(results: Dict) -> str:
    """Render the executive summary as plain text for the log and SNS."""

    summary = results.get('summary', {})
    categories = summary.get('categories', {})
    exec_summary = results.get('executive_summary', {})
    overview = exec_summary.get('overview', {})

    lines = []
    lines.append(f"Window           : {results.get('start_datetime', '?')} "
                 f"-> {results.get('end_datetime', '?')}")
    lines.append(f"Emails processed : {summary.get('total_emails', 0)} "
                 f"in {summary.get('total_threads', 0)} thread(s)")
    lines.append(f"Urgent           : {categories.get('urgent', 0)}")
    lines.append(f"Important        : {categories.get('important', 0)}")
    lines.append(f"Promotions       : {categories.get('promotions', 0)}")
    lines.append(f"Skipped          : {summary.get('skipped', 0)}")
    lines.append(f"Drafts written   : {summary.get('responses_drafted', 0)}")

    if overview.get('key_themes'):
        lines.append("")
        lines.append("Key themes:")
        lines.append(f"  {overview['key_themes']}")

    for title, key in (("Urgent", 'urgent_items'), ("Important", 'important_items')):
        items = exec_summary.get(key, [])
        if not items:
            continue
        lines.append("")
        lines.append(f"{title}:")
        for item in items[:10]:
            deadline = f" (deadline: {item['deadline']})" if item.get('deadline') else ""
            lines.append(f"  - {item.get('sender', 'Unknown')}: "
                         f"{item.get('context', '')} -> {item.get('action', '')}{deadline}")

    errors = summary.get('errors', [])
    if errors:
        lines.append("")
        lines.append(f"{len(errors)} thread(s) failed to process.")

    return "\n".join(lines)


def lambda_handler(event, context):
    """Run one slot of the pipeline. Invoked by EventBridge."""

    event = event or {}
    slot = event.get('slot')  # None means "derive it from the current time"

    if slot is not None and slot not in TIME_SLOTS:
        message = f"Unknown slot '{slot}'. Use one of: {', '.join(TIME_SLOTS)}"
        logging.error(message)
        return {'statusCode': 400, 'error': message}

    logging.info(f"Starting run (slot={slot or 'auto'}, provider={config.LLM_PROVIDER})")

    try:
        # allow_interactive=False: there is no browser here, so a missing token
        # must fail loudly rather than block until the function times out.
        results = process_email_workflow_by_time(
            slot=slot,
            allow_interactive=False,
        )

        report = format_summary(results)
        logging.info("Run summary:\n%s", report)

        time_period = results.get('time_period', 'unknown')

        if ENABLE_S3_ARCHIVE:
            if not save_summary_to_s3(results, time_period):
                logging.warning("S3 archive failed; continuing")

        if SNS_TOPIC_ARN:
            send_sns_notification(
                f"{results.get('slot', 'scheduled')} run completed",
                report,
                success=True,
            )

        summary = results.get('summary', {})
        return {
            'statusCode': 200,
            'slot': results.get('slot'),
            'threads': summary.get('total_threads', 0),
            'emails': summary.get('total_emails', 0),
            'categories': summary.get('categories', {}),
            'skipped': summary.get('skipped', 0),
            'drafts': summary.get('responses_drafted', 0),
            'errors': len(summary.get('errors', [])),
        }

    except Exception as exc:
        logging.exception("Run failed")

        if SNS_TOPIC_ARN:
            send_sns_notification(
                "Run failed",
                f"The scheduled Gmail run failed.\n\nError: {exc}\n\n"
                f"Check the CloudWatch logs for the full traceback.",
                success=False,
            )

        # Re-raise so Lambda records the invocation as an error and the
        # EventBridge/Lambda failure metrics actually reflect reality.
        raise
