"""Recompute headline thesis numbers from local artifacts and compare them with saved expectations.

    .\\.venv\\Scripts\\python.exe scripts/reproduce_results.py --stage data
    .\\.venv\\Scripts\\python.exe scripts/reproduce_results.py --stage process
    .\\.venv\\Scripts\\python.exe scripts/reproduce_results.py --stage ml        # validation only; never loads test rows
    .\\.venv\\Scripts\\python.exe scripts/reproduce_results.py --stage scenarios # what-if baseline + 3 sweep points vs saved
    .\\.venv\\Scripts\\python.exe scripts/reproduce_results.py --stage data --write-expected   # (re)create the expected file

Read-only for analytical data: no network, no model fitting, no access to the locked ML test partition.
Each stage prints PASS/FAIL per item and the script exits 1 if any item fails. A stage that is not implemented
yet prints "not implemented yet" and exits 0. Expected files live in outputs/reports/final/.
"""
import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

STAGES = ('data', 'process', 'ml', 'recommendations', 'scenarios')
PROCESSED = 'data/processed/domestic_declarations_cleaned.parquet'
RELATIVE_TOLERANCE = 1e-9


def data_statistics(root):
    """Headline statistics of the processed event log plus SHA-256 of every processed file."""
    from smartbpm.dashboard import C, load_dashboard_events, prepare_dashboard
    from smartbpm.io_utils import file_hash
    from smartbpm.process_mining import discover_transitions
    root = Path(root)
    events = load_dashboard_events(root / PROCESSED)
    summary, _ = prepare_dashboard(events)
    _, discovered = discover_transitions(events)
    duration = summary['duration_days']
    statistics = {
        'cases': summary['total_cases'], 'events': summary['total_events'],
        'activity_types': summary['total_activities'], 'variants': summary['variant_count'],
        'dfg_edges': discovered['distinct_transitions'], 'transition_occurrences': discovered['transition_occurrences'],
        'first_timestamp_utc': events[C.timestamp].min().isoformat(),
        'last_timestamp_utc': events[C.timestamp].max().isoformat(),
        'duration_mean_days': duration['mean'], 'duration_median_days': duration['50%'],
        'duration_p90_days': duration['90%'],
    }
    hashes = {path.relative_to(root).as_posix(): file_hash(path)
              for path in sorted((root / 'data/processed').glob('*.parquet'))}
    return {'statistics': statistics, 'processed_sha256': hashes}


def process_statistics(root, top_n=10, min_frequency=30):
    """Top-N high-delay transitions of the full processed log (ranking: total delay contribution)."""
    from smartbpm.dashboard import load_dashboard_events
    from smartbpm.process_mining import discover_transitions, high_delay_transitions
    events = load_dashboard_events(Path(root) / PROCESSED)
    transitions, _ = discover_transitions(events)
    ranked = high_delay_transitions(transitions, min_frequency=min_frequency, top_n=top_n)
    return {'parameters': {'scope': 'full_log', 'ranking': 'total_delay_hours', 'top_n': top_n,
                           'min_frequency': min_frequency},
            'high_delay_transitions': json.loads(ranked.to_json(orient='records', double_precision=15))}


