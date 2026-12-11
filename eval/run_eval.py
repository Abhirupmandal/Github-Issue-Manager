#!/usr/bin/env python
"""Report label precision and recall against the hand-labeled issues.

Run from the repository root:

    export GEMINI_API_KEY=...
    python eval/run_eval.py
    python eval/run_eval.py --update-readme

The script uses the same prompt as the app, so the result describes the
labels the app would suggest.
"""
import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from eval.metrics import LABELS, compute_metrics, normalize_label  # noqa: E402
from backend.services.issue_analysis import (  # noqa: E402
    build_analysis_prompt,
    parse_analysis,
)

DATASET = ROOT / 'eval' / 'issues.jsonl'
README = ROOT / 'README.md'
START_MARKER = '<!-- EVAL:START -->'
END_MARKER = '<!-- EVAL:END -->'


def load_issues():
    issues = []
    with DATASET.open(encoding='utf-8') as handle:
        for number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            issue = json.loads(line)
            issues.append(issue)
    return issues


def format_value(value):
    return '-' if value is None else f'{value:.2f}'


def format_table(metrics, model, as_of):
    lines = [
        f'Measured on {as_of} with `{model}` on {metrics["count"]} hand-labeled issues.',
        '',
        '| Label | Support | Precision | Recall |',
        '|---|---|---|---|',
    ]
    for label in LABELS:
        row = metrics['per_label'][label]
        lines.append(
            f'| {label} | {row["support"]} | '
            f'{format_value(row["precision"])} | {format_value(row["recall"])} |'
        )
    lines.append(
        f'| **Micro average** | {metrics["count"]} | '
        f'{format_value(metrics["micro_precision"])} | '
        f'{format_value(metrics["micro_recall"])} |'
    )
    lines.append(
        f'| **Macro average** | | {format_value(metrics["macro_precision"])} | '
        f'{format_value(metrics["macro_recall"])} |'
    )
    lines.append('')
    lines.append(f'Accuracy: {format_value(metrics["accuracy"])}.')
    return '\n'.join(lines)


def update_readme(table):
    text = README.read_text(encoding='utf-8')
    if START_MARKER not in text or END_MARKER not in text:
        raise SystemExit('README.md has no EVAL markers to fill.')
    before, rest = text.split(START_MARKER, 1)
    _, after = rest.split(END_MARKER, 1)
    README.write_text(
        f'{before}{START_MARKER}\n{table}\n{END_MARKER}{after}',
        encoding='utf-8'
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, help='Only score the first N issues.')
    parser.add_argument('--update-readme', action='store_true',
                        help='Write the result table into README.md.')
    args = parser.parse_args()

    load_dotenv(ROOT / '.env')
    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key:
        raise SystemExit(
            'GEMINI_API_KEY is not set. Put it in .env or the environment, '
            'then run this script again.'
        )
    model = os.environ.get('GEMINI_MODEL', 'gemini-flash-lite-latest')

    from google import genai

    client = genai.Client(api_key=api_key)
    issues = load_issues()
    if args.limit:
        issues = issues[:args.limit]

    cache_path = ROOT / 'eval' / 'results_cache.json'
    cache = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            cache = {}

    expected = []
    predicted = []
    failures = []
    for issue in issues:
        issue_id = issue['id']
        if issue_id in cache:
            answer = {'label': cache[issue_id]}
        else:
            answer = None
            # Stay under the free-tier rate limit of 15 requests per minute.
            time.sleep(4.5)
            for attempt in range(1, 6):
                try:
                    response = client.models.generate_content(
                        model=model,
                        contents=build_analysis_prompt(issue['title'], issue['body'])
                    )
                    answer = parse_analysis(response.text)
                    break
                except Exception as error:  # noqa: BLE001 - report every failure
                    message = str(error)
                    if '429' in message or 'RESOURCE_EXHAUSTED' in message or '503' in message or 'UNAVAILABLE' in message:
                        delay = 20
                        for token in message.split():
                            if token.endswith('s.') or token.endswith('s,'):
                                try:
                                    delay = max(delay, int(float(token.rstrip('s.,'))))
                                except ValueError:
                                    pass
                        if attempt < 5:
                            time.sleep(delay)
                            continue
                    failures.append(f'{issue["id"]}: {error}')
                    break

        if answer is None:
            continue
        label = normalize_label(answer.get('label'))
        cache[issue_id] = label
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding='utf-8')
        expected.append(issue['label'])
        predicted.append(label)

    if failures:
        print('The model call failed for these issues:', file=sys.stderr)
        for failure in failures:
            print('  ' + failure, file=sys.stderr)
        raise SystemExit(1)
    if not expected:
        raise SystemExit('No issues were scored.')

    metrics = compute_metrics(expected, predicted)
    table = format_table(metrics, model, date.today().isoformat())
    print(table)

    if metrics['unmapped']:
        print(f'\nUnmapped labels: {metrics["unmapped"]}.')
    if metrics['wrong_predictions']:
        print('\nWrong predictions:')
        for item in metrics['wrong_predictions'][:20]:
            print(f'  expected {item["expected"]}, got {item["predicted"]}')

    if args.update_readme:
        update_readme(table)
        print('\nREADME.md updated.')


if __name__ == '__main__':
    main()
