"""S2: Pathway Change Program schema, validator and the former operators as macros (synthetic log only)."""
import json

import pandas as pd
import pytest

from smartbpm.pathway import macros
from smartbpm.pathway.profile import LogProfile
from smartbpm.pathway.validator import ERROR_CODES, WARNING_CODES, validate_plan

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
PATHS = {'straight': [A, B, C, P], 'direct': [A, C, P], 'loop': [A, R, A, B, C, P]}
N_PER_PATH = {'straight': 5, 'direct': 4, 'loop': 4}


def make_traces():
    rows = []
    start = pd.Timestamp('2018-01-01')
    for group, path in PATHS.items():
        for k in range(N_PER_PATH[group]):
            case = f'{group}-{k}'
            ts = start + pd.Timedelta(days=k)
            for pos, activity in enumerate(path, start=1):
                gap = None if pos == 1 else 24.0 * pos
                if gap:
                    ts = ts + pd.Timedelta(hours=gap)
                rows.append({'case_id': case, 'pos': pos, 'activity': activity, 'ts': ts, 'gap_hours': gap,
                             'path_group': group, 'variant_id': f'V-{group}'})
    return pd.DataFrame(rows)


def make_profile(n_min=3, ml=True, attributes=True):
    traces = make_traces()
    cases = sorted(traces.case_id.unique())
    attrs = pd.DataFrame({'amount': [50 + 100 * i for i in range(len(cases))]}, index=cases) if attributes else None
    flagged = [c for c in cases if c.startswith('loop') or c.startswith('straight')] if ml else None
    return LogProfile.from_traces(traces, case_attributes=attrs, ml_flagged=flagged, n_min=n_min)


def plan(steps, applicability='applicable', **extra):
    base = {'recommendation_id': 'R1', 'plan_version': 1, 'parent_version': None, 'created_by': 'llm_b',
            'applicability': applicability, 'data_checks': [], 'case_selector': {'adoption_share': 1.0},
            'steps': steps, 'target_variant': [], 'assumptions': [], 'not_simulable_parts': [], 'fidelity_note': ''}
    base.update(extra)
    return base


def codes(issues):
    return [i.code for i in issues]


# --- profile ---------------------------------------------------------------------------------------------------------
def test_profile_counts_activities_edges_loops_and_paths():
    p = make_profile()
    assert p.n_cases == 13
    assert p.activity_cases[A] == 13 and p.repeat_cases == {A: 4}
    assert p.edge_cases(A, B) == 9 and p.edge_cases(A, C) == 4 and p.edge_cases(C, B) == 0
    assert p.bypass_cases(B) == ((A, C), 4)
    assert p.path_cases(A, [A, C, P]) == 4
    assert p.count_cases({'adoption_share': 1, 'contains': [R]}) == 4
    assert p.count_cases({'adoption_share': 1, 'attribute_filters': [{'name': 'amount', 'op': '<', 'value': 400}]}) == 4
    assert p.count_cases({'adoption_share': 1, 'ml_flagged': True}) == 9


# --- macros (former operators, tests/evaluation only) ---------------------------------------------------------------
@pytest.mark.parametrize('program, expected', [
    (macros.o1(A, B, -0.3), 'applicable'),
    (macros.o2(A, 0.5), 'applicable'),
    (macros.o5(A, 0.5, after=A), 'applicable_with_assumptions'),
    (macros.o4(macros.o1(A, B, -0.3)), 'applicable'),
    (macros.none(), 'no_change'),
])
def test_macros_validate(program, expected):
    report = validate_plan(program, make_profile())
    assert report.valid, report.to_dict()
    assert report.outcome_class == expected
    assert not [w for w in report.warnings if w.code == 'applicability_mismatch']


def test_o4_needs_ml_flags():
    report = validate_plan(macros.o4(macros.o2(A, 0.5)), make_profile(ml=False))
    assert codes(report.errors) == ['ml_flags_unavailable']


def test_macros_do_not_mutate_their_input():
    base = macros.o1(A, B, -0.2)
    macros.o4(base)
    assert 'ml_flagged' not in base['case_selector']


