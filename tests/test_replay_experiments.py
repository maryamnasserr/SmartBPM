"""Run B exploratory experiments: sensitivity sweep, O1/O2/combined comparison, lever ranking, later-period check,
lever eligibility, read-only store access, write-once storage and the page's robustness area.

Synthetic logs and temporary folders unless marked `integration`. No AI call, no network, no ML partition.
"""
import hashlib
from pathlib import Path

import pytest

from test_comparative_replay import APP, REJ, SUB, Repository, intervention, rec, synthetic_log
from test_recommendations import FakeAdapter, adapter_config, completion, package  # noqa: F401 (fixture)
from smartbpm import ui_comparative as page
from smartbpm.scenario_service import candidate_levers, read_only_records
from smartbpm.simulation import replay_experiments as x
from smartbpm.simulation import replay_store as store
from smartbpm.simulation.change_operators import RemoveRework, ScaleGap
from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort

ROOT = Path(__file__).resolve().parents[1]
WINDOW = ('2024-01-01', '2024-04-01')


@pytest.fixture(scope='module')
def population():
    return build_cohort(PRIMARY, events=synthetic_log())


def lever(operator, status=x.APPROVED, rid='GEN-a-REC-1'):
    return x.Lever(intervention(operator, rid), status, (rid,), 'store')


# --- sensitivity sweep -----------------------------------------------------------------------------------------------
def test_o1_sweep_known_answers_and_recommended_setting(population):
    sweep = x.sensitivity_sweep(population, intervention(ScaleGap(SUB, APP, -0.25)), replications=50)
    assert sweep['operator'] == 'O1' and sweep['seeds'] == [] and sweep['exploratory']
    assert [r['magnitude'] for r in sweep['rows']] == [-0.1, -0.2, -0.25, -0.3, -0.4, -0.5]  # recommended added
    for row in sweep['rows']:   # 75 of 80 cases contain SUB->APP once with a 10 h gap
        assert row['delta_mean_days'] == pytest.approx(75 * 10 * row['magnitude'] / 24 / 80)
        assert row['affected_cases'] == 75
    assert [r['recommended'] for r in sweep['rows']].count(True) == 1
    assert sweep['axis'].startswith('gap reduction')


def test_o2_sweep_covers_shares_and_seeds_and_is_reproducible(population):
    item = intervention(RemoveRework(SUB, 0.3))
    sweep = x.sensitivity_sweep(population, item, seeds=(52001, 52002), replications=50)
    assert len(sweep['rows']) == 10 * 2 and sweep['seeds'] == [52001, 52002]
    assert sweep['axis'] == "sensitivity to the recommendation's proposed magnitude (share of eligible cases changed)"
    full = [r for r in sweep['rows'] if r['magnitude'] == 1.0]
    assert {r['affected_cases'] for r in full} == {35}   # s = 1 changes every eligible case, whatever the seed
    assert all(r['mean_days_saved_per_affected_case'] == pytest.approx(70 / 24) for r in sweep['rows']
               if r['affected_cases'])
    assert sweep == x.sensitivity_sweep(population, item, seeds=(52001, 52002), replications=50)


def test_stability_statement_distinguishes_stable_from_setting_dependent():
    def row(m, code, d=-1.0, recommended=False):
        return {'magnitude': m, 'verdict': code, 'delta_mean_days': d, 'recommended': recommended}
    stable = x.stability([row(0.1, 'immaterial'), row(0.3, 'immaterial', recommended=True)])
    assert stable['stable'] and stable['statement'].startswith('Stable')
    mixed = x.stability([row(0.1, 'not_supported', 0.0), row(0.3, 'immaterial', recommended=True),
                         row(1.0, 'supported')])
    assert not mixed['stable'] and mixed['same_verdict_as_recommended'] == 1
    assert mixed['statement'].startswith('Depends on the settings') and mixed['effect_never_positive']
    assert not x.stability([row(0.1, 'x', 0.5, True)])['effect_never_positive']


