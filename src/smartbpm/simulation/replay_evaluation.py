"""Paired comparison of the current process (baseline replay) and the AI-recommended process (scenario replay).

Protocol: docs/simulation/SIMULATION_PROTOCOL.md §3–§9 (version 1.0-draft).

- Baseline arm: `trace_replay.replay(cohort)`, every selected case exactly as recorded.
- Improved arm: the SAME cases with the explicit change operators of the applied interventions (O1 `ScaleGap`,
  O2 `RemoveRework`), composed in a fixed order. Nothing else differs between the arms.
- The replay is deterministic. The only random element is the keyed O2 case selection (seed 52001), so there are
  no stochastic simulation replications. Uncertainty is shown as a 95% case-level PAIRED bootstrap interval
  (R replications, seed 51001; the same resampled cases in both arms). It reflects which cases happen to be in
  the cohort, not model or intervention uncertainty. O2 selection robustness re-runs seeds 52002–52010.
- Materiality thresholds for the verdict are PENDING SUPERVISOR CONFIRMATION, so every verdict is provisional.

Everything here is pure (no Streamlit, no repository); `scenario_service` adds the approval gate.
"""
from dataclasses import dataclass, field
import math

import numpy as np
import pandas as pd

from smartbpm.dashboard import C
from smartbpm.simulation.change_operators import (O1_ID, ROBUSTNESS_SEEDS, RemoveRework, ScaleGap,
                                                  case_sequences, rework_selection)
from smartbpm.simulation.replay_cohort import case_ids_sha256
from smartbpm.simulation import replay_parameters
from smartbpm.simulation.replay_parameters import (BOOTSTRAP_REPLICATIONS, BOOTSTRAP_SEED, MATERIALITY_CYCLE_TIME_DAYS,
                                                  MATERIALITY_LONG_RUNNING_SHARE, PENDING, PROTOCOL_VERSION)
from smartbpm.simulation.replay_metrics import (GUARDRAIL_KPIS, NOT_MEASURABLE, PRIMARY_KPIS, case_table,
                                                compute_kpis, elapsed_gaps)
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS
from smartbpm.simulation.trace_replay import REPLAY_VERSION, replay, traces_equal

EVALUATION_VERSION = 'replay-evaluation-1.0'

BOOTSTRAP_CHUNK = 50
LITTLE_TOLERANCE = 1e-9
MATERIALITY = {'cycle_time_mean_days': MATERIALITY_CYCLE_TIME_DAYS, 'share_long_running': MATERIALITY_LONG_RUNNING_SHARE}
MATERIALITY_STATUS = f'{PENDING} (protocol {PROTOCOL_VERSION} §8); verdicts are provisional'
METHOD = ('Deterministic counterfactual replay of recorded cases (no discrete-event queueing model): cases do not '
          'interact because the log has no capacities, calendars or start timestamps.')
VERDICTS = {
    'supported': 'Supported (provisional)',
    'immaterial': 'Directionally consistent but below the materiality threshold (provisional)',
    'not_supported': 'Not supported (provisional)',
    'not_supported_guardrail': 'Not supported: a guardrail worsens (provisional)',
    'no_intervention': 'No intervention applied',
}

# (key, label, unit, better, role); 'better' is the improving direction of the point estimate.
LITTLE_CHECK = "WIP accounting identity (Little's law L = lambda x W)"
LITTLE_MEANING = ('For a closed window in which every case starts and ends, L = lambda W holds by construction, so this '
                  'checks the WIP time-integration and the cycle times for consistency. It does not validate queueing '
                  'behaviour; no queues or resources are modelled.')