# --- free plans: outcome classes --------------------------------------------------------------------------------------
def test_free_plan_with_assumptions_and_control_warning():
    steps = [{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'},
             {'op': 'INSERT', 'activity': 'Automatic plausibility check', 'after': A, 'timing_source': 'assumed',
              'value_hours': 2, 'sweep_hours': [0, 2, 8], 'reason': 'new step, not in the log'}]
    selector = {'adoption_share': 1.0, 'attribute_filters': [{'name': 'amount', 'op': '<', 'value': 700}],
                'expected_cases': 7}
    report = validate_plan(plan(steps, 'applicable_with_assumptions', case_selector=selector), make_profile())
    assert report.valid, report.to_dict()
    assert report.outcome_class == 'applicable_with_assumptions'
    assert report.selected_cases == 7 and report.assumed_values == 1
    assert codes(report.warnings) == ['removes_control_activity']


def test_partly_executable_and_not_simulable_and_no_change():
    profile = make_profile()
    partly = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -0.4}], 'partly_executable',
                  not_simulable_parts=['train staff on the form'], created_by='human_edit')
    assert validate_plan(partly, profile).outcome_class == 'partly_executable'
    nothing = plan([], 'not_simulable', not_simulable_parts=['hire more staff'])
    assert validate_plan(nothing, profile).outcome_class == 'not_simulable'
    assert validate_plan(plan([], 'no_change'), profile).outcome_class == 'no_change'


def test_reroute_and_parallel_on_observed_paths():
    steps = [{'op': 'REROUTE', 'from_activity': A, 'to_path': [A, C, P]}]
    assert validate_plan(plan(steps), make_profile()).valid
    steps = [{'op': 'PARALLEL', 'first': B, 'second': C}]
    assert validate_plan(plan(steps), make_profile()).valid


def test_claimed_applicability_is_checked_not_trusted():
    report = validate_plan(plan([{'op': 'CUT_LOOP', 'activity': A, 'share': .5}], 'applicable_with_assumptions',
                                created_by='human_edit'), make_profile())
    assert report.outcome_class == 'applicable'
    assert codes(report.warnings) == ['magnitude_without_sweep', 'applicability_mismatch']


# --- errors (machine-readable, for the LLM-B repair loop and the UI) -----------------------------------------------
@pytest.mark.parametrize('steps, code', [
    ([{'op': 'CUT_LOOP', 'activity': 'Teleport', 'share': .5}], 'unknown_activity'),
    ([{'op': 'SCALE_GAP', 'source': C, 'target': B, 'relative_change': -.2}], 'unknown_relation'),
    ([{'op': 'CUT_LOOP', 'activity': B, 'share': .5}], 'pool_too_small'),
    ([{'op': 'INSERT', 'activity': 'Brand new step', 'after': A, 'timing_source': 'observed'}],
     'new_activity_needs_assumption'),
    ([{'op': 'INSERT', 'activity': 'Brand new step', 'after': A, 'timing_source': 'assumed', 'value_hours': 3,
       'sweep_hours': [3], 'reason': 'x'}], 'missing_assumption'),
    ([{'op': 'INSERT', 'activity': 'Brand new step', 'after': A, 'timing_source': 'assumed', 'value_hours': 3,
       'sweep_hours': [1, 3], 'reason': ' '}], 'missing_assumption'),
    ([{'op': 'REORDER', 'first': B, 'second': C}], 'unobserved_order'),
    ([{'op': 'REROUTE', 'from_activity': A, 'to_path': [A, B, P]}], 'unobserved_order'),
    ([{'op': 'REROUTE', 'from_activity': A, 'to_path': [B, C, P]}], 'inconsistent_plan'),
])
def test_step_errors(steps, code):
    report = validate_plan(plan(steps), make_profile())
    assert not report.valid and report.outcome_class == 'invalid'
    assert code in codes(report.errors)
    assert all(e.step == 0 for e in report.errors if e.code == code)


