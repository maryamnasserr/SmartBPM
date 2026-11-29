"""Phase 2: cohort, baseline replay and KPI fidelity (docs/simulation/SIMULATION_PROTOCOL.md §2-§4).

Synthetic known-answer logs first; then the real cleaned log (integration), compared with an independent
pandas computation. Nothing here reads ML features, labels, predictions or the locked test partition.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartbpm.simulation.common import file_hash, protected_hashes
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS
from smartbpm.simulation.replay_cohort import (PRIMARY, RARE_VARIANT_ID, SECONDARY_A, CohortDefinition,
                                              build_cohort, case_ids_sha256, load_verified_events,
                                              protocol_cohorts, stratified_sample, temporal_cutoff)
from smartbpm.simulation.replay_metrics import NO_ROLE, compute_kpis, role_of, target_rework_rate
from smartbpm.simulation.trace_replay import replay, traces_equal

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp('2024-01-01T00:00:00Z')  # a Monday
SUB, APP, REJ, PAY = 'Submit by EMPLOYEE', 'Approve by ADMIN', 'Reject by ADMIN', 'Payment Handled'
# case -> [(activity, day offset)]
TOY = {'c1': [(SUB, 0), (APP, 2), (PAY, 4)],
       'c2': [(SUB, 1), (REJ, 2), (SUB, 5), (PAY, 21)],
       'c3': [(SUB, 3), (APP, 3.5)],
       'c4': [(SUB, 10)]}


def toy_log(cases, reverse_rows=False):
    rows, order = [], 0
    for case, events in cases.items():
        for activity, days in events:
            rows.append({'case:concept:name': case, 'concept:name': activity,
                         'time:timestamp': T0 + pd.Timedelta(days=days), 'org:resource': 'STAFF MEMBER',
                         '_source_order': order})
            order += 1
    frame = pd.DataFrame(rows)
    return frame.iloc[::-1].reset_index(drop=True) if reverse_rows else frame


@pytest.fixture
def toy():
    return build_cohort(PRIMARY, events=toy_log(TOY))


# --- cohort ------------------------------------------------------------------------------------------------------

def test_trace_table_columns_positions_and_gaps(toy):
    t = toy.traces
    assert list(t.columns) == ['case_id', 'pos', 'activity', 'resource', 'ts', 'gap_hours', 'variant_id',
                               'variant_pooled', 'path_group', 'start_ts', 'is_complete', 'design_weight']
    assert t.case_id.tolist() == ['c1'] * 3 + ['c2'] * 4 + ['c3'] * 2 + ['c4']
    assert t.pos.tolist() == [1, 2, 3, 1, 2, 3, 4, 1, 2, 1]
    assert t.loc[t.pos.eq(1), 'gap_hours'].isna().all()
    assert t.gap_hours.dropna().tolist() == [48.0, 48.0, 24.0, 72.0, 384.0, 12.0]
    assert t.groupby('case_id').is_complete.first().to_dict() == {'c1': True, 'c2': True, 'c3': False, 'c4': False}
    assert (t.start_ts == t.groupby('case_id').ts.transform('min')).all()
    assert str(t.ts.dtype) == 'datetime64[ns, UTC]' and t.design_weight.eq(1.0).all()
    assert t.path_group.isna().all()  # synthetic labels have no business label


def test_canonical_order_uses_timestamp_then_source_order():
    tied = {'x': [('B', 0), ('A', 0), ('C', 1)]}
    traces = build_cohort(PRIMARY, events=toy_log(tied, reverse_rows=True)).traces
    assert traces.activity.tolist() == ['B', 'A', 'C']  # tie at day 0 keeps source order


def test_variant_ids_follow_process_analysis_ranking_and_rare_pooling(toy):
    ids = toy.traces.groupby('case_id').variant_id.first().to_dict()
    # all counts are 1 -> ranked by JSON sequence ascending (as exploration.describe_process)
    assert ids == {'c1': 'V0001', 'c3': 'V0002', 'c2': 'V0003', 'c4': 'V0004'}
    assert toy.traces.variant_pooled.eq(RARE_VARIANT_ID).all()
    assert toy.manifest.n_rare_variants == 4 and toy.manifest.n_cases_in_rare_variants == 4
    unpooled = build_cohort(PRIMARY, events=toy_log(TOY), rare_below=1)
    assert unpooled.traces.variant_pooled.equals(unpooled.traces.variant_id)


def test_cohort_filters_completed_and_temporal():
    events = toy_log(TOY)
    assert build_cohort(SECONDARY_A, events=events).manifest.n_cases == 2
    late = CohortDefinition('b', 'late', start_on_or_after=(T0 + pd.Timedelta(days=2)).isoformat())
    assert build_cohort(late, events=events).traces.case_id.unique().tolist() == ['c3', 'c4']
    with pytest.raises(ValueError, match='UTC offset'):
        build_cohort(CohortDefinition('b', 'naive', start_on_or_after='2024-01-02'), events=events)
    with pytest.raises(ValueError, match='empty'):
        build_cohort(CohortDefinition('b', 'none', start_on_or_after='2030-01-01T00:00:00+00:00'), events=events)


def test_manifest_hash_is_the_ordered_case_list_and_is_stable(toy):
    expected = hashlib.sha256('c1\nc2\nc3\nc4'.encode()).hexdigest()
    assert toy.manifest.case_ids_sha256 == expected == case_ids_sha256(['c1', 'c2', 'c3', 'c4'])
    assert build_cohort(PRIMARY, events=toy_log(TOY, reverse_rows=True)).manifest == toy.manifest
    assert build_cohort(SECONDARY_A, events=toy_log(TOY)).manifest.case_ids_sha256 != expected
    m = toy.manifest.to_dict()
    assert m['n_cases'] == 4 and m['n_events'] == 10 and m['protocol_path'] == 'docs/simulation/SIMULATION_PROTOCOL.md'
    assert m['definition']['cohort_id'] == 'primary' and m['source_sha256'] == 'synthetic'


def test_stratified_sample_design_weights():
    cases = {f'a{i}': [(SUB, i), (PAY, i + 1)] for i in range(6)} | {f'b{i}': [(SUB, i), (APP, i + 2)] for i in range(4)}
    cohort = build_cohort(PRIMARY, events=toy_log(cases), rare_below=1)
    sample = stratified_sample(cohort, 0.5, seed=7)
    weights = sample.traces.drop_duplicates('case_id').set_index('case_id').design_weight
    assert len(weights) == 5 and weights.sum() == pytest.approx(10.0)
    assert sorted(weights.unique()) == [2.0]
    assert sample.manifest.sample['population_cases'] == 10
    assert stratified_sample(cohort, 0.5, seed=7).manifest == sample.manifest
    kpis = compute_kpis(replay(sample))
    assert kpis['weighted_n_cases'] == pytest.approx(10.0) and kpis['n_cases'] == 5
    with pytest.raises(ValueError):
        stratified_sample(cohort, 0)


# --- replay ------------------------------------------------------------------------------------------------------

def test_baseline_replay_is_the_recorded_history(toy):
    base = replay(toy)
    assert traces_equal(base, toy.traces) and base.attrs['arm'] == 'baseline'
    assert base is not toy.traces


def test_identity_operator_replays_identically_and_invalid_operators_fail(toy):
    same = replay(toy, lambda t: t)
    assert traces_equal(same, toy.traces) and same.attrs['arm'] == 'scenario'
    with pytest.raises(ValueError, match='keep every'):
        replay(toy, lambda t: t.loc[t.case_id.ne('c4')])

    def move_start(t):
        t.loc[t.case_id.eq('c1'), 'ts'] += pd.Timedelta(hours=1)
        return t
    with pytest.raises(ValueError, match='start time'):
        replay(toy, move_start)


# --- KPIs --------------------------------------------------------------------------------------------------------

def test_known_answer_kpis(toy):
    k = compute_kpis(replay(toy))
    assert k['n_cases'] == 4 and k['n_events'] == 10
    assert k['cycle_time_mean_days'] == pytest.approx(6.125)
    assert k['cycle_time_median_days'] == pytest.approx(2.25)
    assert k['cycle_time_p90_days'] == pytest.approx(15.2)
    assert k['share_long_running'] == 0.25 and k['long_running_threshold_days'] == LONG_RUNNING_THRESHOLD_DAYS
    assert k['events_per_case_mean'] == 2.5 and k['events_per_case_p90'] == pytest.approx(3.7)
    assert k['rework_rate'] == 0.25 and k['completed_share'] == 0.5
    assert (k['completed_within_7d'], k['completed_within_14d'], k['completed_within_30d']) == (0.25, 0.25, 0.5)
    assert k['workload_by_role'] == {NO_ROLE: 2.0, 'ADMIN': 3.0, 'EMPLOYEE': 5.0}
    assert k['primary'] == {'cycle_time_mean_days': k['cycle_time_mean_days'], 'share_long_running': 0.25}
    assert set(k['guardrails']) == {'events_per_case_mean', 'events_per_case_p90', 'rework_rate'}
    assert set(k['not_measurable']) == {'activity_execution_time', 'resource_utilisation'}
    assert target_rework_rate(replay(toy), SUB) == 0.25 and target_rework_rate(replay(toy), APP) == 0


def test_known_answer_elapsed_gaps(toy):
    gaps = {(g['source'], g['target']): g for g in compute_kpis(replay(toy))['elapsed_gap_hours']}
    assert set(gaps) == {(SUB, APP), (SUB, REJ), (REJ, SUB), (SUB, PAY), (APP, PAY)}
    g = gaps[(SUB, APP)]
    assert (g['occurrences'], g['cases'], g['mean_hours'], g['median_hours']) == (2, 2, 30.0, 30.0)
    assert g['p90_hours'] == pytest.approx(44.4)
    assert gaps[(SUB, PAY)]['mean_hours'] == 384.0


def test_known_answer_wip_and_littles_law(toy):
    w = compute_kpis(replay(toy))['wip']
    assert w['window_days'] == 21.0
    assert w['time_avg'] == pytest.approx(24.5 / 21)
    assert w['lambda_per_day'] == pytest.approx(4 / 21) and w['mean_cycle_days'] == pytest.approx(6.125)
    assert w['relative_error'] < 1e-12


def test_wip_sweep_matches_a_brute_force_grid():
    rng = np.random.default_rng(3)
    cases = {f'c{i}': [(SUB, float(s)), (PAY, float(s + d))]
             for i, (s, d) in enumerate(zip(rng.integers(0, 50, 40), rng.integers(0, 20, 40)))}
    k = compute_kpis(replay(build_cohort(PRIMARY, events=toy_log(cases))))
    spans = [(e[0][1], e[1][1]) for e in cases.values()]
    lo, hi = min(s for s, _ in spans), max(e for _, e in spans)
    grid = np.arange(lo, hi, 0.5) + 0.25  # integer-day events -> exact midpoint rule on half-day cells
    brute = np.mean([sum(s <= t < e for s, e in spans) for t in grid])
    assert k['wip']['time_avg'] == pytest.approx(brute) and k['wip']['relative_error'] < 1e-9


def test_known_answer_weekly_completions(toy):
    weekly = compute_kpis(replay(toy))['weekly_completions']
    assert weekly['series'] == {'2024-01-01': 1.0, '2024-01-08': 0.0, '2024-01-15': 0.0, '2024-01-22': 1.0}
    assert (weekly['n_weeks'], weekly['mean'], weekly['median'], weekly['min'], weekly['max']) == (4, 0.5, 0.5, 0.0, 1.0)


def test_role_parsing_from_labels():
    assert role_of('Declaration APPROVED by BUDGET OWNER') == 'BUDGET OWNER'
    assert role_of('Declaration REJECTED by MISSING') == 'MISSING'
    assert role_of('Request Payment') == NO_ROLE


# --- real cleaned log (integration) ------------------------------------------------------------------------------

def _evidence_hashes():
    paths = [*sorted((ROOT / 'outputs/reports/final').glob('*.*')),
             ROOT / 'outputs/reports/day7_8_split_summary.json', ROOT / 'outputs/reports/preprocessing_report.json']
    return {p.relative_to(ROOT).as_posix(): file_hash(p) for p in paths if p.is_file()}


@pytest.fixture(scope='module')
def real():
    before = (protected_hashes(ROOT), _evidence_hashes())
    events, provenance = load_verified_events(ROOT)
    cohorts = {d.cohort_id: build_cohort(d, events=events, provenance=provenance) for d in protocol_cohorts(ROOT)}
    kpis = {cid: compute_kpis(replay(c), include_series=False) for cid, c in cohorts.items()}
    return {'cohorts': cohorts, 'kpis': kpis, 'before': before, 'events': events, 'provenance': provenance}


def _independent(cohort_filter=None):
    """Independent pandas computation straight from the parquet file (no project code)."""
    frame = pd.read_parquet(ROOT / 'data/processed/domestic_declarations_cleaned.parquet')
    frame = frame.sort_values(['case:concept:name', 'time:timestamp', '_source_order'], kind='stable')
    grouped = frame.groupby('case:concept:name')
    span = (grouped['time:timestamp'].max() - grouped['time:timestamp'].min()).dt.total_seconds() / 86400
    if cohort_filter == 'completed':
        span = span[grouped['concept:name'].last().eq('Payment Handled')]
    elif cohort_filter is not None:
        span = span[grouped['time:timestamp'].min().ge(pd.Timestamp(cohort_filter))]
    return {'n': len(span), 'mean': span.mean(), 'median': span.median(),
            'share': (span > LONG_RUNNING_THRESHOLD_DAYS).mean(), 'p90': span.quantile(.9)}


@pytest.mark.integration
@pytest.mark.parametrize('cohort_id, cohort_filter, n', [('primary', None, 10_500),
                                                          ('secondary_a_completed', 'completed', 10_043),
                                                          ('secondary_b_temporal', 'cutoff', 4_143)])
def test_real_baseline_kpis_equal_independent_pandas(real, cohort_id, cohort_filter, n):
    if cohort_filter == 'cutoff':
        cohort_filter = temporal_cutoff(ROOT)
    expected = _independent(cohort_filter)
    k = real['kpis'][cohort_id]
    assert k['n_cases'] == expected['n'] == n == real['cohorts'][cohort_id].manifest.n_cases
    assert k['cycle_time_mean_days'] == expected['mean']
    assert k['cycle_time_median_days'] == expected['median']
    assert k['share_long_running'] == expected['share']
    assert k['cycle_time_p90_days'] == pytest.approx(expected['p90'], abs=1e-12)
    if cohort_id == 'primary':
        assert round(k['cycle_time_mean_days'], 2) == 11.53 and round(k['cycle_time_median_days'], 2) == 7.33


@pytest.mark.integration
def test_real_littles_law_and_baseline_identity(real):
    for cid, cohort in real['cohorts'].items():
        assert real['kpis'][cid]['wip']['relative_error'] < 1e-9
        assert traces_equal(replay(cohort), cohort.traces)
    primary = real['cohorts']['primary'].traces
    assert len(primary) == 56_437 and primary.path_group.notna().all()
    events = real['events']
    assert primary.ts.tolist() == events['time:timestamp'].tolist()  # same canonical order as the verified loader


@pytest.mark.integration
def test_real_secondary_b_cutoff_comes_from_split_metadata(real):
    metadata = json.loads((ROOT / 'outputs/reports/day7_8_split_summary.json').read_text(encoding='utf-8'))
    definition = real['cohorts']['secondary_b_temporal'].definition
    assert definition.start_on_or_after == metadata['validation_start'] == '2018-06-27T09:27:50+00:00'
    assert definition.cutoff_source.endswith(':validation_start')


@pytest.mark.integration
def test_real_manifest_hash_is_stable_across_runs(real):
    again = build_cohort(PRIMARY, events=real['events'], provenance=real['provenance'])
    assert again.manifest == real['cohorts']['primary'].manifest
    fresh = build_cohort(PRIMARY, root=ROOT)  # through the hash-verified loader end to end
    assert fresh.manifest == real['cohorts']['primary'].manifest
    assert fresh.manifest.source_sha256 == file_hash(ROOT / 'data/processed/domestic_declarations_cleaned.parquet')


@pytest.mark.integration
def test_real_raw_and_evidence_hashes_unchanged(real):
    assert (protected_hashes(ROOT), _evidence_hashes()) == real['before']


@pytest.mark.integration
def test_saved_baseline_outputs_reproduce(real):
    folder = ROOT / 'outputs/reports/final/simulation'
    if not (folder / 'baseline_kpis.json').exists():
        pytest.skip('Run scripts/run_baseline_replay.py first')
    saved = json.loads((folder / 'baseline_kpis.json').read_text(encoding='utf-8'))
    manifest = json.loads((folder / 'cohort_manifest.json').read_text(encoding='utf-8'))
    assert [m['case_ids_sha256'] for m in manifest['cohorts']] == \
        [c.manifest.case_ids_sha256 for c in real['cohorts'].values()]
    for cid, k in real['kpis'].items():
        for key in ('n_cases', 'cycle_time_mean_days', 'cycle_time_median_days', 'share_long_running',
                    'rework_rate', 'events_per_case_mean', 'completed_within_30d'):
            assert saved['cohorts'][cid][key] == k[key]
        assert saved['cohorts'][cid]['wip']['time_avg'] == k['wip']['time_avg']


def test_script_refuses_to_overwrite_changed_output(tmp_path):
    spec = importlib.util.spec_from_file_location('run_baseline_replay', ROOT / 'scripts/run_baseline_replay.py')
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    path = tmp_path / 'x.json'
    assert script._write(path, {'a': 1}, overwrite=False) == 'written'
    assert script._write(path, {'a': 1}, overwrite=False) == 'unchanged'
    with pytest.raises(SystemExit):
        script._write(path, {'a': 2}, overwrite=False)
    assert script._write(path, {'a': 2}, overwrite=True) == 'written'