# --- O1 / O2 / combined ----------------------------------------------------------------------------------------------
def test_combined_is_additive_when_the_levers_remove_different_time(population):
    o2 = lever(RemoveRework(SUB, 1.0), rid='GEN-a-REC-1')
    o1 = lever(ScaleGap(SUB, APP, -0.5), rid='GEN-b-REC-1')
    result = x.compare_levers(population, [o2], [o1], replications=50)
    assert result['available'] and not result['exploratory']
    assert result['additivity']['kind'] == 'additive'
    assert result['additivity']['overlapping_cases'] == 35   # same cases touched, different recorded time removed
    assert set(result['arms']) == {'O2 only', 'O1 only', 'Combined'}


def test_combined_is_diminishing_when_both_levers_act_on_the_same_time(population):
    o2 = lever(RemoveRework(SUB, 1.0), rid='GEN-a-REC-1')
    o1 = lever(ScaleGap(REJ, SUB, -0.5), x.EXPLORATORY_PENDING, rid='GEN-b-REC-1')   # the loop gap O2 removes
    result = x.compare_levers(population, [o2], [o1], replications=50)
    arms = result['arms']
    assert arms['Combined']['delta_mean_days'] == pytest.approx(arms['O2 only']['delta_mean_days'])
    assert result['additivity']['kind'] == 'diminishing (sub-additive)'
    assert result['additivity']['interaction_days'] == pytest.approx(-arms['O1 only']['delta_mean_days'])
    assert result['exploratory'] and x.EXPLORATORY_PENDING in result['evidence_status']


def test_comparison_is_unavailable_without_both_operators(population):
    result = x.compare_levers(population, [lever(RemoveRework(SUB, 1.0))], [])
    assert not result['available'] and 'No applicable O1 lever' in result['reason']


# --- lever ranking ---------------------------------------------------------------------------------------------------
def test_ranking_rule_and_visible_inputs(population):
    levers = [lever(ScaleGap(SUB, APP, -0.1), x.EXPLORATORY_PENDING, 'GEN-b-REC-1'),
              lever(RemoveRework(SUB, 1.0), rid='GEN-a-REC-1')]
    ranking = x.rank_levers(population, levers, replications=50)
    assert ranking['informative'] and ranking['exploratory'] and ranking['rule'] == x.RANKING_RULE
    reductions = [r['reduction_days'] for r in ranking['rows']]
    assert reductions == sorted(reductions, reverse=True) and [r['rank'] for r in ranking['rows']] == [1, 2]
    assert ranking['rows'][0]['lever'].startswith('O2')   # 35 x 70 h beats 75 x 1 h
    assert {'affected_cases', 'reduction_hours', 'relative_reduction_percent', 'mean_days_saved_per_affected_case',
            'evidence_status', 'stability'} <= set(ranking['rows'][0])


def test_ranking_with_fewer_than_two_levers_is_not_informative(population):
    one = x.rank_levers(population, [lever(RemoveRework(SUB, 1.0))], replications=50)
    assert not one['informative'] and one['statement'].startswith('Not informative') and len(one['rows']) == 1
    assert not x.rank_levers(population, [], replications=50)['informative']


# --- later-period check ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize('scope', ['full_log', 'cases_containing:Submit', None])
def test_later_period_check_refuses_in_sample_evidence(scope):
    item = intervention(RemoveRework(SUB, 0.3))
    item = type(item)(item.recommendation_id, item.scenario, item.operator, item.title, {'evidence_scope': scope})
    check = x.later_period_check([item], WINDOW, cutoff='2024-03-01')
    assert check['status'] == 'not_meaningful' and check['reason'].startswith('Not meaningful: in-sample evidence')
    assert check['log_window'] == list(WINDOW)
    assert ('not recorded' in check['reason']) == (scope is None)
    assert x.later_period_check([], WINDOW)['reason'] == 'No intervention applied; nothing to check.'