METRICS = (
    ('cycle_time_mean_days', 'Average case completion time (first to last recorded step)', 'days', 'lower', 'primary'),
    ('cycle_time_median_days', 'Median case completion time', 'days', 'lower', 'reported'),
    ('cycle_time_p90_days', '90th percentile completion time', 'days', 'lower', 'reported'),
    ('share_long_running', f'Share of long-running cases (> {LONG_RUNNING_THRESHOLD_DAYS:.2f} days)', 'share',
     'lower', 'primary'),
    ('mean_gap_hours', 'Average elapsed time between consecutive recorded steps', 'hours', 'lower',
     'reported'),
    ('events_per_case_mean', 'Activities per case (mean)', 'count', 'lower', 'guardrail'),
    ('events_per_case_p90', 'Activities per case (90th percentile)', 'count', 'lower', 'guardrail'),
    ('rework_rate', 'Cases with a repeated activity (repetition indicator)', 'share', 'lower', 'guardrail'),
    ('completed_share', 'Cases ending with payment', 'share', 'higher', 'reported'),
    ('completed_within_14d', 'Completed with payment within 14 days', 'share', 'higher', 'reported'),
    ('completed_within_30d', 'Completed with payment within 30 days', 'share', 'higher', 'reported'),
)
POINT_ONLY = (
    ('weekly_completions_mean', 'Throughput: completed cases per week (mean over the window)', 'count', 'higher'),
    ('wip_time_avg', 'Work in progress: time-averaged open cases', 'count', 'lower'),
)
METRIC_LABELS = {m[0]: m[1] for m in METRICS + POINT_ONLY}


@dataclass(frozen=True)
class Intervention:
    """One applied scenario unit: an approved recommendation's scenario mapped to an explicit change operator."""
    recommendation_id: str
    scenario: str
    operator: ScaleGap | RemoveRework
    title: str = ''
    provenance: dict = field(default_factory=dict, compare=False)

    @property
    def key(self):
        return f'{self.recommendation_id}::{self.scenario}'

    def describe(self):
        return {'recommendation_id': self.recommendation_id, 'scenario': self.scenario, 'title': self.title,
                'operator': self.operator.describe(), 'provenance': self.provenance}

    def with_seed(self, seed):
        if not isinstance(self.operator, RemoveRework):
            return self
        op = RemoveRework(self.operator.target, self.operator.share, seed)
        return Intervention(self.recommendation_id, self.scenario, op, self.title, self.provenance)


def operator_from_spec(spec):
    """Change operator for an executable `simulation_interventions.to_operator_spec` result."""
    if not spec.get('executable'):
        raise ValueError(f"Unit is not executable: {spec.get('reason')}")
    params = spec['params']
    if spec['operator'] == 'O1':
        return ScaleGap(params['source'], params['target'], params['r'])
    if spec['operator'] == 'O2':
        return RemoveRework(params['target'], params['s'], params['seed'])
    raise ValueError(f"Unknown operator {spec['operator']!r}")


# --- arms ------------------------------------------------------------------------------------------------------
def run_arm(cohort, interventions=()):
    """(traces, affected) of one arm. Interventions are composed in the given order; affected maps key -> ids."""
    affected = {}
    if not interventions:
        return replay(cohort), affected

    def composed(traces):
        for item in interventions:
            traces, ids = item.operator.apply(traces)
            affected[item.key] = ids
        return traces
    return replay(cohort, composed), affected


# --- case-level arrays and paired bootstrap ---------------------------------------------------------------------
def _case_arrays(traces, threshold):
    cases = case_table(traces)
    gaps = traces.groupby('case_id', sort=True).gap_hours.agg(['sum', 'count']).reindex(cases.index)
    cycle = cases.cycle_days.to_numpy(dtype=float)
    complete = cases.is_complete.to_numpy(dtype=bool)
    return cases.index.to_numpy(), {
        'cycle': cycle, 'events': cases.n_events.to_numpy(dtype=float),
        'long': (cycle > threshold).astype(float), 'rework': cases.has_rework.to_numpy(dtype=float),
        'complete': complete.astype(float),
        'within_14': (complete & (cycle <= 14)).astype(float), 'within_30': (complete & (cycle <= 30)).astype(float),
        'gap_sum': gaps['sum'].to_numpy(dtype=float), 'gap_n': gaps['count'].to_numpy(dtype=float)}


