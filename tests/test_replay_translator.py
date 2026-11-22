"""Phase 4: recommendation -> trace-replay operator translator (docs/simulation/SIMULATION_PROTOCOL.md §6).

Synthetic cohorts and isolated temporary databases only. No AI call, no network, no ML partition.
"""
from copy import deepcopy
import hashlib
import importlib.util
import math
from pathlib import Path
import sqlite3

import pandas as pd
import pytest

from test_recommendations import FakeAdapter, adapter_config, completion, package  # noqa: F401 (fixture)
from smartbpm import interventions_catalog as catalogue
from smartbpm.recommendation_llm import LLMClient, LLMConfig
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort
from smartbpm.simulation_interventions import (NOT_APPROVED, REASON_CODES, REPLAY_SELECTION_SEED, approval_gate,
                                               approved_specs, map_to_operator, operator_units, relation_pool,
                                               rework_pool, to_operator_spec)

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp('2024-01-01T00:00:00Z')
# 40 cases repeat Review (eligible pool 40; relations Review->Check, Check->Review in 40 cases);
# 10 cases Start->Review (relation pool 10, Start occurs once); 5 cases repeat Audit (pool 5).
SHAPES = ([['Review', 'Check', 'Review', 'End']] * 40 + [['Start', 'Review', 'End']] * 10
          + [['Audit', 'Audit', 'End']] * 5)


def synthetic_log(shapes=SHAPES):
    rows = []
    for number, shape in enumerate(shapes):
        for position, activity in enumerate(shape):
            rows.append({'case:concept:name': f'case{number:03d}', 'concept:name': activity,
                         'time:timestamp': T0 + pd.Timedelta(days=number, hours=6 * position),
                         'org:resource': 'STAFF MEMBER', '_source_order': len(rows)})
    return pd.DataFrame(rows)


@pytest.fixture(scope='module')
def cohort():
    return build_cohort(PRIMARY, events=synthetic_log())


def record(kind='repeat_probability_adjustment', activities=('Review',), changes=(-0.1, -0.2), *,
           status='approved', reviewer='Test reviewer', mock=False, rid='GEN-test-REC-1'):
    names = ['conservative', 'moderate']
    return {'recommendation_id': rid, 'review_status': status, 'reviewer': reviewer,
            'legacy_approval': status == 'approved' and not reviewer.strip(),
            'generation': {'metadata': {'mock': mock}},
            'content': {'intervention_type': kind, 'affected_activities': list(activities),
                        'target_activity': activities[-1],
                        'proposed_scenarios': [{'name': n, 'relative_change': c} for n, c in zip(names, changes)]}}


GAP = 'observed_gap_scale_adjustment'
REPEAT = 'repeat_probability_adjustment'


# --- catalogue mapping -------------------------------------------------------------------------------------------

def test_every_catalogue_type_has_a_replay_operator():
    assert {t: catalogue.replay_operator(t) for t in catalogue.types()} == {REPEAT: 'O2', GAP: 'O1'}
    assert catalogue.replay_operator('skip_activity') is None and catalogue.replay_operator(None) is None
    assert catalogue.REPLAY_MIN_POOL_CASES == 30 and REASON_CODES == (
        'no_operator', 'target_absent', 'magnitude_out_of_range', 'pool_too_small')


def test_protocol_constants_match_protocol_text():
    text = (ROOT / 'docs/simulation/SIMULATION_PROTOCOL.md').read_text(encoding='utf-8')
    assert f'Selection seed (verdicts): **{REPLAY_SELECTION_SEED}**' in text
    assert f'fewer than {catalogue.REPLAY_MIN_POOL_CASES} eligible cases' in text


def test_repeat_maps_to_o2_with_share_abs_r(cohort):
    spec = to_operator_spec(record(REPEAT, ['Review'], (-0.1, -0.35)), cohort, 'moderate')
    assert spec['executable'] is True and spec['operator'] == 'O2'
    assert spec['params'] == {'target': 'Review', 's': 0.35, 'seed': REPLAY_SELECTION_SEED}
    assert spec['mapping_version'] == catalogue.REPLAY_MAPPING_VERSION
    assert spec['pool_cases'] == 40 and spec['approval_status'] == 'approved' and 'reason' not in spec


def test_gap_maps_to_o1_with_r(cohort):
    spec = to_operator_spec(record(GAP, ['Review', 'Check']), cohort, 'conservative')
    assert spec['executable'] is True and spec['operator'] == 'O1'
    assert spec['params'] == {'source': 'Review', 'target': 'Check', 'r': -0.1}
    assert spec['pool_cases'] == 40


@pytest.mark.parametrize('kind,activities', [('skip_activity', ['Review']), ('unknown', ['Review', 'Check']),
                                             (None, ['Review']), (GAP, ['Check']), (REPEAT, [])])