# --- lever eligibility and read-only stores -----------------------------------------------------------------------
def test_candidate_levers_exclude_mock_rejected_and_nameless_approvals(population):
    legacy = rec('GEN-legacy-REC-1', reviewer='')
    legacy['legacy_approval'] = True
    production = [rec('GEN-ok-REC-1', change=-0.5), rec('GEN-rej-REC-1', status='rejected'),
                  rec('GEN-mock-REC-1', mock=True), legacy, rec('GEN-absent-REC-1', target='Nowhere')]
    exploratory = [rec('GEN-pend-REC-1', status='pending', change=-0.5),          # same change as GEN-ok
                   rec('GEN-other-REC-1', status='pending', change=-0.2),
                   rec('GEN-evalok-REC-1', change=-0.4)]                            # approved, but eval store
    levers, excluded = candidate_levers([('prod.sqlite3', 'production', production),
                                         ('eval.sqlite3', 'exploratory', exploratory)], population)
    reasons = {e['recommendation_id']: e['reason'] for e in excluded}
    assert reasons == {'GEN-rej-REC-1': 'rejected by the reviewer', 'GEN-mock-REC-1': 'mock (test) output: never evidence',
                       'GEN-legacy-REC-1': 'approval without a reviewer name: re-review required',
                       'GEN-absent-REC-1': 'target_absent'}
    by_ids = {lev.recommendation_ids: lev for lev in levers}
    merged = by_ids[('GEN-ok-REC-1', 'GEN-pend-REC-1')]
    assert merged.primary and merged.intervention.recommendation_id == 'GEN-ok-REC-1'
    assert by_ids[('GEN-other-REC-1',)].evidence_status == x.EXPLORATORY_PENDING
    assert by_ids[('GEN-evalok-REC-1',)].evidence_status == 'approved in the exploratory store (exploratory)'
    assert [lev.primary for lev in levers].count(True) == 1


def test_read_only_records_never_touch_the_original(tmp_path, package):
    from smartbpm.recommendation_llm import LLMClient
    from smartbpm.recommendation_repository import RecommendationRepository
    from smartbpm.recommendation_service import generate_recommendations
    path = tmp_path / 'store.sqlite3'
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])),
                             RecommendationRepository(path))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    records = read_only_records(path)
    assert len(records) == 1 and hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert read_only_records(tmp_path / 'missing.sqlite3') == []


# --- suite, storage and reproducibility ------------------------------------------------------------------------------
def test_suite_keeps_primary_ranking_honest_and_is_reproducible(population):
    applied = [intervention(RemoveRework(SUB, 0.5), 'GEN-ok-REC-1')]
    levers, _ = candidate_levers([('prod', 'production', [rec('GEN-ok-REC-1')]),
                                  ('eval', 'exploratory', [rec('GEN-p-REC-1', status='pending', change=-0.2)])],
                                 population)
    suite = x.robustness_suite(population, applied, levers, [], WINDOW, o2_seeds=(52001,), replications=50)
    assert set(suite) == {'sensitivity', 'lever_comparison', 'ranking_primary', 'ranking_all', 'later_period'}
    assert not suite['ranking_primary']['informative'] and suite['ranking_all']['informative']
    assert not suite['lever_comparison']['available'] and suite['later_period']['status'] == 'not_meaningful'
    assert suite == x.robustness_suite(population, applied, levers, [], WINDOW, o2_seeds=(52001,), replications=50)