def test_observed_remove_needs_enough_direct_cases():
    report = validate_plan(plan([{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'}]), make_profile(n_min=5))
    assert 'pool_too_small' in codes(report.errors)


def test_inserted_activity_can_be_used_by_a_later_step():
    steps = [{'op': 'INSERT', 'activity': 'Check', 'after': A, 'timing_source': 'assumed', 'value_hours': 1,
              'sweep_hours': [0, 1], 'reason': 'new'},
             {'op': 'INSERT', 'activity': 'Notify', 'after': 'Check', 'timing_source': 'assumed', 'value_hours': 0,
              'sweep_hours': [0, 1], 'reason': 'new'}]
    assert validate_plan(plan(steps, 'applicable_with_assumptions'), make_profile()).valid


def test_selector_errors_and_mismatch_warning():
    profile = make_profile(n_min=5)
    small = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.2}],
                 case_selector={'adoption_share': 1, 'contains': [R]}, created_by='human_edit')
    assert codes(validate_plan(small, profile).errors) == ['selector_too_small']
    unknown = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.2}],
                   case_selector={'adoption_share': 1, 'path_groups': ['nope'], 'contains': [A],
                                  'attribute_filters': [{'name': 'colour', 'op': '==', 'value': 'red'}]},
                   created_by='human_edit')
    assert codes(validate_plan(unknown, make_profile()).errors).count('unknown_selector_value') == 2
    claim = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.2}],
                 case_selector={'adoption_share': 1, 'expected_cases': 40}, created_by='human_edit')
    assert 'expected_cases_mismatch' in codes(validate_plan(claim, make_profile()).warnings)


def test_schema_and_consistency_errors():
    profile = make_profile()
    bad = validate_plan(plan([{'op': 'TELEPORT', 'activity': A}]), profile)
    assert codes(bad.errors) == ['schema_invalid'] and bad.outcome_class == 'invalid'
    assert codes(validate_plan(plan([], 'applicable'), profile).errors) == ['inconsistent_plan']
    assert codes(validate_plan(plan([], 'not_simulable'), profile).errors) == ['inconsistent_plan']
    with_steps = plan([{'op': 'CUT_LOOP', 'activity': A, 'share': .5}], 'no_change')
    assert 'inconsistent_plan' in codes(validate_plan(with_steps, profile).errors)


def test_plan_versions_keep_parent_links():
    profile = make_profile()
    step = [{'op': 'CUT_LOOP', 'activity': A, 'share': .5}]
    assert validate_plan(plan(step, plan_version=2, parent_version=1, created_by='human_edit'), profile).valid
    assert codes(validate_plan(plan(step, plan_version=2, parent_version=None, created_by='human_edit'),
                               profile).errors) == ['bad_version']
    assert codes(validate_plan(plan(step, plan_version=2, parent_version=2, created_by='human_edit'),
                               profile).errors) == ['bad_version']


def test_report_is_json_and_every_code_is_documented():
    report = validate_plan(plan([{'op': 'CUT_LOOP', 'activity': 'Teleport', 'share': .5}]), make_profile())
    data = json.loads(json.dumps(report.to_dict()))
    assert data['valid'] is False and data['errors'][0]['code'] == 'unknown_activity'
    assert data['errors'][0]['message'] == ERROR_CODES['unknown_activity']
    assert set(ERROR_CODES).isdisjoint(WARNING_CODES)


def test_planner_magnitudes_must_be_swept_assumptions():
    profile = make_profile()
    bare = plan([{'op': 'CUT_LOOP', 'activity': A, 'share': .5}])
    assert codes(validate_plan(bare, profile).errors) == ['missing_assumption']          # created_by llm_b
    human = plan([{'op': 'CUT_LOOP', 'activity': A, 'share': .5}], created_by='human_edit')
    assert codes(validate_plan(human, profile).warnings) == ['magnitude_without_sweep']
    swept = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.5,
                   'sweep_values': [-.8, -.5, -.2], 'reason': 'automation speed unknown'}],
                 'applicable_with_assumptions')
    report = validate_plan(swept, profile)
    assert report.valid and report.outcome_class == 'applicable_with_assumptions' and report.assumed_values == 1
    half = plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.5, 'sweep_values': [-.5],
                  'reason': 'x'}], 'applicable_with_assumptions')
    assert codes(validate_plan(half, profile).errors) == ['missing_assumption']