def test_unknown_or_unmappable_is_no_operator(cohort, kind, activities):
    rec = record(kind, ['x'], (-0.2,))
    rec['content']['affected_activities'] = activities
    spec = to_operator_spec(rec, cohort)
    assert spec['executable'] is False and spec['reason'] == 'no_operator'
    assert 'operator' not in spec and 'params' not in spec


@pytest.mark.parametrize('kind,activities', [(REPEAT, ['Nowhere']), (REPEAT, ['Start']),  # Start never repeats
                                             (GAP, ['End', 'Start']), (GAP, ['Review', 'Nowhere'])])
def test_absent_target_is_target_absent(cohort, kind, activities):
    spec = to_operator_spec(record(kind, activities, (-0.2,)), cohort)
    assert spec['executable'] is False and spec['reason'] == 'target_absent' and spec['pool_cases'] == 0
    assert 'params' not in spec


@pytest.mark.parametrize('kind,activities,change', [
    (GAP, ['Review', 'Check'], -0.6), (GAP, ['Review', 'Check'], 0), (GAP, ['Review', 'Check'], 0.1),
    (GAP, ['Review', 'Check'], float('nan')), (GAP, ['Review', 'Check'], True), (GAP, ['Review', 'Check'], '-0.2'),
    (REPEAT, ['Review'], 0), (REPEAT, ['Review'], 0.3), (REPEAT, ['Review'], -1.2),
    (REPEAT, ['Review'], float('-inf')), (REPEAT, ['Review'], None)])
def test_out_of_range_magnitude(cohort, kind, activities, change):
    spec = to_operator_spec(record(kind, activities, (change,)), cohort)
    assert spec['executable'] is False and spec['reason'] == 'magnitude_out_of_range' and 'params' not in spec


@pytest.mark.parametrize('kind,activities,change', [(GAP, ['Review', 'Check'], -0.5), (REPEAT, ['Review'], -1.0)])
def test_boundary_magnitudes_are_executable(cohort, kind, activities, change):
    assert to_operator_spec(record(kind, activities, (change,)), cohort)['executable'] is True


@pytest.mark.parametrize('kind,activities,pool', [(REPEAT, ['Audit'], 5), (GAP, ['Start', 'Review'], 10)])
def test_small_pool_is_pool_too_small(cohort, kind, activities, pool):
    spec = to_operator_spec(record(kind, activities, (-0.2,)), cohort)
    assert spec['executable'] is False and spec['reason'] == 'pool_too_small' and spec['pool_cases'] == pool


def test_reason_precedence_follows_protocol_order(cohort):
    assert to_operator_spec(record('x', ['Nowhere'], (9,)), cohort)['reason'] == 'no_operator'
    assert to_operator_spec(record(REPEAT, ['Nowhere'], (9,)), cohort)['reason'] == 'target_absent'
    assert to_operator_spec(record(REPEAT, ['Audit'], (9,)), cohort)['reason'] == 'magnitude_out_of_range'


def test_pools_count_cases_not_occurrences(cohort):
    assert rework_pool(cohort, 'Review') == 40 and rework_pool(cohort, 'Audit') == 5
    assert relation_pool(cohort, 'Audit', 'Audit') == 5 and relation_pool(cohort, 'Review', 'End') == 50
    # relation does not cross case boundaries: last 'End' of a case followed by the next case's first event
    assert relation_pool(cohort, 'End', 'Review') == 0 and relation_pool(cohort, 'End', 'Start') == 0
    assert rework_pool(cohort.traces, 'Review') == 40   # a bare trace table is accepted


# --- approval gate -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize('changes,expected', [
    (dict(status='pending'), 'pending'), (dict(status='rejected'), 'rejected'),
    (dict(mock=True), 'mock'), (dict(reviewer=''), 'legacy_blocked'), (dict(reviewer='   '), 'legacy_blocked')])
def test_unapproved_revoked_mock_or_reviewer_missing_never_get_an_executable_spec(cohort, changes, expected):
    for kind, activities in [(REPEAT, ['Review']), (GAP, ['Review', 'Check'])]:
        rec = record(kind, activities, **changes)
        assert map_to_operator(rec, cohort, 'conservative')['executable'] is True   # mappable in principle
        spec = to_operator_spec(rec, cohort, 'conservative')
        assert spec['executable'] is False and spec['reason'] == NOT_APPROVED
        assert spec['approval_status'] == expected and 'operator' not in spec and 'params' not in spec


def test_gate_fails_closed_without_provenance_and_keeps_mapping_reason(cohort):
    bare = record()
    bare.pop('generation')
    assert approval_gate(bare) == 'unknown_provenance'
    assert to_operator_spec(bare, cohort, 'conservative')['executable'] is False
    assert to_operator_spec(bare['content'], cohort, 'conservative')['reason'] == NOT_APPROVED
    # a non-mappable unapproved unit reports its mapping reason (the executability result)
    spec = to_operator_spec(record(REPEAT, ['Audit'], status='pending'), cohort, 'conservative')
    assert spec['reason'] == 'pool_too_small' and spec['approval_status'] == 'pending'


