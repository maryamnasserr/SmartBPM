"""Score the filled BLIND rubric sheet (Block 6). Nothing is sent anywhere.

    .\\.venv\\Scripts\\python.exe scripts/score_rubric.py --check   # sheet and key consistent? prints NO arm information
    .\\.venv\\Scripts\\python.exe scripts/score_rubric.py           # unblinds and writes the results report + CSV

Scores are integers 1-5 for each of the 8 items; higher is always better (for unsupported_claims, 5 means none).
A missing or out-of-range score is a clear error naming the row and the item; nothing is written then.
Only valid PRIMARY proposals of one prompt version (default: current) are on the sheet; the pass rate comes from all
primary attempts of that version.
"""
import argparse
import csv
from datetime import date
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build_rubric import (BLIND_COLUMNS, CONTENT, KEY_COLUMNS, KEY_WARNING, MANIFEST, OUT_DIR, RUBRIC,  # noqa: E402
                          content_hash, current_version)

ARMS = ('groq_only', 'groq_rag')
MIN_PAIRS_FOR_TEST = 6  # two-sided exact Wilcoxon cannot reach p < 0.05 with fewer than 6 pairs


class RubricError(ValueError):
    pass


def read_blind(path):
    with open(path, encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        missing_columns = [c for c in BLIND_COLUMNS if c not in (reader.fieldnames or [])]
        if missing_columns:
            raise RubricError(f'{path}: missing columns {missing_columns}')
        return list(reader)


def read_key(path):
    with open(path, encoding='utf-8', newline='') as handle:
        lines = handle.read().splitlines()
    if not lines or lines[0].strip() != KEY_WARNING:
        raise RubricError(f'{path}: first line must be "{KEY_WARNING}"')
    rows = list(csv.DictReader([l for l in lines[1:] if not l.startswith('#')]))
    if not rows or [c for c in KEY_COLUMNS if c not in rows[0]]:
        raise RubricError(f'{path}: key columns missing')
    return rows


def manifest_primaries(manifest_path=MANIFEST, prompt_version=None):
    version = prompt_version or current_version()
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    return [a for a in manifest['primary_comparison'] if a['role'] == 'primary' and a['prompt_version'] == version]


def check(blind, key, primaries):
    """Consistency without unblinding: same IDs, unaltered content, rows = valid v2.2 primaries."""
    problems = []
    blind_ids, key_ids = [r['anon_id'] for r in blind], [r['anon_id'] for r in key]
    if len(set(blind_ids)) != len(blind_ids):
        problems.append('duplicate anon_id in the blind sheet')
    if set(blind_ids) != set(key_ids):
        problems.append('blind sheet and key list different anon_ids')
    valid = {a['request_key'] for a in primaries if a['status'] == 'valid_stored'}
    if {r['request_key'] for r in key} != valid or len(key) != len(valid):
        problems.append('key rows are not exactly the valid primary attempts of this prompt version')
    hashes = {r['anon_id']: r['content_sha256'] for r in key}
    altered = [r['anon_id'] for r in blind if r['anon_id'] in hashes and content_hash(r) != hashes[r['anon_id']]]
    if altered:
        problems.append(f'proposal content changed in rows {altered} (only score and comment columns may be edited)')
    if problems:
        raise RubricError('; '.join(problems))
    filled = sum(all((r.get(i) or '').strip() for i in RUBRIC) for r in blind)
    return {'rows': len(blind), 'fully_scored_rows': filled}


def scores_of(blind):
    """{anon_id: {item: int}}; every cell must be an integer 1-5."""
    errors, result = [], {}
    for row in blind:
        values = {}
        for item in RUBRIC:
            raw = (row.get(item) or '').strip()
            if not raw:
                errors.append(f"{row['anon_id']}: {item} is missing")
                continue
            try:
                value = int(raw)
            except ValueError:
                errors.append(f"{row['anon_id']}: {item} = {raw!r} is not a whole number")
                continue
            if not 1 <= value <= 5:
                errors.append(f"{row['anon_id']}: {item} = {value} is outside 1-5")
            values[item] = value
        result[row['anon_id']] = values
    if errors:
        raise RubricError('Rubric sheet incomplete or invalid - nothing was written:\n  ' + '\n  '.join(errors))
    return result


def summarise(blind, key, primaries):
    check(blind, key, primaries)
    scores = scores_of(blind)
    arm_of = {r['anon_id']: r['arm'] for r in key}
    selection_of = {r['anon_id']: r['selection_id'] for r in key}
    overall = {anon: statistics.mean(values.values()) for anon, values in scores.items()}
    per_arm = {}
    for arm in ARMS:
        ids = [a for a in scores if arm_of[a] == arm]
        items = {item: {'mean': statistics.mean(scores[a][item] for a in ids) if ids else None,
                        'median': statistics.median(scores[a][item] for a in ids) if ids else None} for item in RUBRIC}
        attempts = [p for p in primaries if p['arm'] == arm]
        per_arm[arm] = {'n_scored': len(ids), 'items': items,
                        'overall_mean': statistics.mean(overall[a] for a in ids) if ids else None,
                        'overall_median': statistics.median(overall[a] for a in ids) if ids else None,
                        'valid': sum(p['status'] == 'valid_stored' for p in attempts), 'attempts': len(attempts)}
    by_selection = {}
    for anon in scores:
        by_selection.setdefault(selection_of[anon], {})[arm_of[anon]] = anon
    pairs = [(s, overall[v['groq_only']], overall[v['groq_rag']]) for s, v in sorted(by_selection.items())
             if set(v) == set(ARMS)]
    if len(pairs) >= MIN_PAIRS_FOR_TEST:
        from scipy.stats import wilcoxon
        differences = [rag - only for _, only, rag in pairs]
        test = wilcoxon(differences, alternative='two-sided', zero_method='wilcox')
        test_result = {'test': 'Wilcoxon signed-rank (two-sided)', 'n_pairs': len(pairs),
                       'statistic': float(test.statistic), 'p_value': float(test.pvalue)}
    else:
        test_result = {'test': None, 'n_pairs': len(pairs),
                       'note': f'n too small for a test ({len(pairs)} pairs; at least {MIN_PAIRS_FOR_TEST} are needed '
                               'for a two-sided Wilcoxon signed-rank test to be able to reach p < 0.05)'}
    return {'per_arm': per_arm, 'pairs': [{'selection_id': s, 'groq_only': o, 'groq_rag': r, 'difference_rag_minus_only': r - o}
                                         for s, o, r in pairs],
            'paired_test': test_result, 'per_proposal': {a: {'arm': arm_of[a], 'selection_id': selection_of[a],
                                                             'overall': overall[a], **scores[a]} for a in scores}}


def fmt(value):
    return '-' if value is None else f'{value:.2f}'


def report_markdown(result, today):
    arms = result['per_arm']
    lines = [f'# Rubric results — {today}', '',
             'Blind scores of the valid **primary** proposals of the final prompt version (1 = poor, 5 = good on every item; '
             'for unsupported_claims, 5 = none). Pilots v2.1 and v2.2 are excluded. '
             f"n = {arms['groq_only']['n_scored']} (Groq-only) and {arms['groq_rag']['n_scored']} (Groq + RAG): "
             'descriptive only, no generalisation.', '',
             '## Combined view', '', '| Arm | Pass rate (primary attempts) | Mean rubric score | Median |', '|---|---:|---:|---:|']
    for arm in ARMS:
        a = arms[arm]
        lines.append(f"| {arm} | {a['valid']}/{a['attempts']} | {fmt(a['overall_mean'])} | {fmt(a['overall_median'])} |")
    lines += ['', '## Per item (mean / median)', '', '| Item | Groq-only | Groq + RAG |', '|---|---:|---:|']
    for item in RUBRIC:
        o, r = arms['groq_only']['items'][item], arms['groq_rag']['items'][item]
        lines.append(f"| {item} | {fmt(o['mean'])} / {fmt(o['median'])} | {fmt(r['mean'])} / {fmt(r['median'])} |")
    lines += ['', '## Paired comparison (EXPLORATORY)', '',
              'Selections where both arms produced a valid proposal; overall score per proposal = mean of the 8 items.', '',
              '| Selection | Groq-only | Groq + RAG | Difference (RAG − only) |', '|---|---:|---:|---:|']
    for p in result['pairs']:
        lines.append(f"| {p['selection_id']} | {fmt(p['groq_only'])} | {fmt(p['groq_rag'])} | {p['difference_rag_minus_only']:+.2f} |")
    test = result['paired_test']
    lines += ['', '**Test:** ' + (f"{test['test']}, n = {test['n_pairs']} pairs, W = {test['statistic']:.1f}, "
                                   f"p = {test['p_value']:.3f}" if test['test'] else test['note']) + '.', '',
              '## Caveats', '',
              '- Most proposals reuse the prompt example almost verbatim, so the arms differ little in content '
              '(see LIVE_RUN_V2_2_2026-11-13.md, section e).',
              '- One rater, one run per request, one model; scores are a judgement, not a measurement.']
    return '\n'.join(lines) + '\n'


def write_outputs(result, today, report_path, csv_path):
    Path(report_path).write_text(report_markdown(result, today), encoding='utf-8')
    with open(csv_path, 'w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['anon_id', 'selection_id', 'arm', 'overall'] + RUBRIC)
        writer.writeheader()
        for anon, row in sorted(result['per_proposal'].items()):
            writer.writerow({'anon_id': anon, **row})


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--check', action='store_true', help='consistency check only; prints no arm information')
    parser.add_argument('--blind', type=Path, default=OUT_DIR / 'rubric_blind.csv')
    parser.add_argument('--key', type=Path, default=OUT_DIR / 'rubric_key.csv')
    parser.add_argument('--manifest', type=Path, default=MANIFEST)
    parser.add_argument('--prompt-version', default=None, help='default: the current prompt version')
    parser.add_argument('--date', default=date.today().isoformat())
    parser.add_argument('--report', type=Path, help='default: docs/status/RUBRIC_RESULTS_<date>.md')
    parser.add_argument('--csv', type=Path, default=OUT_DIR / 'rubric_results.csv')
    args = parser.parse_args(argv)
    try:
        blind, key, primaries = (read_blind(args.blind), read_key(args.key),
                                 manifest_primaries(args.manifest, args.prompt_version))
        if args.check:
            status = check(blind, key, primaries)
            out(f"Consistent: {status['rows']} blind rows match the key and the valid primary attempts; "
                f"proposal content unaltered; {status['fully_scored_rows']}/{status['rows']} rows fully scored. "
                'No arm information shown.')
            return 0
        result = summarise(blind, key, primaries)
    except RubricError as exc:
        out(f'ERROR: {exc}')
        return 2
    report = args.report or ROOT / f'docs/status/RUBRIC_RESULTS_{args.date}.md'
    write_outputs(result, args.date, report, args.csv)
    out(f'Rubric results written to {report} and {args.csv}.')
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    raise SystemExit(main())