def _statistics(a, idx):
    """Every bootstrapped KPI for index matrix `idx` (replications x cases); one value per replication."""
    def take(name):
        return a[name][idx]
    gap_n = take('gap_n').sum(axis=1)
    with np.errstate(invalid='ignore', divide='ignore'):
        mean_gap = np.where(gap_n > 0, take('gap_sum').sum(axis=1) / gap_n, np.nan)
    cycle, events = take('cycle'), take('events')
    return {
        'cycle_time_mean_days': cycle.mean(axis=1),
        'cycle_time_median_days': np.quantile(cycle, .5, axis=1),
        'cycle_time_p90_days': np.quantile(cycle, .9, axis=1),
        'share_long_running': take('long').mean(axis=1),
        'mean_gap_hours': mean_gap,
        'events_per_case_mean': events.mean(axis=1),
        'events_per_case_p90': np.quantile(events, .9, axis=1),
        'rework_rate': take('rework').mean(axis=1),
        'completed_share': take('complete').mean(axis=1),
        'completed_within_14d': take('within_14').mean(axis=1),
        'completed_within_30d': take('within_30').mean(axis=1),
    }


def paired_bootstrap(baseline, improved, replications=BOOTSTRAP_REPLICATIONS, seed=BOOTSTRAP_SEED,
                     threshold=LONG_RUNNING_THRESHOLD_DAYS):
    """Point values and 95% percentile intervals of each arm and of the paired difference (improved − baseline)."""
    if type(replications) is not int or replications < 0:
        raise ValueError('Bootstrap replications must be a non-negative whole number')
    ids_a, a = _case_arrays(baseline, threshold)
    ids_b, b = _case_arrays(improved, threshold)
    if not np.array_equal(ids_a, ids_b):
        raise ValueError('Both arms must contain exactly the same cases')
    n = len(ids_a)
    full = np.arange(n)[None, :]
    point_a, point_b = _statistics(a, full), _statistics(b, full)
    result = {k: {'baseline': float(point_a[k][0]), 'improved': float(point_b[k][0]), 'ci95': None,
                  'baseline_ci95': None, 'improved_ci95': None} for k in point_a}
    if replications == 0:
        return result
    rng = np.random.default_rng(seed)
    draws_a, draws_b = {k: [] for k in result}, {k: [] for k in result}
    for start in range(0, replications, BOOTSTRAP_CHUNK):
        idx = rng.integers(0, n, size=(min(BOOTSTRAP_CHUNK, replications - start), n))
        for store, arrays in ((draws_a, a), (draws_b, b)):
            for k, v in _statistics(arrays, idx).items():
                store[k].append(v)

    def interval(values):
        values = values[np.isfinite(values)]
        return None if not len(values) else [float(np.quantile(values, .025)), float(np.quantile(values, .975))]
    for k in result:
        va, vb = np.concatenate(draws_a[k]), np.concatenate(draws_b[k])
        result[k].update(ci95=interval(vb - va), baseline_ci95=interval(va), improved_ci95=interval(vb))
    return result


# --- comparison rows ---------------------------------------------------------------------------------------------
def _finite(value):
    return value is not None and isinstance(value, (int, float)) and math.isfinite(value)


def _status(difference, better, scale):
    if not _finite(difference):
        return 'not_available'
    if abs(difference) <= 1e-12 * max(1.0, abs(scale)):
        return 'unchanged'
    return 'improved' if (difference < 0) == (better == 'lower') else 'deteriorated'


def comparison_row(key, label, unit, better, role, baseline, improved, ci95=None):
    """One metric: baseline, improved, absolute and percentage difference, direction and interval clarity."""
    difference = improved - baseline if _finite(baseline) and _finite(improved) else None
    percent = (100 * difference / abs(baseline) if difference is not None and _finite(baseline) and baseline != 0
               else None)
    clear = None if ci95 is None else not (ci95[0] <= 0 <= ci95[1])
    return {'metric': key, 'label': label, 'unit': unit, 'better': better, 'role': role,
            'baseline': baseline if _finite(baseline) else None, 'improved': improved if _finite(improved) else None,
            'difference': difference, 'percent_change': percent, 'ci95': ci95,
            'status': _status(difference, better, baseline or 0), 'interval_excludes_zero': clear}