def test_experiments_are_write_once_and_newest_is_loaded(population, tmp_path, monkeypatch):
    monkeypatch.setenv('SMARTBPM_COMPARATIVE_STORE', str(tmp_path / 'store'))
    key = store.experiment_key('sensitivity', {'a': 1})
    first = store.save_experiment(tmp_path, 'exploratory', 'sensitivity', key, population, {'labels': []}, {'v': 1})
    second = store.save_experiment(tmp_path, 'exploratory', 'sensitivity', key, population, {'labels': []}, {'v': 2})
    runs = sorted((tmp_path / 'store/exploratory/sensitivity' / key).iterdir())
    assert len(runs) == 2 and first['run_id'] != second['run_id']   # the earlier run is kept
    assert first['run_id'].startswith('00001-') and second['run_id'].startswith('00002-')
    assert store.load_experiment(tmp_path, 'exploratory', 'sensitivity', key)['result']['v'] == 2
    for value in range(3, 8):   # many saves within the same second: the newest is still exact
        store.save_experiment(tmp_path, 'exploratory', 'sensitivity', key, population, {'labels': []}, {'v': value})
        assert store.load_experiment(tmp_path, 'exploratory', 'sensitivity', key)['result']['v'] == value
    meta = first
    for field in ('experiment_id', 'saved_at', 'code', 'protocol_version', 'provisional_parameters', 'cohort'):
        assert field in meta
    assert meta['cohort']['case_ids_sha256'] == population.manifest.case_ids_sha256
    assert (tmp_path / 'store' / meta['cohort']['case_file']).exists()
    assert set(meta['code']) == {'git_commit', 'uncommitted_changes'}
    with pytest.raises(ValueError):
        store.experiment_key('unknown_kind', {})


def test_page_frames_and_seed_helper(population):
    sweep = x.sensitivity_sweep(population, intervention(RemoveRework(SUB, 0.3)), seeds=(52001,), replications=20)
    frame = page.sweep_frame(sweep)
    assert frame['Recommended setting'].tolist().count('⭐') == 1 and frame['Setting'].iloc[0] == '10%'
    ranking = x.rank_levers(population, [lever(RemoveRework(SUB, 1.0))], replications=20)
    assert 'Stability across the sweep' in page.ranking_frame(ranking).columns
    assert page.robustness_seeds(3) == (52001, 52002, 52003) and page.robustness_seeds(1) == (52001,)


@pytest.mark.integration
def test_page_robustness_area_runs_and_reloads(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_COMPARATIVE_STORE', str(tmp_path / 'store'))
    target = 'Declaration APPROVED by ADMINISTRATION'
    repository = Repository([rec('GEN-ok-REC-1', target=target, change=-0.3),
                             rec('GEN-pending-REC-1', status='pending', target=target)])
    monkeypatch.setattr(page, 'repository_for', lambda root: repository)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=900).run()
    app.radio(key='navigation').set_value('Simulation & Comparison').run()
    app.button(key='cmp_run_baseline').click().run()
    app.number_input(key='cmp_replications').set_value(200).run()
    app.button(key='cmp_run_improved').click().run()
    assert not app.exception and not app.error
    app.number_input(key='cmp_rb_seeds').set_value(1).run()
    app.button(key='cmp_rb_run').click().run()
    assert not app.exception and not app.error
    text = ' '.join(m.value for m in app.markdown)
    assert 'A. Sensitivity of the applied change' in text and 'D. Later-period robustness check' in text
    assert any('Not meaningful: in-sample evidence' in i.value for i in app.info)
    assert any('No applicable O1 lever' in i.value for i in app.info)
    for kind in ('sensitivity', 'lever_comparison', 'lever_ranking', 'later_period'):
        assert list((tmp_path / 'store/exploratory' / kind).glob('*/*/result.json')), kind
    assert not (tmp_path / 'store/primary').exists()   # nothing exploratory is written as primary
    fresh = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=900).run()
    fresh.radio(key='navigation').set_value('Simulation & Comparison').run()
    fresh.number_input(key='cmp_replications').set_value(200).run()
    fresh.number_input(key='cmp_rb_seeds').set_value(1).run()
    assert not fresh.exception
    assert any('Loaded the saved analysis' in c.value for c in fresh.caption)