def ml_statistics(root):
    """Saved-model verification on VALIDATION only: hashes, split sizes, threshold, recomputed metrics.

    Runs inside forbid_test_reads(): any read of the ML partition files that could return locked test rows
    raises. The test size comes from the saved manifest only. Nothing is fitted.
    """
    from smartbpm.io_utils import file_hash
    from smartbpm.ml_advanced import load_advanced_bundle
    from smartbpm.ml_evaluation import evaluate
    from smartbpm.ml_training import TARGET, forbid_test_reads
    import pandas as pd
    root = Path(root)
    directory = root / 'outputs/models/day11_12'
    with forbid_test_reads():
        # load_advanced_bundle verifies every manifest hash and re-predicts validation with each saved model.
        models, predictions, report, manifest, validation, _, _ = load_advanced_bundle(root)
        train_rows = len(pd.read_parquet(root / 'data/processed/domestic_declarations_ml_ready.parquet',
                                         columns=['split'], filters=[('split', '==', 'train')]))
    metrics = {}
    for row in report['comparison']:
        family, threshold = row['family'], row['recommended_threshold']
        p = predictions[family + '_probability'].to_numpy()
        at_half, tuned = evaluate(validation[TARGET], p, .5), evaluate(validation[TARGET], p, threshold)
        metrics[family] = {'average_precision': at_half['average_precision'], 'roc_auc': at_half['roc_auc'],
                           'brier_score': at_half['brier_score'], 'decision_threshold': threshold,
                           'precision_at_threshold': tuned['precision'], 'recall_at_threshold': tuned['recall'],
                           'f1_at_threshold': tuned['f1'],
                           'matches_stored_report': at_half == row['metrics_at_0_5'] and tuned == row['tuned_metrics']}
    files = ['manifest.json', *sorted(manifest['file_sha256'])]
    return {'artifact_sha256': {f'outputs/models/day11_12/{name}': file_hash(directory / name) for name in files},
            'dataset_sha256': manifest['dataset_sha256'],
            'split_sizes': {'train': train_rows, 'validation': len(validation),
                            'test_from_manifest_only': manifest['partition_counts']['test'],
                            'unresolved_total': sum(manifest['partition_counts'].values())},
            'outcome_threshold_days': manifest['outcome_threshold_days'],
            'selected_model': report['preferred_model'], 'test_evaluated': report['test_evaluated'],
            'validation_metrics': metrics}


SCENARIO_CHECK_REDUCTION = 0.5  # the 3 sweep points re-computed by --stage scenarios


def _interval(summary):
    return {'mean': summary['mean'], 'ci95_low': summary['mc_mean_ci95'][0], 'ci95_high': summary['mc_mean_ci95'][1]}


def _scenario_view(dataset_sha256, seeds, cases, baseline_summary, points):
    return {'dataset_sha256': dataset_sha256, 'seeds': list(seeds), 'cases_per_replication': cases,
            'baseline': {m: _interval(s) for m, s in baseline_summary.items()},
            'sweep_50pct': {p['transition']: {m: {**_interval(p['summary'][m]),
                                                  **{'diff_' + k: v for k, v in _interval(p['difference'][m]).items()}}
                                              for m in p['summary']} for p in points}}


def saved_scenarios(root):
    """The saved what-if results (outputs/reports/final/whatif_*.json) in the comparison layout."""
    folder = Path(root) / 'outputs/reports/final'
    baseline = json.loads((folder / 'whatif_baseline.json').read_text(encoding='utf-8'))
    sweep = json.loads((folder / 'whatif_sweep.json').read_text(encoding='utf-8'))
    points = [p for p in sweep['points'] if p['reduction'] == SCENARIO_CHECK_REDUCTION]
    design = baseline['design']
    return _scenario_view(baseline['dataset_sha256'], design['seeds'], design['cases_per_replication'],
                          baseline['metrics'], points)