def bootstrap_rows(boot):
    """Comparison rows of every bootstrapped KPI (METRICS)."""
    return [comparison_row(key, label, unit, better, role, boot[key]['baseline'], boot[key]['improved'],
                           boot[key]['ci95']) for key, label, unit, better, role in METRICS]


def comparison_rows(boot, kpis_a, kpis_b):
    rows = bootstrap_rows(boot)
    point = {'weekly_completions_mean': lambda k: k['weekly_completions']['mean'],
             'wip_time_avg': lambda k: k['wip']['time_avg']}
    rows += [comparison_row(key, label, unit, better, 'point_only', point[key](kpis_a), point[key](kpis_b))
             for key, label, unit, better in POINT_ONLY]
    return rows


# --- verdict (protocol §9, first match wins) ------------------------------------------------------------------------
def verdict(rows, n_interventions, thresholds=None):
    """Provisional verdict for the combined scenario (protocol §9, first match wins).

    `thresholds` defaults to `MATERIALITY` (replay_parameters, pending supervisor confirmation). A primary KPI counts
    as a clear improvement only when its whole 95% range is below zero (a range touching or crossing zero is not
    clear), and as material only when, in addition, its point improvement reaches the threshold. The range itself
    need not lie beyond the threshold.
    """
    thresholds = dict(MATERIALITY if thresholds is None else thresholds)
    if not n_interventions:
        return {'code': 'no_intervention', 'label': VERDICTS['no_intervention'], 'reason': 'Nothing was applied.'}
    by_key = {r['metric']: r for r in rows}
    primary = [by_key[k] for k in PRIMARY_KPIS]
    if any(r['ci95'] is None for r in primary):
        raise ValueError('A verdict needs bootstrap intervals (replications > 0)')
    worsens = [r['label'] for r in primary if r['ci95'][0] > 0]
    unclear = all(r['ci95'][0] <= 0 <= r['ci95'][1] for r in primary)
    guard = [by_key[k]['label'] for k in GUARDRAIL_KPIS if by_key[k]['ci95'] and by_key[k]['ci95'][0] > 0]
    base = {'thresholds': thresholds, 'threshold_status': MATERIALITY_STATUS}
    if worsens:
        return {'code': 'not_supported', 'label': VERDICTS['not_supported'], **base,
                'reason': 'A primary KPI worsens with an interval above zero: ' + ', '.join(worsens) + '.'}
    if unclear:
        return {'code': 'not_supported', 'label': VERDICTS['not_supported'], **base,
                'reason': 'Both primary KPI intervals include zero (no clear effect).'}
    if guard:
        return {'code': 'not_supported_guardrail', 'label': VERDICTS['not_supported_guardrail'], **base,
                'reason': 'A guardrail worsens with an interval above zero: ' + ', '.join(guard) + '.'}
    material = [r['label'] for r in primary
                if r['ci95'][1] < 0 and -r['difference'] >= thresholds[r['metric']]]
    if material:
        return {'code': 'supported', 'label': VERDICTS['supported'], **base,
                'reason': 'Clear improvement at or above the draft threshold: ' + ', '.join(material) + '.'}
    return {'code': 'immaterial', 'label': VERDICTS['immaterial'], **base,
            'reason': 'At least one primary KPI improves clearly, but by less than the draft threshold.'}


