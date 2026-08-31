#!/usr/bin/env python3
"""Record one real run and freeze it as the demo fixture.

The simulator's demo mode replays this file, so anyone can click through the
whole pipeline without a Gmail account, an OAuth client or an API key. The
data is genuine — real model output over the benchmark corpus — not invented.

Regenerate it after changing the prompt or the default model:

    python scripts/make_demo_fixture.py
    python scripts/make_demo_fixture.py --provider groq
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import config  # noqa: E402  (loads .env)
from src.llm_providers import set_provider  # noqa: E402
from src.utils import (  # noqa: E402
    classify_thread_with_llm, draft_response_with_llm, determine_time_range,
)
from src.utils import generate_daily_summary  # noqa: E402

from benchmark_corpus import CORPUS  # noqa: E402

FIXTURE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'demo', 'demo_run.json'
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', default=config.LLM_PROVIDER,
                        help="Provider to record with (default: whatever .env selects)")
    parser.add_argument('--slot', default='morning', help="Run slot to record")
    args = parser.parse_args()

    set_provider(args.provider)
    model = config.GROQ_MODEL if args.provider == 'groq' else config.GEMINI_MODEL
    print(f"Recording a {args.slot} run with {args.provider} ({model})\n")

    start_iso, end_iso = determine_time_range(args.slot)
    start = datetime.fromisoformat(start_iso)

    status = {
        'slot': args.slot,
        'start_datetime': start_iso,
        'end_datetime': end_iso,
        'processed_threads': {},
        'summary': {
            'total_threads': 0, 'total_emails': 0,
            'categories': {'urgent': 0, 'important': 0, 'promotions': 0},
            'responses_drafted': 0, 'skipped': 0,
            'classification_failures': 0, 'errors': [],
        },
    }

    events = []
    step = (datetime.fromisoformat(end_iso) - start) / (len(CORPUS) + 1)

    for index, case in enumerate(CORPUS, start=1):
        received = start + step * index
        thread = {
            'subject': case['subject'],
            'total_messages': 3 if case.get('multi') else 1,
            'participants': [case['from']],
            'messages': [{'from': case['from'], 'to': 'me', 'content': case['body']}],
        }

        events.append(('thread_start', {
            'index': index, 'total': len(CORPUS),
            'subject': case['subject'], 'messages': thread['total_messages'],
        }))

        outcome = classify_thread_with_llm(thread)
        category = outcome['label']
        print(f"  {index:2}/{len(CORPUS)} {category:<11} {case['subject'][:48]}")

        if category == 'skip':
            status['summary']['skipped'] += 1
            events.append(('thread_done', {
                'index': index, 'total': len(CORPUS), 'subject': case['subject'],
                'category': 'skip', 'priority': outcome['priority'],
                'reasoning': outcome['reasoning'], 'actions': [],
                'skipped': True, 'classification_failed': False,
            }))
            continue

        actions = ['applied_label']
        draft = ''
        if outcome['requires_response'] and 'draft_response' in outcome['tasks']:
            draft = draft_response_with_llm(thread)
            actions.append('drafted_response')
            status['summary']['responses_drafted'] += 1

        status['processed_threads'][f'demo-{case["id"]}'] = {
            'subject': case['subject'],
            'category': category,
            'priority': outcome['priority'],
            'total_messages': thread['total_messages'],
            'requires_response': outcome['requires_response'],
            'actions_taken': actions,
            'generated_content': {'draft': draft} if draft else {},
            'participants': [case['from']],
            'sender': case['from'],
            'content_summary': outcome['content_summary'],
            'classification_failed': False,
            'processed_at': received.isoformat(),
        }
        status['summary']['total_threads'] += 1
        status['summary']['total_emails'] += thread['total_messages']
        status['summary']['categories'][category] += 1

        events.append(('thread_done', {
            'index': index, 'total': len(CORPUS), 'subject': case['subject'],
            'sender': case['from'], 'category': category, 'priority': outcome['priority'],
            'reasoning': outcome['reasoning'], 'content_summary': outcome['content_summary'],
            'requires_response': outcome['requires_response'], 'draft': draft,
            'actions': actions, 'skipped': False, 'classification_failed': False,
        }))

    print("\n  generating the executive summary...")
    executive = generate_daily_summary(status)

    fixture = {
        'recorded_at': datetime.now().isoformat(),
        'provider': args.provider,
        'model': model,
        'slot': args.slot,
        'start_datetime': start_iso,
        'end_datetime': end_iso,
        'email_count': len(CORPUS),
        'events': events,
        'summary': status['summary'],
        'executive_summary': executive,
        'threads': list(status['processed_threads'].values()),
    }

    os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
    with open(FIXTURE, 'w', encoding='utf-8') as handle:
        json.dump(fixture, handle, indent=2, ensure_ascii=False)

    print(f"\nWrote {FIXTURE}")
    print(f"  {len(CORPUS)} emails, {status['summary']['total_threads']} classified, "
          f"{status['summary']['skipped']} skipped, "
          f"{status['summary']['responses_drafted']} drafts")
    print("\nTry it with:  DEMO_MODE=true python web_app.py")


if __name__ == '__main__':
    main()
