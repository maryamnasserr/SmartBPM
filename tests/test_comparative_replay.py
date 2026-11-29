"""Comparative what-if (current process vs AI-recommended process): selection, both arms, comparison, verdict,
validation checks, file store, approval-gated service, page helpers and the Streamlit page.

Synthetic logs and temporary folders unless marked `integration` (real cleaned log, read-only). No AI call, no
network, no ML partition. Results written by the page go to a temporary SMARTBPM_COMPARATIVE_STORE.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartbpm.simulation import replay_evaluation as ev
from smartbpm.simulation import replay_store as store
from smartbpm.simulation.change_operators import RemoveRework, ScaleGap
from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort, load_verified_events
from smartbpm.simulation.replay_metrics import compute_kpis
from smartbpm.simulation.replay_selection import (plain_path, select_cases, selected_case_table, selection_table,
                                                  variant_catalogue)
from smartbpm.simulation.trace_replay import replay, traces_equal
from smartbpm.scenario_service import replay_interventions, replay_units, run_recommended_replay
from smartbpm import ui_comparative as page

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp('2024-01-01T00:00:00Z')
SUB, APP, REJ, PAY = 'Submit', 'Approve', 'Reject', 'Payment Handled'
# 40 straight-through cases (gap SUB->APP = 10 h), 35 cases with one rejection loop, 5 single-event cases.
STRAIGHT = [SUB, APP, PAY]
LOOP = [SUB, REJ, SUB, APP, PAY]


def synthetic_log():
    rows = []
    shapes = [STRAIGHT] * 40 + [LOOP] * 35 + [[SUB]] * 5
    for number, shape in enumerate(shapes):
        offsets = {3: [0, 10, 30], 5: [0, 20, 70, 80, 100], 1: [0]}[len(shape)]
        for position, (activity, hours) in enumerate(zip(shape, offsets)):
            rows.append({'case:concept:name': f'case{number:03d}', 'concept:name': activity,
                         'time:timestamp': T0 + pd.Timedelta(days=number, hours=hours),
                         'org:resource': 'STAFF MEMBER', '_source_order': len(rows)})
    return pd.DataFrame(rows)


@pytest.fixture(scope='module')
def events():
    return synthetic_log()


@pytest.fixture(scope='module')
def population(events):
    return build_cohort(PRIMARY, events=events)


def intervention(operator, rid='GEN-x-REC-1', scenario='conservative'):
    return ev.Intervention(rid, scenario, operator, 'Test change')


# --- variant catalogue and case selection ------------------------------------------------------------------------
def test_variant_catalogue_lists_every_variant_with_counts(population):
    table = variant_catalogue(population)
    assert table.case_count.tolist() == [40, 35, 5] and table.case_count.sum() == population.manifest.n_cases
    assert table.n_steps.tolist() == [3, 5, 1] and table.has_repeat.tolist() == [False, True, False]
    assert table.mean_days.iloc[0] == pytest.approx(30 / 24)
    assert plain_path('["Submit", "Approve"]') == 'Submit → Approve'
    assert plain_path(['a', 'b', 'c', 'd'], limit=3).endswith('(+2 more)')


def test_selecting_every_case_reproduces_the_population_cohort(population):
    every = select_cases(population, list(population.variants.variant_id))
    assert every.manifest.case_ids_sha256 == population.manifest.case_ids_sha256
    assert traces_equal(every.traces, population.traces) and every.manifest.sample['all_population_cases']


def test_selection_is_reproducible_and_keyed_per_variant(population):
    ids = list(population.variants.variant_id)
    a = select_cases(population, ids[:2], 10, seed=7)
    b = select_cases(population, ids[:2], 10, seed=7)
    assert a.manifest.case_ids_sha256 == b.manifest.case_ids_sha256 and a.manifest.n_cases == 20
    other = select_cases(population, ids[:2], 10, seed=8)
    assert other.manifest.case_ids_sha256 != a.manifest.case_ids_sha256
    alone = set(select_cases(population, ids[:1], 10, seed=7).traces.case_id)
    assert alone <= set(a.traces.case_id)  # adding a variant never changes another variant's picks


def test_selection_copies_recorded_rows_and_never_duplicates(population):
    chosen = select_cases(population, ['V0002'], 12, seed=1)
    original = population.traces.loc[population.traces.case_id.isin(set(chosen.traces.case_id))]
    assert traces_equal(chosen.traces, original.reset_index(drop=True))
    assert chosen.traces.design_weight.eq(1).all() and not chosen.traces.duplicated(['case_id', 'pos']).any()
    assert selection_table(chosen).to_dict('records')[0] | {'path': None} == {
        'variant_id': 'V0002', 'population_cases': 35, 'selected_cases': 12, 'path': None}
    assert len(selected_case_table(chosen)) == 12
    assert select_cases(population, ['V0003'], 100).manifest.n_cases == 5  # smaller variant: all its cases


@pytest.mark.parametrize('variants, size, seed', [([], None, 1), (['V9999'], None, 1), (['V0001', 'V0001'], None, 1),
                                                  (['V0001'], 0, 1), (['V0001'], True, 1), (['V0001'], 2.5, 1),
                                                  (['V0001'], None, -1), (['V0001'], None, 1.0), ('V0001', None, 1)])
def test_selection_rejects_invalid_input(population, variants, size, seed):
    with pytest.raises(ValueError):
        select_cases(population, variants, size, seed)


# --- baseline arm ------------------------------------------------------------------------------------------------
def test_baseline_reproduces_history_and_passes_its_checks(population, events):
    result = ev.run_baseline(population, events)
    assert all(check['passed'] for check in result['checks']), result['checks']
    assert result['kpis']['cycle_time_mean_days'] == compute_kpis(population.traces)['cycle_time_mean_days']
    quality = result['parameters']['data_quality']
    assert quality['negative_gaps'] == 0 and quality['missing_timestamps'] == 0 and quality['single_event_cases'] == 5
    relation = next(r for r in result['parameters']['relations'] if (r['source'], r['target']) == (SUB, APP))
    assert relation['cases'] == 75 and relation['mean_hours'] == pytest.approx((40 * 10 + 35 * 10) / 75)
    assert 'activity_execution_time' in result['parameters']['definitions']


def test_baseline_check_detects_a_mismatching_event_log(population, events):
    shifted = events.copy()
    last_of_case000 = shifted.index[shifted['case:concept:name'].eq('case000')][-1]
    shifted.loc[last_of_case000, 'time:timestamp'] += pd.Timedelta(hours=1)
    check = ev.run_baseline(population, shifted)['checks'][-1]
    assert check['check'].startswith('Baseline matches') and check['passed'] is False
    assert ev.run_baseline(population)['checks'][-1]['passed'] is None  # skipped, not silently passed


# --- improved arm, comparison and known answers -------------------------------------------------------------------
def test_o1_known_answer_and_comparison_row(population):
    result = ev.run_comparison(population, [intervention(ScaleGap(SUB, APP, -0.5))], replications=200)
    rows = {r['metric']: r for r in result['comparison']}
    # 75 of 80 cases lose 5 h on SUBMIT->APPROVE (the loop cases' second SUB->APP gap is 10 h as well).
    assert rows['cycle_time_mean_days']['difference'] == pytest.approx(-75 * 5 / 24 / 80)
    assert rows['events_per_case_mean']['status'] == 'unchanged' and rows['rework_rate']['difference'] == 0
    assert rows['cycle_time_mean_days']['status'] == 'improved'
    assert rows['cycle_time_mean_days']['percent_change'] == pytest.approx(
        100 * rows['cycle_time_mean_days']['difference'] / rows['cycle_time_mean_days']['baseline'])
    assert result['combined_effect']['affected_cases'] == 75 and result['combined_effect']['events_removed'] == 0
    assert all(c['passed'] for c in result['checks']), result['checks']
    assert result['seed_robustness'] is None  # O1 is deterministic


def test_o2_known_answer_removes_the_loop_in_every_eligible_case(population):
    result = ev.run_comparison(population, [intervention(RemoveRework(SUB, 1.0))], replications=200)
    effect = result['combined_effect']
    assert effect['affected_cases'] == 35 and effect['events_removed'] == 35 * 2
    assert effect['elapsed_days_removed'] == pytest.approx(35 * 70 / 24)
    rows = {r['metric']: r for r in result['comparison']}
    assert rows['rework_rate']['improved'] == 0 and rows['rework_rate']['status'] == 'improved'
    assert all(c['passed'] for c in result['checks']), result['checks']
    changed = next(v for v in result['per_variant'] if v['variant_id'] == 'V0002')
    assert changed['affected_cases'] == 35 and changed['path_changed'] == 35
    assert len(result['seed_robustness']['runs']) == 9


def test_bootstrap_point_values_match_compute_kpis_and_are_reproducible(population):
    base = replay(population)
    improved, _ = ev.run_arm(population, [intervention(RemoveRework(SUB, 0.5))])
    boot = ev.paired_bootstrap(base, improved, 100, seed=3)
    kpis = compute_kpis(base)
    for key in ('cycle_time_mean_days', 'cycle_time_median_days', 'cycle_time_p90_days', 'share_long_running',
                'events_per_case_mean', 'events_per_case_p90', 'rework_rate', 'completed_share',
                'completed_within_14d', 'completed_within_30d'):
        assert boot[key]['baseline'] == pytest.approx(kpis[key], abs=1e-12), key
    assert boot == ev.paired_bootstrap(base, improved, 100, seed=3)
    assert boot != ev.paired_bootstrap(base, improved, 100, seed=4)
    low, high = boot['cycle_time_mean_days']['ci95']
    assert low <= boot['cycle_time_mean_days']['improved'] - boot['cycle_time_mean_days']['baseline'] <= high


def test_identity_change_gives_zero_differences_and_no_support(population):
    result = ev.run_comparison(population, [intervention(RemoveRework(SUB, 0.0))], replications=100)
    assert all(r['status'] == 'unchanged' for r in result['comparison'])
    assert all(r['ci95'] in (None, [0.0, 0.0]) for r in result['comparison'])
    assert result['verdict']['code'] == 'not_supported'


def test_both_arms_must_hold_the_same_cases(population):
    base = replay(population)
    with pytest.raises(ValueError, match='same cases'):
        ev.paired_bootstrap(base, base.loc[base.case_id.ne('case000')], 10)


def test_comparison_rejects_empty_or_duplicate_interventions(population):
    with pytest.raises(ValueError, match='at least one'):
        ev.run_comparison(population, [])
    twice = [intervention(RemoveRework(SUB, 0.5)), intervention(ScaleGap(SUB, APP, -0.1), scenario='moderate')]
    with pytest.raises(ValueError, match='at most once'):
        ev.run_comparison(population, twice)


def test_composed_interventions_apply_both_changes(population):
    both = [intervention(RemoveRework(SUB, 1.0), 'GEN-a-REC-1'), intervention(ScaleGap(SUB, APP, -0.5), 'GEN-b-REC-1')]
    result = ev.run_comparison(population, both, replications=100, robustness=False)
    alone = {i['recommendation_id']: i['delta_cycle_time_mean_days'] for i in result['isolated_effects']}
    combined = result['combined_effect']['delta_cycle_time_mean_days']
    assert combined == pytest.approx(alone['GEN-a-REC-1'] + alone['GEN-b-REC-1'])  # disjoint time removed
    assert all(c['passed'] for c in result['checks']) and result['composition_order'][0].startswith('GEN-a')


def test_comparison_checks_detect_a_lengthened_case(population):
    base = replay(population)
    bad = base.copy()
    last = bad.index[bad.case_id.eq('case000')][-1]
    bad.loc[last, 'ts'] += pd.Timedelta(days=1)
    checks = {c['check']: c['passed'] for c in ev.comparison_checks(
        population, base, bad, {'x': ('case000',)}, compute_kpis(bad), [])}
    assert checks['No case becomes longer'] is False and checks['Same start times in both scenarios'] is True


def test_comparison_row_directions_and_percent():
    assert ev.comparison_row('k', 'K', 'share', 'higher', 'reported', 0.5, 0.6)['status'] == 'improved'
    assert ev.comparison_row('k', 'K', 'days', 'lower', 'reported', 2.0, 3.0)['status'] == 'deteriorated'
    zero = ev.comparison_row('k', 'K', 'count', 'lower', 'reported', 0.0, 1.0)
    assert zero['percent_change'] is None and zero['difference'] == 1.0
    missing = ev.comparison_row('k', 'K', 'hours', 'lower', 'reported', float('nan'), 1.0)
    assert missing['baseline'] is None and missing['difference'] is None and missing['status'] == 'not_available'


def _rows(mean, share, guard=(-1.0, 0.0)):
    def row(key, diff, ci):
        return {'metric': key, 'label': key, 'difference': diff, 'ci95': list(ci)}
    return [row('cycle_time_mean_days', *mean), row('share_long_running', *share),
            row('events_per_case_mean', 0.0, guard), row('events_per_case_p90', 0.0, (0.0, 0.0)),
            row('rework_rate', 0.0, (0.0, 0.0))]


@pytest.mark.parametrize('mean, share, guard, code', [
    ((-0.6, (-0.8, -0.55)), (0.0, (-0.001, 0.001)), (-1, 0), 'supported'),
    ((-0.1, (-0.2, -0.05)), (0.0, (-0.001, 0.001)), (-1, 0), 'immaterial'),
    ((-0.1, (-0.2, 0.05)), (0.0, (-0.001, 0.001)), (-1, 0), 'not_supported'),
    ((0.2, (0.1, 0.3)), (-0.05, (-0.06, -0.04)), (-1, 0), 'not_supported'),
    ((-0.6, (-0.8, -0.55)), (0.0, (-0.001, 0.001)), (0.1, 0.2), 'not_supported_guardrail'),
])
def test_verdict_rules_in_protocol_order(mean, share, guard, code):
    assert ev.verdict(_rows(mean, share, guard), 1)['code'] == code
    assert ev.verdict([], 0)['code'] == 'no_intervention'


# --- file store --------------------------------------------------------------------------------------------------
def test_store_round_trip_and_reuse(population, tmp_path, monkeypatch):
    monkeypatch.setenv('SMARTBPM_COMPARATIVE_STORE', str(tmp_path / 'store'))
    assert store.load_baseline(tmp_path, population) is None
    key = store.save_baseline(tmp_path, population, ev.run_baseline(population))
    saved = store.load_baseline(tmp_path, population)
    assert saved['key'] == key and saved['kpis']['n_cases'] == 80
    assert (tmp_path / 'store/cohorts' / key / 'selected_cases.csv').exists()
    other = select_cases(population, ['V0001'])
    assert store.load_baseline(tmp_path, other) is None  # a different selection never reuses a result
    items = [intervention(RemoveRework(SUB, 0.5)).describe()]
    skey = store.experiment_key('comparison', {'items': items, 'replications': 100})
    assert skey != store.experiment_key('comparison', {'items': items, 'replications': 200})
    result = ev.run_comparison(population, [intervention(RemoveRework(SUB, 0.5))], replications=100)
    first = store.save_experiment(tmp_path, 'primary', 'comparison', skey, population, {'labels': ['x']}, result)
    loaded = store.load_experiment(tmp_path, 'primary', 'comparison', skey)
    assert loaded['result']['comparison'] == store.jsonable(result['comparison'])
    assert loaded['config']['experiment_id'] == first['experiment_id']
    assert loaded['config']['cohort']['case_file'] == f'cohorts/{key}/selected_cases.csv'
    assert store.list_experiments(tmp_path)[0]['experiment_id'] == first['experiment_id']
    run = tmp_path / 'store/primary/comparison' / skey / first['run_id']
    (run / 'result.json').write_text('{broken', encoding='utf-8')
    assert store.load_experiment(tmp_path, 'primary', 'comparison', skey) is None
    with pytest.raises(ValueError):
        store.load_experiment(tmp_path, 'primary', 'comparison', '../escape')
    with pytest.raises(ValueError):
        store.save_experiment(tmp_path, 'elsewhere', 'comparison', skey, population, {}, result)


def test_jsonable_replaces_non_finite_values():
    assert store.jsonable({'a': float('nan'), 'b': np.int64(2), 'c': (np.float64(1.5), np.bool_(True))}) == \
        {'a': None, 'b': 2, 'c': [1.5, True]}


# --- approval-gated service ----------------------------------------------------------------------------------------
def rec(rid, status='approved', reviewer='Reviewer', mock=False, target=SUB, change=-0.5):
    return {'recommendation_id': rid, 'review_status': status, 'reviewer': reviewer, 'legacy_approval': False,
            'review_history': [{'status': status, 'reviewer': reviewer}],
            'generation': {'metadata': {'mock': mock}},
            'content': {'title': 'Fewer resubmissions', 'intervention_type': 'repeat_probability_adjustment',
                        'affected_activities': [target], 'target_activity': target, 'evidence_ids': ['E1'],
                        'proposed_scenarios': [{'name': 'conservative', 'relative_change': change}]}}


class Repository:
    def __init__(self, records):
        self.records = records

    def recommendations(self):
        return self.records


def test_service_maps_every_unit_and_runs_only_approved(population):
    repository = Repository([rec('GEN-ok-REC-1'), rec('GEN-pending-REC-1', status='pending'),
                             rec('GEN-mock-REC-1', mock=True), rec('GEN-absent-REC-1', target='Nowhere')])
    units = {i['record']['recommendation_id']: i['units'][0] for i in replay_units(repository, population)}
    assert units['GEN-ok-REC-1']['executable'] and units['GEN-ok-REC-1']['params']['s'] == 0.5
    assert units['GEN-pending-REC-1']['reason'] == 'not_approved'
    assert units['GEN-mock-REC-1']['approval_status'] == 'mock'
    assert units['GEN-absent-REC-1']['reason'] == 'target_absent'
    for blocked in ('GEN-pending-REC-1', 'GEN-mock-REC-1', 'GEN-absent-REC-1', 'GEN-missing-REC-1'):
        with pytest.raises(ValueError):
            replay_interventions(repository, population, {blocked: 'conservative'})
    result = run_recommended_replay(repository, population, {'GEN-ok-REC-1': 'conservative'}, replications=100)
    assert result['interventions'][0]['provenance']['reviewer'] == 'Reviewer'
    assert all(c['passed'] for c in result['checks'])


def test_service_fails_when_approval_changes_during_the_run(population, monkeypatch):
    records = [rec('GEN-ok-REC-1')]
    repository = Repository(records)
    original = ev.run_comparison

    def revoke(*args, **kwargs):
        records[0] = rec('GEN-ok-REC-1', status='rejected')
        return original(*args, **kwargs)
    monkeypatch.setattr(ev, 'run_comparison', revoke)
    with pytest.raises(ValueError):
        run_recommended_replay(repository, population, {'GEN-ok-REC-1': 'conservative'}, replications=50)


# --- page helpers --------------------------------------------------------------------------------------------------
def test_page_formatting_helpers():
    assert page.format_value(0.2938, 'share') == '29.4%' and page.format_value(None, 'days') == '—'
    assert page.format_difference({'difference': -0.0768, 'unit': 'days'}) == '-0.077 days (-1.8 h)'
    assert page.format_difference({'difference': -0.0024, 'unit': 'share'}) == '-0.24 pp'
    assert page.format_interval({'ci95': [-0.003, -0.001], 'unit': 'share'}) == '-0.300 to -0.100 pp'
    assert page.status_text({'status': 'improved', 'interval_excludes_zero': False}).endswith('includes no change)')


def test_page_explains_interventions_and_reasons():
    o2 = {'operator': 'O2', 'params': {'target': 'Declaration SUBMITTED by EMPLOYEE', 's': 0.3, 'seed': 52001},
          'pool_cases': 1019}
    assert '30% of the 1,019' in page.intervention_text(o2) and 'Submitted by employee' in page.intervention_text(o2)
    o1 = {'operator': 'O1', 'params': {'source': 'Request Payment', 'target': 'Payment Handled', 'r': -0.1},
          'pool_cases': 10037}
    assert '10% shorter' in page.intervention_text(o1) and 'Payment requested' in page.intervention_text(o1)
    assert 'pending' in page.reason_text({'reason': 'not_approved', 'approval_status': 'pending'})
    assert '12 selected' in page.reason_text({'reason': 'pool_too_small', 'pool_cases': 12})


def test_page_tables_and_evaluation_from_a_real_result(population):
    repository = Repository([rec('GEN-ok-REC-1'), rec('GEN-pending-REC-1', status='pending')])
    items = replay_units(repository, population)
    result = store.jsonable(run_recommended_replay(repository, population, {'GEN-ok-REC-1': 'conservative'},
                                                   replications=100))
    frame = page.comparison_frame(result)
    assert {'Activity execution time', 'Resource utilisation'} <= set(frame.Metric)
    assert frame.columns.tolist()[:3] == ['Metric', page.CURRENT, page.IMPROVED]
    lines = page.evaluation_lines(result, items)
    assert lines['simulated'] == ['Fewer resubmissions (conservative)']
    assert len(lines['not_simulated']) == 1 and 'pending' in lines['not_simulated'][0]
    assert any(label.startswith('Cases with a repeated activity') for label in lines['improved'])
    assert len(page.unit_rows(items)) == 2


# --- real data (read-only) ------------------------------------------------------------------------------------------
@pytest.fixture(scope='module')
def real():
    try:
        events, provenance = load_verified_events(ROOT)
    except (OSError, ValueError, KeyError):
        pytest.skip('Verified cleaned log unavailable')
    return events, build_cohort(PRIMARY, events=events, provenance=provenance)


@pytest.mark.integration
def test_real_all_variant_selection_equals_the_protocol_primary_cohort(real):
    import json
    events, cohort = real
    every = select_cases(cohort, list(cohort.variants.variant_id))
    assert every.manifest.case_ids_sha256 == cohort.manifest.case_ids_sha256
    saved = json.loads((ROOT / 'outputs/reports/final/simulation/baseline_kpis.json').read_text(encoding='utf-8'))
    primary = saved['cohorts']['primary']
    result = ev.run_baseline(every, events)
    assert all(c['passed'] for c in result['checks']), result['checks']
    for key in ('n_cases', 'n_events', 'cycle_time_mean_days', 'cycle_time_median_days', 'share_long_running',
                'events_per_case_mean', 'rework_rate', 'completed_within_30d'):
        assert result['kpis'][key] == primary[key], key  # the Phase 2 saved baseline, exactly


@pytest.mark.integration
def test_real_approved_o2_unit_runs_and_passes_every_check(real):
    _, cohort = real
    item = intervention(RemoveRework('Declaration APPROVED by ADMINISTRATION', 0.3))
    result = ev.run_comparison(cohort, [item], replications=200, robustness=False)
    assert all(c['passed'] for c in result['checks']), result['checks']
    rows = {r['metric']: r for r in result['comparison']}
    assert rows['cycle_time_mean_days']['difference'] < 0 and rows['events_per_case_mean']['difference'] < 0
    assert result['combined_effect']['affected_cases'] == len(result['affected_case_ids'][item.key]) > 0


@pytest.mark.integration
def test_page_runs_both_scenarios_without_error(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_COMPARATIVE_STORE', str(tmp_path / 'store'))
    target = 'Declaration APPROVED by ADMINISTRATION'
    repository = Repository([rec('GEN-ok-REC-1', target=target, change=-0.3),
                             rec('GEN-pending-REC-1', status='pending', target=target)])
    monkeypatch.setattr(page, 'repository_for', lambda root: repository)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=600).run()
    app.radio(key='navigation').set_value('Simulation & Comparison').run()
    assert app.radio(key='section_Simulation & Comparison').value == 'Current vs AI-recommended'
    assert not app.exception and not app.error and any(t.value == page.PAGE_QUESTION for t in app.title)
    assert len(app.multiselect(key='cmp_variants').value) == 99   # default: every path (protocol primary cohort)
    app.multiselect(key='cmp_variants').set_value(['V0001', 'V0009', 'V0011']).run()
    app.button(key='cmp_run_baseline').click().run()
    assert not app.exception and not app.error
    assert any(s.value.startswith('Baseline validation: 5 of 5') for s in app.success)
    assert app.checkbox(key='cmp_use_GEN-ok-REC-1').value is True
    assert not app.button(key='cmp_run_improved').disabled
    app.number_input(key='cmp_replications').set_value(200).run()
    app.button(key='cmp_run_improved').click().run()
    assert not app.exception and not app.error
    assert [h.value for h in app.header][-2:] == ['4. Results', '5. Downloads and checks']
    assert any(s.value.startswith('Comparison validation: 8 of 8') for s in app.success)
    assert any(m.value.startswith('💡 **What this means:** The ') and 'changed declarations finish' in m.value
               for m in app.markdown)
    assert [m.label for m in app.metric][-9:-4] == ['Mean duration', 'Median duration', '90th percentile',
                                                    'Share > 11.1 days', 'Rework rate']
    assert any(b.label == 'Export full comparison result (JSON)' for b in app.get('download_button'))
    assert list((tmp_path / 'store/cohorts').glob('*/baseline.json'))
    # Variant selection + a repository outside the production location: an exploratory experiment.
    assert list((tmp_path / 'store/exploratory/comparison').glob('*/*/result.json'))
    assert not (tmp_path / 'store/primary').exists()


# --- audit run A: per-affected effect, store labelling, provisional parameters, verdict scope -----------------------
def test_effect_reports_the_change_on_affected_cases_only(population):
    result = ev.run_comparison(population, [intervention(RemoveRework(SUB, 1.0))], replications=50, robustness=False)
    effect = result['combined_effect']
    assert effect['mean_days_saved_per_affected_case'] == pytest.approx(70 / 24)   # each loop case loses 70 h
    assert effect['median_days_saved_per_affected_case'] == pytest.approx(70 / 24)
    assert effect['delta_cycle_time_mean_days'] == pytest.approx(-35 * 70 / 24 / 80)
    assert effect['affected_cases_with_unseen_path'] == 0   # SUB, APP, PAY is the recorded straight path
    text = page.affected_text(effect, 80)
    assert 'The 35 changed declarations finish on average 2.92 days earlier' in text and 'other 45' in text
    assert page.affected_text({'affected_cases': 0}, 80) == 'No declaration was changed.'


def test_o2_keeps_the_end_activity_even_when_the_target_is_the_last_step():
    # Target is the last step: O2 ends the case at the FIRST occurrence of the same activity (protocol §5),
    # so the end-activity label is preserved by construction; only the end time moves.
    shapes = {f'c{i:02d}': [SUB, REJ, SUB] for i in range(30)}
    rows = [{'case:concept:name': c, 'concept:name': a, 'time:timestamp': T0 + pd.Timedelta(hours=10 * k + i),
             'org:resource': 'STAFF MEMBER', '_source_order': 3 * i + k}
            for i, (c, seq) in enumerate(shapes.items()) for k, a in enumerate(seq)]
    cohort = build_cohort(PRIMARY, events=pd.DataFrame(rows))
    result = ev.run_comparison(cohort, [intervention(RemoveRework(SUB, 1.0))], replications=20, robustness=False)
    checks = {c['check']: c for c in result['checks']}
    assert checks['End activity preserved in changed cases']['passed'] is True
    assert result['combined_effect']['affected_cases'] == 30 and result['combined_effect']['events_removed'] == 60
    assert result['combined_effect']['mean_days_saved_per_affected_case'] == pytest.approx(20 / 24)


def test_verdict_scope_marks_selections_as_exploratory(population):
    item = [intervention(RemoveRework(SUB, 1.0))]
    full = ev.run_comparison(population, item, replications=50, robustness=False)['verdict']
    every = ev.run_comparison(select_cases(population, list(population.variants.variant_id)), item,
                              replications=50, robustness=False)['verdict']
    subset = ev.run_comparison(select_cases(population, ['V0001', 'V0002']), item, replications=50,
                               robustness=False)['verdict']
    assert full['primary_cohort'] and every['primary_cohort'] and not subset['primary_cohort']
    assert subset['cohort_scope'].startswith('exploratory selection')


def test_provisional_parameters_have_one_source_and_are_recorded(population):
    from smartbpm import interventions_catalog as catalogue
    from smartbpm import simulation_interventions as si
    from smartbpm.simulation import change_operators as co, replay_cohort as rc, replay_parameters as rp
    assert ev.MATERIALITY == {'cycle_time_mean_days': 0.5, 'share_long_running': 0.01}   # values unchanged
    assert (catalogue.REPLAY_MIN_POOL_CASES, co.SELECTION_SEED, si.REPLAY_SELECTION_SEED, rc.SAMPLE_SEED,
            ev.BOOTSTRAP_SEED, ev.BOOTSTRAP_REPLICATIONS) == (30, 52001, 52001, 51900, 51001, 1000)
    assert si.REASON_CODES is co.REASON_CODES and co.ROBUSTNESS_SEEDS == tuple(range(52002, 52011))
    assert {p['name'] for p in rp.metadata()['parameters']} >= {'materiality_cycle_time_days',
                                                                'materiality_long_running_share',
                                                                'min_affected_cases', 'o2_share', 'sample_seed',
                                                                'o2_selection_seed'}
    result = ev.run_comparison(population, [intervention(RemoveRework(SUB, 1.0))], replications=50, robustness=False)
    assert result['provisional_parameters']['thresholds_used'] == ev.MATERIALITY
    assert ev.run_baseline(population)['provisional_parameters'] == rp.metadata()
    protocol = (ROOT / rp.PROTOCOL).read_text(encoding='utf-8')
    assert 'delta_mean = 0.5 days' in protocol and 'delta_share = 1.0 percentage point' in protocol


def test_verdict_thresholds_are_configurable_without_changing_defaults():
    rows = _rows((-0.3, (-0.4, -0.2)), (0.0, (-0.001, 0.001)))
    assert ev.verdict(rows, 1)['code'] == 'immaterial'
    stricter = ev.verdict(rows, 1, {'cycle_time_mean_days': 0.25, 'share_long_running': 0.01})
    assert stricter['code'] == 'supported' and stricter['thresholds']['cycle_time_mean_days'] == 0.25
    # A point estimate beyond the threshold with a range touching zero is not a clear improvement.
    touching = _rows((-0.6, (-0.9, 0.0)), (0.0, (-0.001, 0.001)))
    assert ev.verdict(touching, 1)['code'] == 'not_supported'


def test_store_role_and_scenario_key_separate_production_from_exploratory(tmp_path):
    class Store:
        def __init__(self, path):
            self.path = path
    production = tmp_path / page.PRODUCTION_STORE
    assert page.store_role(tmp_path, Store(production)) == ('production', 'recommendations.sqlite3')
    assert page.store_role(tmp_path, Store(tmp_path / 'outputs/eval/eval_recommendations.sqlite3'))[0] == 'exploratory'
    assert page.store_role(tmp_path, Repository([]))[0] == 'exploratory'   # unknown location is never production
    keys = {store.experiment_key('comparison', {'store': {'role': r}}) for r in ('production', 'exploratory')}
    assert len(keys) == 2


def test_service_records_store_and_evidence_scope(population):
    class Stored(Repository):
        path = Path('outputs/eval/eval_recommendations.sqlite3')
    record = rec('GEN-ok-REC-1')
    record['generation']['package'] = {'scope': 'full_log'}
    item = replay_interventions(Stored([record]), population, {'GEN-ok-REC-1': 'conservative'})[0]
    assert item.provenance['recommendation_store'] == 'eval_recommendations.sqlite3'
    assert item.provenance['evidence_scope'] == 'full_log'