# --- historical parameters and data quality ------------------------------------------------------------------------
def historical_parameters(traces):
    """What the replay takes from the log: data-quality counts and elapsed gaps per directly-follows relation."""
    gaps = traces.gap_hours.dropna()
    first = traces.pos.eq(1)
    quality = {
        'n_cases': int(traces.case_id.nunique()), 'n_events': int(len(traces)),
        'missing_timestamps': int(traces.ts.isna().sum()),
        'negative_gaps': int((gaps < 0).sum()), 'zero_gaps': int((gaps == 0).sum()),
        'zero_gap_share': float((gaps == 0).mean()) if len(gaps) else 0.0,
        'single_event_cases': int(traces.groupby('case_id').size().eq(1).sum()),
        'first_events_without_gap': int(first.sum()),
    }
    relations = sorted(elapsed_gaps(traces), key=lambda r: (-r['occurrences'], r['source'], r['target']))
    return {'data_quality': quality, 'relations': relations,
            'definitions': {
                'elapsed_gap': ('Time between the completion timestamps of two consecutive events of a case. '
                                'It contains waiting AND processing and cannot be split (completion timestamps only).'),
                'cycle_time': 'Last minus first recorded timestamp of a case (days), including waiting.',
                'order': 'Events ordered by case, UTC timestamp, then original source order for ties.',
                **NOT_MEASURABLE}}


# --- validation -------------------------------------------------------------------------------------------------
def _check(name, passed, detail):
    return {'check': name, 'passed': None if passed is None else bool(passed), 'detail': detail}


def _sequences(traces):
    return case_sequences(traces.sort_values(['case_id', 'pos'], kind='stable')).sort_index()


def _is_subsequence(short, long):
    it = iter(long)
    return all(any(x == y for y in it) for x in short)


def baseline_checks(cohort, baseline, kpis, events=None):
    traces = cohort.traces
    checks = [
        _check('Baseline reproduces the recorded traces', traces_equal(baseline, traces),
               'Every selected case keeps its recorded events, order and timestamps.'),
        _check('No duplicated cases or events',
               not traces.duplicated(['case_id', 'pos']).any()
               and traces.case_id.nunique() == cohort.manifest.n_cases,
               f'{cohort.manifest.n_cases:,} distinct cases, each once.'),
        _check('Timestamps are ordered within every case',
               bool((baseline.gap_hours.dropna() >= 0).all()), 'No negative elapsed gap in the replayed traces.'),
        _check(LITTLE_CHECK, kpis['wip']['relative_error'] is None or kpis['wip']['relative_error'] < LITTLE_TOLERANCE,
               f"Relative error {kpis['wip']['relative_error']}. {LITTLE_MEANING}"),
    ]
    if events is None:
        checks.append(_check('Baseline matches an independent event-log calculation', None,
                             'Skipped: no event log supplied.'))
        return checks
    log = events.loc[events[C.case].isin(set(traces.case_id))]
    spans = log.groupby(C.case)[C.timestamp].agg(['min', 'max', 'size'])
    mean_days = float(((spans['max'] - spans['min']).dt.total_seconds() / 86_400).mean())
    mean_events = float(spans['size'].mean())
    same = (len(spans) == kpis['n_cases'] and abs(mean_days - kpis['cycle_time_mean_days']) < 1e-9
            and abs(mean_events - kpis['events_per_case_mean']) < 1e-12)
    checks.append(_check('Baseline matches an independent event-log calculation', same,
                         f'Event log: {len(spans):,} cases, mean span {mean_days:.6f} days, '
                         f'{mean_events:.4f} events per case.'))
    return checks