def test_repository_gate_live_approval_revocation_and_legacy(package, cohort, tmp_path):  # noqa: F811
    repo = RecommendationRepository(tmp_path / 'translator.sqlite3')
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)

    def current():
        return repo.recommendations()[0]

    rid = current()['recommendation_id']
    assert current()['content']['intervention_type'] == REPEAT
    assert to_operator_spec(current(), cohort, 'conservative')['reason'] == NOT_APPROVED          # pending
    repo.review(rid, 'approved', 'Isolated test review; evidence and assumptions inspected.', 'Test reviewer')
    spec = to_operator_spec(current(), cohort, 'conservative')
    assert spec['executable'] and spec['params'] == {'target': 'Review', 's': 0.1, 'seed': REPLAY_SELECTION_SEED}
    assert [s['simulation_ready'] for s in approved_specs(repo, engine=catalogue.entry(REPEAT)['engine'])] == [True]
    repo.review(rid, 'rejected', 'Test revocation')
    assert to_operator_spec(current(), cohort, 'conservative')['approval_status'] == 'rejected'
    repo.review(rid, 'approved', 'Approval without a reviewer name (legacy-style).')
    spec = to_operator_spec(current(), cohort, 'conservative')
    assert spec['executable'] is False and spec['approval_status'] == 'legacy_blocked'
    # existing gate unchanged: the same record is blocked there too
    assert [s['support_status'] for s in approved_specs(repo, engine=catalogue.entry(REPEAT)['engine'])] == \
        ['legacy_blocked']


# --- scenarios and determinism -----------------------------------------------------------------------------------

def test_scenario_selection_and_units(cohort):
    rec = record(REPEAT, ['Review'], (-0.1, -0.2))
    with pytest.raises(ValueError, match='Select a scenario'):
        to_operator_spec(rec, cohort)                      # two scenarios, none named
    with pytest.raises(ValueError, match='Select a scenario'):
        to_operator_spec(rec, cohort, 'invented')
    units = operator_units(rec, cohort)
    assert [(u['scenario'], u['params']['s']) for u in units] == [('conservative', 0.1), ('moderate', 0.2)]


def test_deterministic_pure_and_order_independent(cohort):
    rec = record(GAP, ['Review', 'Check'])
    before_rec, before_traces = deepcopy(rec), cohort.traces.copy()
    first = to_operator_spec(rec, cohort, 'moderate')
    assert to_operator_spec(rec, cohort, 'moderate') == first
    assert rec == before_rec
    pd.testing.assert_frame_equal(cohort.traces, before_traces)
    shuffled = cohort.traces.sample(frac=1, random_state=3)
    assert map_to_operator(rec, shuffled, 'moderate')['params'] == first['params']
    assert map_to_operator(rec, shuffled, 'moderate')['pool_cases'] == first['pool_cases']
    assert not math.isnan(first['relative_change'])


# --- read-only listing script ------------------------------------------------------------------------------------

def _script():
    spec = importlib.util.spec_from_file_location('list_executability', ROOT / 'scripts/list_executability.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_listing_script_is_read_only_and_excludes_mock(package, cohort, tmp_path):  # noqa: F811
    script = _script()
    prod = RecommendationRepository(tmp_path / script.DATABASES['production'])
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), prod)
    rid = prod.recommendations()[0]['recommendation_id']
    prod.review(rid, 'approved', 'Isolated test review; evidence and assumptions inspected.', 'Test reviewer')
    evaluation = RecommendationRepository(tmp_path / script.DATABASES['evaluation'])
    mock = LLMConfig(provider='mock', model='', max_tokens=2048, context_tokens=8192)
    generate_recommendations(package, LLMClient(mock), evaluation)
    paths = [tmp_path / p for p in script.DATABASES.values()]
    hashes = [_sha(p) for p in paths]

    report = script.rows(tmp_path, cohort)
    assert [_sha(p) for p in paths] == hashes
    assert [(r['recommendation_id'], r['database'], r['scenario'], r['runnable']) for r in report['rows']] == \
        [(rid, 'production', 'conservative', True), (rid, 'production', 'moderate', True)]
    assert report['rows'][0]['mapping'] == {'executable': True, 'operator': 'O2', 'pool_cases': 40,
                                            'params': {'target': 'Review', 's': 0.1, 'seed': REPLAY_SELECTION_SEED}}
    assert [e['database'] for e in report['excluded']] == ['evaluation']
    with pytest.raises(sqlite3.OperationalError, match='readonly'):
        script.ReadOnlyRepository(paths[0]).review(rid, 'rejected', 'must not be written')
    assert [_sha(p) for p in paths] == hashes
