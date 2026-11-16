"""Analyst what-if runs on recorded histories (Block 7) -> outputs/reports/final/. No approval, no AI, no network.

    .\\.venv\\Scripts\\python.exe scripts/run_whatif.py            # baseline, top-3 gap sweep, top-3 comparison, rework loop

Modelled what-if on recorded histories; not a forecast or proven saving. See smartbpm.whatif for the method.
Existing result files are never overwritten unless --overwrite is given.
"""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from smartbpm import whatif  # noqa: E402

OUT = ROOT / 'outputs/reports/final'
FILES = ('whatif_baseline.json', 'whatif_baseline.csv', 'whatif_sweep.json', 'whatif_sweep.csv',
         'whatif_top3.json', 'whatif_top3.csv', 'whatif_rework.json', 'whatif_rework.csv')
OBSERVED = {'mean_days': 11.525721980, 'median_days': 7.330289352,  # docs/status/DATA_STATS_2026-11-13.md
            'source': 'docs/status/DATA_STATS_2026-11-13.md (observed full log, 10,500 cases)'}


def load_templates(root=ROOT):
    """Verified full-log histories (hash-checked against the preprocessing report)."""
    from smartbpm.simulation.common import file_hash
    from smartbpm.simulation.data import Partition
    from smartbpm.simulation.repeat_scenario import load_scope
    from smartbpm.simulation.trace_bootstrap import fit_trace_model
    source = Path(root) / 'data/processed/domestic_declarations_cleaned.parquet'
    events, provenance = load_scope(root, 'full_log', file_hash(source))
    trace = fit_trace_model(Partition('train', events), provenance)
    return trace['templates'], provenance


def design(seeds, cases):
    return {'seeds': list(seeds), 'replications': len(seeds), 'cases_per_replication': cases,
            'sampling': 'whole recorded histories, uniform by case, common random numbers across arms',
            'interval': 'Monte Carlo 95% interval of the mean across replications (t-based); differences are paired'}


def row(summary):
    return {'mean': summary['mean'], 'ci95_low': summary['mc_mean_ci95'][0], 'ci95_high': summary['mc_mean_ci95'][1],
            'replication_sd': summary['replication_sd']}


def strip(point):
    return {k: v for k, v in point.items() if k != 'per_seed'}


def compute(templates, seeds=whatif.SEEDS, cases=whatif.CASES):
    base = whatif.baseline(templates, seeds, cases)
    sweep = whatif.gap_sweep(templates, seeds=seeds, cases=cases)
    rework = whatif.repetition_sweep(templates, seeds=seeds, cases=cases)
    return base, sweep, whatif.top3_comparison(sweep), rework


def write_csv(path, rows):
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(f'# {whatif.DISCLAIMER}\n')
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def outputs(base, sweep, top3, rework, provenance, seeds, cases):
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    common = {'disclaimer': whatif.DISCLAIMER, 'generated_at': stamp, 'dataset_sha256': provenance['dataset_sha256'],
              'scope': provenance['scope'], 'design': design(seeds, cases), 'metric_labels': whatif.LABELS,
              'analyst_what_if': 'Analyst sensitivity runs, separate from AI recommendations; no approval involved.'}
    observed = {k: OBSERVED[k] for k in ('mean_days', 'median_days')}
    baseline_json = {**common, 'metrics': base['summary'], 'per_seed': base['per_seed'], 'observed': OBSERVED,
                     'difference_vs_observed': {k: base['summary'][k]['mean'] - v for k, v in observed.items()}}
    sweep_json = {**common, 'note': whatif.UPPER_BOUND_NOTE, 'points': sweep}
    top3_json = {**common, 'comparison': top3}
    rework_json = {**common, **rework}
    tables = {
        'whatif_baseline.csv': [{'metric': m, 'label': whatif.LABELS[m], **row(base['summary'][m])} for m in whatif.METRICS],
        'whatif_sweep.csv': [{'transition': p['transition'], 'reduction_pct': round(100 * p['reduction']),
                              'theoretical_upper_bound': p['upper_bound'], 'metric': m,
                              **row(p['summary'][m]), **{'diff_' + k: v for k, v in row(p['difference'][m]).items()}}
                             for p in sweep for m in whatif.METRICS],
        'whatif_top3.csv': [{'reduction_pct': round(100 * e['reduction']), 'transition': t['transition'], 'metric': m,
                             **row(t[m]), 'largest_drop': e['largest_drop'][m] == t['transition']}
                            for e in top3 for t in e['transitions'] for m in ('median_days', 'p90_days', 'share_above_threshold')],
        'whatif_rework.csv': [{'activity': rework['activity'], 'reduction_pct': round(100 * level['reduction']),
                               'repeat_probability': level['repeat_probability'], 'metric': m, **row(level['summary'][m]),
                               **{'diff_' + k: v for k, v in row(level['difference'][m]).items()}}
                              for level in rework['levels'] for m in whatif.METRICS]}
    documents = {'whatif_baseline.json': baseline_json, 'whatif_sweep.json': sweep_json, 'whatif_top3.json': top3_json,
                 'whatif_rework.json': rework_json}
    return documents, tables


def save(documents, tables, out_dir, overwrite=False):
    out_dir = Path(out_dir)
    existing = [name for name in FILES if (out_dir / name).exists()]
    if existing and not overwrite:
        raise FileExistsError(f'Results already exist in {out_dir}: {existing}. Use --overwrite to replace them.')
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, document in documents.items():
        (out_dir / name).write_text(json.dumps(document, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    for name, rows in tables.items():
        write_csv(out_dir / name, rows)


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out-dir', type=Path, default=OUT)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args(argv)
    templates, provenance = load_templates()
    base, sweep, top3, rework = compute(templates)
    documents, tables = outputs(base, sweep, top3, rework, provenance, whatif.SEEDS, whatif.CASES)
    save(documents, tables, args.out_dir, args.overwrite)
    out(f'What-if results written to {args.out_dir} ({len(sweep)} sweep points, {len(rework["levels"])} rework levels). '
        + whatif.DISCLAIMER)
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    raise SystemExit(main())