def _scope_check(item, baseline_seq, base, isolated, ids):
    """Does an intervention, applied alone, change only what it should?"""
    op = item.operator
    affected = set(ids)
    seq = _sequences(isolated)
    same_elsewhere = all(seq[c] == baseline_seq[c] for c in baseline_seq.index if c not in affected)
    if op.operator_id == O1_ID:
        a = base.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)
        b = isolated.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)
        other = ~(a.activity.eq(op.target) & a.groupby('case_id', sort=False).activity.shift().eq(op.source))
        gaps_ok = (len(a) == len(b) and np.allclose(a.gap_hours[other].fillna(0), b.gap_hours[other].fillna(0),
                                                    rtol=0, atol=1e-6))
        ok = same_elsewhere and all(seq[c] == baseline_seq[c] for c in affected) and gaps_ok
        detail = (f'{len(affected):,} cases contain {op.source} → {op.target}; only gaps on that relation changed, '
                  'activity sequences unchanged.')
    else:
        sel = rework_selection(base, op.target, op.share, op.seed).set_index('case_id')
        expected = {c: baseline_seq[c][:sel.loc[c, 'first_pos']] + baseline_seq[c][sel.loc[c, 'last_pos']:]
                    for c in affected}
        ok = same_elsewhere and set(sel.index[sel.affected]) == affected and all(seq[c] == expected[c]
                                                                                 for c in affected)
        detail = (f'{len(affected):,} of {len(sel):,} eligible cases changed; in each, only the loop between the '
                  f'first and last "{op.target}" was removed.')
    return _check(f'Intervention scope: {item.title or item.recommendation_id} ({item.scenario})', ok, detail)


def comparison_checks(cohort, baseline, improved, affected, kpis_b, scope):
    a, b = case_table(baseline), case_table(improved)
    seq_a, seq_b = _sequences(baseline), _sequences(improved)
    touched = set().union(*map(set, affected.values())) if affected else set()
    untouched = sorted(set(a.index) - touched)
    keep = baseline.case_id.isin(untouched)
    rows_same = traces_equal(baseline.loc[keep], improved.loc[improved.case_id.isin(untouched)])
    known = set(baseline.activity)
    ends_changed = {c for c in touched if seq_a[c][-1] != seq_b[c][-1]}
    return [
        _check('Same cases in both scenarios', case_ids_sha256(a.index) == case_ids_sha256(b.index)
               == cohort.manifest.case_ids_sha256, f'{len(a):,} cases; case-id hash {cohort.manifest.case_ids_sha256[:12]}….'),
        _check('Same start times in both scenarios', a.start.equals(b.start), 'Every case starts at its recorded time.'),
        _check('No case becomes longer', bool((b.cycle_days <= a.cycle_days + 1e-12).all()),
               'The applied operators can only remove time or events.'),
        _check('Unaffected cases are identical', rows_same,
               f'{len(untouched):,} cases not touched by any intervention are equal in every column and value '
               '(events, order, timestamps, gaps, variant).'),
        _check('Improved sequences are valid', bool((improved.gap_hours.dropna() >= 0).all())
               and set(improved.activity) <= known
               and all(_is_subsequence(seq_b[c], seq_a[c]) for c in touched),
               'Timestamps ordered, only recorded activity labels, each changed path is a sub-path of the recorded one.'),
        _check(LITTLE_CHECK + ' (AI-recommended scenario)',
               kpis_b['wip']['relative_error'] is None or kpis_b['wip']['relative_error'] < LITTLE_TOLERANCE,
               f"Relative error {kpis_b['wip']['relative_error']}. {LITTLE_MEANING}"),
        _check('End activity preserved in changed cases', not ends_changed,
               f'{len(ends_changed):,} changed cases end with a different activity'
               + (f' (e.g. {sorted(ends_changed)[:3]}); O2 ends a case at the first target occurrence when the target '
                  'was its last step (protocol §5).' if ends_changed else '.')),
        *scope,
    ]


# --- what changed --------------------------------------------------------------------------------------------------
def _effect(baseline_cases, traces, ids):
    cases = case_table(traces)
    saved = (baseline_cases.cycle_days - cases.cycle_days).reindex(list(ids))
    removed_days = float((baseline_cases.cycle_days - cases.cycle_days).sum())
    variants = traces.drop_duplicates('case_id').set_index('case_id').variant_id.reindex(list(ids))
    return {'affected_cases': len(ids), 'events_removed': int(baseline_cases.n_events.sum() - cases.n_events.sum()),
            'elapsed_days_removed': removed_days,
            'mean_days_saved_per_affected_case': float(saved.mean()) if len(ids) else 0.0,
            'median_days_saved_per_affected_case': float(saved.median()) if len(ids) else 0.0,
            'affected_cases_with_unseen_path': int(variants.eq('NEW').sum()),
            'delta_cycle_time_mean_days': float(cases.cycle_days.mean() - baseline_cases.cycle_days.mean()),
            'delta_share_long_running': float((cases.cycle_days > LONG_RUNNING_THRESHOLD_DAYS).mean()
                                              - (baseline_cases.cycle_days > LONG_RUNNING_THRESHOLD_DAYS).mean())}


