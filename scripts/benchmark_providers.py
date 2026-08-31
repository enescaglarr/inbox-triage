#!/usr/bin/env python3
"""Benchmark the classifier across providers on a fixed corpus.

Runs the real classification prompt over a corpus of emails whose correct label
is known, once per provider, and reports accuracy, per-category behaviour,
latency, rate-limit waits and where the providers disagree.

Nothing touches Gmail — this exercises the one part of the pipeline that
actually differs between providers.

Usage:
    python scripts/benchmark_providers.py                        # groq + gemini
    python scripts/benchmark_providers.py --providers gemini     # just one
    python scripts/benchmark_providers.py --limit 5              # quick run
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import config  # noqa: E402  (loads .env)
from src.llm_providers import set_provider, set_rate_limit_observer  # noqa: E402
from src.utils import classify_thread_with_llm  # noqa: E402

from benchmark_corpus import CORPUS  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'benchmark')

def build_prompts(case: dict) -> tuple:
    """Shape a corpus entry the way the pipeline shapes a real Gmail thread."""
    if case.get('multi'):
        messages = [{'from': case['from'], 'to': 'me', 'content': case['body']}]
        total = 3
    else:
        messages = [{'from': case['from'], 'to': 'me', 'content': case['body']}]
        total = 1
    return {
        'subject': case['subject'],
        'total_messages': total,
        'participants': [case['from']],
        'messages': messages,
    }


def run_provider(name: str, cases: list) -> dict:
    """Classify every case with one provider."""
    set_provider(name)

    waits = {'count': 0, 'seconds': 0.0}
    set_rate_limit_observer(
        lambda prov, wait, attempt, total: (
            waits.__setitem__('count', waits['count'] + 1),
            waits.__setitem__('seconds', waits['seconds'] + wait),
            print(f"      rate limited, waiting {wait:.0f}s", flush=True),
        )
    )

    model = config.GROQ_MODEL if name == 'groq' else config.GEMINI_MODEL
    print(f"\n=== {name.upper()} ({model}) ===")

    results = []
    started = time.time()

    for index, case in enumerate(cases, start=1):
        thread = build_prompts(case)
        call_started = time.time()
        outcome = classify_thread_with_llm(thread)
        elapsed = time.time() - call_started

        predicted = outcome['label']
        correct = predicted == case['expect']
        failed = outcome.get('failed', False)

        mark = 'FAIL' if failed else ('ok  ' if correct else 'MISS')
        print(f"  {index:2}/{len(cases)} {mark} {case['id']:<3} "
              f"expected={case['expect']:<10} got={predicted:<10} "
              f"({elapsed:4.1f}s) {case['subject'][:40]}", flush=True)

        results.append({
            'id': case['id'],
            'subject': case['subject'],
            'sender': case['from'],
            'tests': case['tests'],
            'expected': case['expect'],
            'predicted': predicted,
            'correct': correct,
            'call_failed': failed,
            'priority': outcome.get('priority'),
            'requires_response': outcome.get('requires_response'),
            'reasoning': outcome.get('reasoning', ''),
            'content_summary': outcome.get('content_summary', ''),
            'seconds': round(elapsed, 2),
        })

    set_rate_limit_observer(None)
    total_time = time.time() - started
    hits = sum(1 for r in results if r['correct'])
    failures = sum(1 for r in results if r['call_failed'])

    print(f"  -> {hits}/{len(cases)} correct, {failures} call failure(s), "
          f"{total_time:.0f}s total, {waits['count']} rate-limit wait(s)")

    return {
        'provider': name,
        'model': model,
        'results': results,
        'correct': hits,
        'total': len(cases),
        'call_failures': failures,
        'seconds': round(total_time, 1),
        'rate_limit_waits': waits['count'],
        'rate_limit_seconds': round(waits['seconds'], 1),
    }


def confusion(runs: dict, provider: str, labels: list) -> dict:
    """expected -> predicted counts for one provider."""
    table = {e: {p: 0 for p in labels} for e in labels}
    for row in runs[provider]['results']:
        if row['expected'] in table and row['predicted'] in table[row['expected']]:
            table[row['expected']][row['predicted']] += 1
    return table


def write_report(runs: dict, path_md: str, path_json: str) -> None:
    labels = ['urgent', 'important', 'promotions', 'skip']
    providers = list(runs)
    now = datetime.now().strftime('%Y-%m-%d %H:%M')

    with open(path_json, 'w', encoding='utf-8') as handle:
        json.dump(runs, handle, indent=2, ensure_ascii=False)

    lines = []
    lines.append("# Provider Benchmark — Gmail AI Organizer\n")
    lines.append(f"Run {now} · {runs[providers[0]]['total']} emails · "
                 f"identical prompt and corpus for every provider.\n")

    lines.append("## Headline\n")
    lines.append("| Provider | Model | Correct | Accuracy | Call failures | Time | Rate-limit waits |")
    lines.append("|---|---|---|---|---|---|---|")
    for name in providers:
        run = runs[name]
        pct = 100.0 * run['correct'] / run['total'] if run['total'] else 0
        lines.append(
            f"| {name} | `{run['model']}` | {run['correct']}/{run['total']} | {pct:.0f}% | "
            f"{run['call_failures']} | {run['seconds']:.0f}s | "
            f"{run['rate_limit_waits']} ({run['rate_limit_seconds']:.0f}s) |"
        )
    lines.append("")

    lines.append("## Accuracy by expected category\n")
    header = "| Category | " + " | ".join(providers) + " |"
    lines.append(header)
    lines.append("|---" * (len(providers) + 1) + "|")
    for label in labels:
        cells = []
        for name in providers:
            rows = [r for r in runs[name]['results'] if r['expected'] == label]
            hits = sum(1 for r in rows if r['correct'])
            cells.append(f"{hits}/{len(rows)}")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append("")

    lines.append("## Where they disagreed with the expected label\n")
    any_miss = False
    for name in providers:
        misses = [r for r in runs[name]['results'] if not r['correct']]
        if not misses:
            lines.append(f"**{name}** — no misses.\n")
            continue
        any_miss = True
        lines.append(f"**{name}** — {len(misses)} miss(es):\n")
        for row in misses:
            lines.append(f"- `{row['id']}` **{row['expected']} → {row['predicted']}** — "
                         f"{row['subject']}")
            lines.append(f"  - Testing: {row['tests']}")
            lines.append(f"  - Model's reasoning: {row['reasoning'][:300]}")
        lines.append("")
    if not any_miss:
        lines.append("Both providers matched every expected label.\n")

    if len(providers) == 2:
        a, b = providers
        lines.append(f"## Where {a} and {b} disagreed with each other\n")
        by_id_b = {r['id']: r for r in runs[b]['results']}
        clashes = [(r, by_id_b[r['id']]) for r in runs[a]['results']
                   if by_id_b.get(r['id']) and r['predicted'] != by_id_b[r['id']]['predicted']]
        if not clashes:
            lines.append("They agreed on every single email.\n")
        else:
            lines.append(f"| id | Subject | Expected | {a} | {b} |")
            lines.append("|---|---|---|---|---|")
            for ra, rb in clashes:
                lines.append(f"| `{ra['id']}` | {ra['subject'][:44]} | {ra['expected']} | "
                             f"{ra['predicted']} | {rb['predicted']} |")
            lines.append("")

        lines.append(f"### Reply-needed judgement\n")
        diff = [(r, by_id_b[r['id']]) for r in runs[a]['results']
                if by_id_b.get(r['id'])
                and r['requires_response'] != by_id_b[r['id']]['requires_response']]
        if not diff:
            lines.append("Identical on every email.\n")
        else:
            lines.append(f"| id | Subject | {a} | {b} |")
            lines.append("|---|---|---|---|")
            for ra, rb in diff:
                lines.append(f"| `{ra['id']}` | {ra['subject'][:44]} | "
                             f"{ra['requires_response']} | {rb['requires_response']} |")
            lines.append("")

    lines.append("## Full results\n")
    for name in providers:
        lines.append(f"### {name} — `{runs[name]['model']}`\n")
        lines.append("| id | Subject | Expected | Got | Priority | Reply? | s |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in runs[name]['results']:
            flag = '' if row['correct'] else ' ⚠️'
            lines.append(f"| `{row['id']}` | {row['subject'][:42]} | {row['expected']} | "
                         f"{row['predicted']}{flag} | {row['priority']} | "
                         f"{'yes' if row['requires_response'] else 'no'} | {row['seconds']} |")
        lines.append("")

    lines.append("## Corpus\n")
    lines.append("| id | Expected | What it probes | Subject |")
    lines.append("|---|---|---|---|")
    for case in CORPUS:
        lines.append(f"| `{case['id']}` | {case['expect']} | {case['tests']} | {case['subject'][:46]} |")
    lines.append("")

    with open(path_md, 'w', encoding='utf-8') as handle:
        handle.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--providers', default='groq,gemini',
                        help="Comma-separated providers to compare (default: groq,gemini)")
    parser.add_argument('--limit', type=int, help="Only run the first N corpus entries")
    args = parser.parse_args()

    cases = CORPUS[:args.limit] if args.limit else CORPUS
    providers = [p.strip().lower() for p in args.providers.split(',') if p.strip()]

    os.makedirs(OUT_DIR, exist_ok=True)
    print(f"Benchmarking {len(cases)} emails across: {', '.join(providers)}")

    runs = {}
    for name in providers:
        runs[name] = run_provider(name, cases)

    stamp = datetime.now().strftime('%Y%m%d-%H%M')
    path_md = os.path.join(OUT_DIR, f'report-{stamp}.md')
    path_json = os.path.join(OUT_DIR, f'results-{stamp}.json')
    write_report(runs, path_md, path_json)

    print(f"\nReport : {path_md}")
    print(f"Raw    : {path_json}")


if __name__ == '__main__':
    main()