def scenario_statistics(root):
    """Re-compute the what-if baseline and the 3 sweep points at 50% with the SAVED seeds (no approval, no AI)."""
    import importlib.util
    from smartbpm import whatif
    spec = importlib.util.spec_from_file_location('run_whatif_check', Path(root) / 'scripts/run_whatif.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    saved = json.loads((Path(root) / 'outputs/reports/final/whatif_baseline.json').read_text(encoding='utf-8'))
    seeds, cases = tuple(saved['design']['seeds']), saved['design']['cases_per_replication']
    templates, provenance = module.load_templates(Path(root))
    draws = whatif.baseline_draws(templates, seeds, cases)
    reps = whatif.repetitions(templates)
    base = [whatif.metrics(whatif.spans_days(templates), reps, d) for d in draws]
    points = [whatif.gap_point(templates, s, t, SCENARIO_CHECK_REDUCTION, seeds, cases, draws, base)
              for s, t in whatif.TOP3]
    return _scenario_view(provenance['dataset_sha256'], seeds, cases, whatif.summarise(base), points)


COMPUTE = {'data': data_statistics, 'process': process_statistics, 'ml': ml_statistics,
           'scenarios': scenario_statistics}
# Stages whose expected values ARE saved result files (written by their own script), not expected_<stage>.json.
EXPECTED_FROM = {'scenarios': saved_scenarios}


def flatten(value, prefix=''):
    if isinstance(value, dict):
        items = {}
        for key, item in value.items():
            items.update(flatten(item, f'{prefix}.{key}' if prefix else str(key)))
        return items
    if isinstance(value, list):
        items = {f'{prefix}.length': len(value)}
        for index, item in enumerate(value):
            items.update(flatten(item, f'{prefix}[{index}]'))
        return items
    return {prefix: value}


def same(actual, expected):
    if isinstance(expected, float) or isinstance(actual, float):
        if not isinstance(actual, (int, float)) or not isinstance(expected, (int, float)):
            return False
        return math.isclose(actual, expected, rel_tol=RELATIVE_TOLERANCE, abs_tol=1e-12)
    return actual == expected


def compare(actual, expected):
    """List of (status, key, actual, expected) for every expected and every unexpected item."""
    actual_items, expected_items = flatten(actual), flatten(expected)
    rows = [('PASS' if key in actual_items and same(actual_items[key], value) else 'FAIL',
             key, actual_items.get(key, '<missing>'), value) for key, value in expected_items.items()]
    rows += [('FAIL', key, value, '<not expected>') for key, value in actual_items.items() if key not in expected_items]
    return rows


def expected_path(root, stage):
    return Path(root) / 'outputs/reports/final' / f'expected_{stage}.json'


def run_stage(stage, root=ROOT, *, write_expected=False, out=print):
    if stage not in COMPUTE:
        out(f'[{stage}] not implemented yet')
        return 0
    if stage in EXPECTED_FROM:
        if write_expected:
            out(f'[{stage}] the expected values are the saved result files; regenerate them with '
                'scripts/run_whatif.py --overwrite instead')
            return 2
        try:
            expected = EXPECTED_FROM[stage](root)
        except FileNotFoundError as exc:
            out(f'[{stage}] FAIL saved results missing: {exc.filename} (create them with scripts/run_whatif.py)')
            return 1
        rows = compare(COMPUTE[stage](root), expected)
        for status, key, value, wanted in rows:
            out(f'[{stage}] {status} {key}: {value}' + ('' if status == 'PASS' else f' (expected {wanted})'))
        failures = sum(status == 'FAIL' for status, *_ in rows)
        out(f'[{stage}] {len(rows) - failures} PASS, {failures} FAIL')
        return 1 if failures else 0
    actual = COMPUTE[stage](root)
    path = expected_path(root, stage)
    if write_expected:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
        out(f'[{stage}] wrote expected values to {path.relative_to(Path(root)).as_posix()}')
        return 0
    if not path.is_file():
        out(f'[{stage}] FAIL expected file missing: {path.relative_to(Path(root)).as_posix()} (create it with --write-expected)')
        return 1
    rows = compare(actual, json.loads(path.read_text(encoding='utf-8')))
    for status, key, value, wanted in rows:
        out(f'[{stage}] {status} {key}: {value}' + ('' if status == 'PASS' else f' (expected {wanted})'))
    failures = sum(status == 'FAIL' for status, *_ in rows)
    out(f'[{stage}] {len(rows) - failures} PASS, {failures} FAIL')
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--stage', choices=STAGES, required=True)
    parser.add_argument('--root', type=Path, default=ROOT, help=argparse.SUPPRESS)
    parser.add_argument('--write-expected', action='store_true',
                        help='write the current values as the expected file instead of comparing')
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        # Activity labels contain "→"; never crash on a legacy (e.g. cp1252) redirected console.
        sys.stdout.reconfigure(errors='backslashreplace')
    return run_stage(args.stage, args.root, write_expected=args.write_expected)


if __name__ == '__main__':
    raise SystemExit(main())