def per_variant(baseline, improved, affected):
    a, b = case_table(baseline), case_table(improved)
    variant = baseline.drop_duplicates('case_id').set_index('case_id').variant_id.reindex(a.index)
    new_variant = improved.drop_duplicates('case_id').set_index('case_id').variant_id.reindex(a.index)
    touched = set().union(*map(set, affected.values())) if affected else set()
    frame = pd.DataFrame({'variant_id': variant, 'baseline_days': a.cycle_days, 'improved_days': b.cycle_days,
                          'affected': a.index.isin(list(touched)), 'path_changed': variant.ne(new_variant)})
    rows = frame.groupby('variant_id', sort=True).agg(
        cases=('baseline_days', 'size'), affected_cases=('affected', 'sum'), path_changed=('path_changed', 'sum'),
        baseline_mean_days=('baseline_days', 'mean'), improved_mean_days=('improved_days', 'mean')).reset_index()
    rows['difference_days'] = rows.improved_mean_days - rows.baseline_mean_days
    return rows.astype({'affected_cases': int, 'path_changed': int}).to_dict('records')


def seed_robustness(cohort, interventions, seeds=ROBUSTNESS_SEEDS):
    """Re-run the composed scenario with other O2 selection seeds (O1 is deterministic). Not used for verdicts."""
    if not any(isinstance(i.operator, RemoveRework) for i in interventions):
        return None
    base = case_table(replay(cohort))
    rows = []
    for seed in seeds:
        traces, ids = run_arm(cohort, [i.with_seed(seed) for i in interventions])
        effect = _effect(base, traces, set().union(*map(set, ids.values())))
        rows.append({'seed': seed, **{k: effect[k] for k in ('affected_cases', 'delta_cycle_time_mean_days',
                                                             'delta_share_long_running')}})
    values = [r['delta_cycle_time_mean_days'] for r in rows]
    return {'seeds': list(seeds), 'runs': rows, 'delta_mean_min': min(values), 'delta_mean_max': max(values),
            'note': 'Other keyed O2 selection seeds; shows sensitivity to WHICH eligible cases are changed.'}


def is_primary_cohort(cohort):
    """True for the protocol primary cohort: all recorded cases (directly, or every case of every variant)."""
    sample = cohort.manifest.sample or {}
    return cohort.manifest.cohort_id == 'primary' or (sample.get('population_cohort') == 'primary'
                                                      and sample.get('all_population_cases') is True)


def _scoped(result, cohort):
    """Mark whether a verdict refers to the protocol primary cohort (all recorded cases) or an exploratory subset."""
    manifest, primary = cohort.manifest, is_primary_cohort(cohort)
    result['cohort_scope'] = ('protocol primary cohort (all recorded cases)' if primary
                              else f'exploratory selection ({manifest.cohort_id}; not the protocol primary cohort)')
    result['primary_cohort'] = primary
    return result


# --- entry points -----------------------------------------------------------------------------------------------------
def run_baseline(cohort, events=None):
    """Current-process arm: replay, KPIs, validation checks and the historical parameters used."""
    baseline = replay(cohort)
    kpis = compute_kpis(baseline, include_series=False)
    return {'arm': 'baseline', 'method': METHOD, 'replay_version': REPLAY_VERSION,
            'protocol_version': PROTOCOL_VERSION, 'evaluation_version': EVALUATION_VERSION,
            'cohort': cohort.manifest.to_dict(), 'kpis': kpis,
            'checks': baseline_checks(cohort, baseline, kpis, events),
            'parameters': historical_parameters(baseline),
            'provisional_parameters': replay_parameters.metadata()}


