"""Render a finished run as plain text.

Used by both entry points — the local runner prints it, the Lambda handler logs
it and sends it over SNS — so the two cannot drift apart.
"""

from typing import Dict


def format_summary(results: Dict, include_window: bool = False) -> str:
    """Render the executive summary as plain text.

    Args:
        results: The status dict returned by the workflow.
        include_window: Prefix with the time range that was processed. Useful
            in CloudWatch, where the log line is the only context you get;
            noise on a terminal you just typed the command into.
    """
    summary = results.get('summary', {})
    categories = summary.get('categories', {})
    exec_summary = results.get('executive_summary', {})
    overview = exec_summary.get('overview', {})

    lines = []

    if include_window:
        lines.append(f"Window           : {results.get('start_datetime', '?')} "
                     f"-> {results.get('end_datetime', '?')}")

    lines.append(f"Emails processed : {summary.get('total_emails', 0)} "
                 f"in {summary.get('total_threads', 0)} thread(s)")
    lines.append(f"Urgent           : {categories.get('urgent', 0)}")
    lines.append(f"Important        : {categories.get('important', 0)}")
    lines.append(f"Promotions       : {categories.get('promotions', 0)}")
    lines.append(f"Skipped          : {summary.get('skipped', 0)}")
    lines.append(f"Drafts written   : {summary.get('responses_drafted', 0)}")

    if summary.get('already_processed'):
        lines.append(f"Already handled  : {summary['already_processed']} "
                     f"(skipped, seen on an earlier run)")

    if summary.get('classification_failures'):
        lines.append(f"Classification failed on {summary['classification_failures']} "
                     f"thread(s); those defaulted to Important")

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