def _validated(interventions):
    interventions = list(interventions)
    if not interventions:
        raise ValueError('Select at least one applicable, approved recommendation')
    if len({i.key for i in interventions}) != len(interventions) or \
            len({i.recommendation_id for i in interventions}) != len(interventions):
        raise ValueError('Apply each recommendation at most once (one scenario per recommendation)')
    return interventions


def evaluate_arms(cohort, interventions, *, replications=BOOTSTRAP_REPLICATIONS, seed=BOOTSTRAP_SEED,
                  thresholds=None):
    """Lean paired evaluation for the exploratory experiments: the same arms, bootstrap, rows, effect and verdict
    code as `run_comparison`, without its validation checks, per-variant table and seed robustness."""
    interventions = _validated(interventions)
    baseline = replay(cohort)
    improved, affected = run_arm(cohort, interventions)
    rows = bootstrap_rows(paired_bootstrap(baseline, improved, replications, seed))
    touched = set().union(*map(set, affected.values()))
    return {'rows': rows, 'effect': _effect(case_table(baseline), improved, touched),
            'verdict': _scoped(verdict(rows, len(interventions), thresholds), cohort) if replications else None,
            'affected': {k: tuple(v) for k, v in affected.items()}}


def run_comparison(cohort, interventions, *, replications=BOOTSTRAP_REPLICATIONS, seed=BOOTSTRAP_SEED,
                   robustness=True, thresholds=None):
    """Both arms on the same cohort; the improved arm applies `interventions` (non-empty, distinct keys).

    The verdict applies the protocol rules; it describes the protocol primary cohort only when every case of the
    population is selected, otherwise it is marked exploratory (`verdict['cohort_scope']`).
    """
    interventions = _validated(interventions)
    baseline = replay(cohort)
    improved, affected = run_arm(cohort, interventions)
    kpis_a = compute_kpis(baseline, include_series=False)
    kpis_b = compute_kpis(improved, include_series=False)
    boot = paired_bootstrap(baseline, improved, replications, seed)
    rows = comparison_rows(boot, kpis_a, kpis_b)
    base_cases, base_seq = case_table(baseline), _sequences(baseline)
    isolated, scope = [], []
    for item in interventions:
        traces, ids = run_arm(cohort, [item])
        isolated.append({**item.describe(), **_effect(base_cases, traces, ids[item.key])})
        scope.append(_scope_check(item, base_seq, baseline, traces, ids[item.key]))
    touched = set().union(*map(set, affected.values()))
    return {
        'method': METHOD, 'replay_version': REPLAY_VERSION, 'protocol_version': PROTOCOL_VERSION,
        'evaluation_version': EVALUATION_VERSION, 'cohort': cohort.manifest.to_dict(),
        'interventions': [i.describe() for i in interventions],
        'composition_order': [i.key for i in interventions],
        'bootstrap': {'replications': replications, 'seed': seed, 'interval': '95% percentile, paired case resampling',
                      'scope': 'Sampling variability of the selected cases only; not model or intervention uncertainty.'},
        'comparison': rows,
        'not_measurable': NOT_MEASURABLE,
        'combined_effect': _effect(base_cases, improved, touched),
        'isolated_effects': isolated,
        'per_variant': per_variant(baseline, improved, affected),
        'affected_case_ids': {k: list(v) for k, v in affected.items()},
        'checks': comparison_checks(cohort, baseline, improved, affected, kpis_b, scope),
        'verdict': _scoped(verdict(rows, len(interventions), thresholds), cohort) if replications else None,
        'provisional_parameters': replay_parameters.metadata() | {'thresholds_used': dict(
            MATERIALITY if thresholds is None else thresholds)},
        'seed_robustness': seed_robustness(cohort, interventions) if robustness else None,
        'cycle_days': {'baseline': base_cases.cycle_days.round(9).tolist(),
                       'improved': case_table(improved).cycle_days.round(9).tolist()},
    }

