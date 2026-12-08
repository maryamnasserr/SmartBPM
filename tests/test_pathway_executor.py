"""S3: executing Pathway Change Programs (synthetic log). Equivalence with O1/O2, exact fidelity, every primitive."""
import numpy as np
import pandas as pd
import pytest

from smartbpm.pathway import macros
from smartbpm.pathway.executor import (HOUR_NS, PathwayPool, PlanInvalid, PlanNotLocked, execute_plan, run_plan,
                                       sweep_points)
from smartbpm.simulation.change_operators import _ordered, remove_rework, scale_gap
from smartbpm.simulation.trace_replay import traces_equal

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
T0 = pd.Timestamp('2018-01-01', tz='UTC')
PATHS = {'straight': [A, B, C, P], 'direct': [A, C, P], 'loop': [A, R, A, B, C, P], 'swapped': [A, C, B, P]}


def build(case_events):
    rows = []
    for n, (case_id, events) in enumerate(case_events.items()):
        start = T0 + pd.Timedelta(days=n)
        for pos, (activity, hours) in enumerate(events, start=1):
            rows.append({'case_id': case_id, 'pos': pos, 'activity': activity, 'resource': f'R{pos}',
                         'ts': start + pd.Timedelta(hours=hours)})
    df = pd.DataFrame(rows)
    df['ts'] = df.ts.dt.as_unit('ns')
    df['gap_hours'] = df.groupby('case_id').ts.diff().dt.total_seconds() / 3600
    seq = df.groupby('case_id').activity.agg(tuple)
    ids = {s: f'V{i}' for i, s in enumerate(sorted(set(seq)))}
    df['variant_id'] = df.case_id.map(seq.map(ids))
    df['variant_pooled'] = df.variant_id
    df['path_group'] = 'g'
    df['start_ts'] = df.case_id.map(df.groupby('case_id').ts.first())
    df['is_complete'] = df.case_id.map(df.groupby('case_id').activity.last().eq(P))
    df['design_weight'] = 1.0
    return df


def make_traces(per_path=6):
    events = {}
    for group, path in PATHS.items():
        for k in range(per_path):
            hours, timeline = 0.0, []
            for pos, activity in enumerate(path):
                hours += 0 if pos == 0 else 10.0 + 7.0 * k + 3.0 * pos     # cases differ in speed
                timeline.append((activity, hours))
            events[f'{group}-{k}'] = timeline
    return build(events)


TR = make_traces()
POOL = PathwayPool(TR, n_min=3)


def plan(steps, selector=None, applicability='applicable'):
    return {'recommendation_id': 'R', 'plan_version': 1, 'parent_version': None, 'created_by': 'llm_b',
            'applicability': applicability, 'data_checks': [], 'case_selector': selector or {'adoption_share': 1.0},
            'steps': steps, 'target_variant': [], 'assumptions': [], 'not_simulable_parts': [], 'fidelity_note': ''}


def case(frame, case_id):
    part = frame.loc[frame.case_id == case_id]
    return list(part.activity), [int(x) for x in part.ts.astype('int64')]


# --- fidelity and equivalence with the former operators ---------------------------------------------------------------
def test_empty_plan_reproduces_the_log_exactly():
    run = execute_plan(TR, macros.none(), POOL)
    assert traces_equal(run.traces, _ordered(TR)) and run.affected == ()


@pytest.mark.parametrize('r', [-0.5, -0.3, -0.1])
def test_o1_macro_equals_old_operator(r):
    expected, affected = scale_gap(TR, (A, B), r)
    run = execute_plan(TR, macros.o1(A, B, r), POOL)
    assert traces_equal(run.traces, expected) and run.affected == affected


@pytest.mark.parametrize('share', [0.3, 0.6, 1.0])
def test_o2_macro_equals_old_operator(share):
    expected, affected = remove_rework(TR, A, share)
    run = execute_plan(TR, macros.o2(A, share), POOL)
    assert traces_equal(run.traces, expected) and run.affected == affected


def test_o5_macro_is_o2_plus_the_check_duration_on_every_case_with_the_first_step():
    o2 = execute_plan(TR, macros.o2(A, 1.0), POOL).traces
    o5 = execute_plan(TR, macros.o5(A, 1.0, after=A, check_hours=4.0), POOL).traces
    d2 = o2.groupby('case_id').ts.agg(lambda t: t.iloc[-1] - t.iloc[0])
    d5 = o5.groupby('case_id').ts.agg(lambda t: t.iloc[-1] - t.iloc[0])
    assert ((d5 - d2) == pd.Timedelta(hours=4)).all()
    assert (o5.groupby('case_id').size() - o2.groupby('case_id').size()).eq(1).all()
    assert (o5.activity == macros.CHECK_ACTIVITY).sum() == TR.case_id.nunique()


def test_o4_changes_only_flagged_cases_and_matches_o1_on_them():
    flagged = [c for c in TR.case_id.unique() if c.endswith(('-0', '-1', '-2'))]
    run = execute_plan(TR, macros.o4(macros.o1(A, B, -0.4)), POOL, ml_flagged=flagged)
    assert set(run.affected) <= set(flagged) and run.affected
    full, _ = scale_gap(TR, (A, B), -0.4)
    for c in run.affected:
        assert case(run.traces, c) == case(full, c)


# --- each primitive (hand-computed) ----------------------------------------------------------------------------------------
def test_remove_observed_takes_the_quantile_of_real_direct_gaps():
    run = execute_plan(TR, plan([{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'}]), POOL)
    acts, ts = case(run.traces, 'straight-3')
    old_acts, old_ts = case(TR, 'straight-3')
    q = POOL.quantile_of((old_ts[-1] - old_ts[0]) / HOUR_NS)
    expected_gap = np.quantile(POOL.edges[(A, C)], q)
    assert acts == [A, C, P]
    assert ts[1] - ts[0] == int(np.rint(expected_gap * HOUR_NS))
    assert ts[2] - ts[1] == old_ts[3] - old_ts[2]                     # later gaps keep their length


def test_remove_assumed_uses_the_value_and_sweep_overrides():
    step = {'op': 'REMOVE', 'activity': B, 'timing_source': 'assumed', 'value_hours': 5, 'sweep_hours': [1, 5],
            'reason': 'x'}
    for value, override in ((5, {}), (1, {0: 1})):
        run = execute_plan(TR, plan([step], applicability='applicable_with_assumptions'), POOL, overrides=override)
        _, ts = case(run.traces, 'straight-0')
        assert ts[1] - ts[0] == value * HOUR_NS


def test_insert_adds_a_step_and_shifts_everything_after_it():
    step = {'op': 'INSERT', 'activity': 'Plausibility check', 'after': A, 'timing_source': 'assumed',
            'value_hours': 2, 'sweep_hours': [0, 2], 'reason': 'new'}
    run = execute_plan(TR, plan([step], applicability='applicable_with_assumptions'), POOL)
    acts, ts = case(run.traces, 'direct-1')
    old_acts, old_ts = case(TR, 'direct-1')
    assert acts == [A, 'Plausibility check', C, P]
    assert ts[1] - ts[0] == 2 * HOUR_NS and ts[2] - ts[1] == old_ts[1] - old_ts[0]
    assert ts[-1] - old_ts[-1] == 2 * HOUR_NS
    assert run.traces.loc[run.traces.activity == 'Plausibility check', 'resource'].eq('SIMULATED').all()


def test_parallel_saves_the_shorter_of_the_two_gaps():
    run = execute_plan(TR, plan([{'op': 'PARALLEL', 'first': B, 'second': C}]), POOL)
    _, ts = case(run.traces, 'straight-2')
    _, old = case(TR, 'straight-2')
    saving = min(old[1] - old[0], old[2] - old[1])
    assert ts[2] == old[2] - saving and ts[1] == old[1] and ts[-1] == old[-1] - saving


def test_reorder_swaps_and_takes_gaps_from_cases_in_the_new_order():
    run = execute_plan(TR, plan([{'op': 'REORDER', 'first': B, 'second': C}]), POOL)
    acts, ts = case(run.traces, 'straight-4')
    _, old = case(TR, 'straight-4')
    q = POOL.quantile_of((old[-1] - old[0]) / HOUR_NS)
    assert acts == [A, C, B, P]
    assert ts[1] - ts[0] == int(np.rint(np.quantile(POOL.edges[(A, C)], q) * HOUR_NS))
    assert ts[2] - ts[1] == int(np.rint(np.quantile(POOL.edges[(C, B)], q) * HOUR_NS))
    assert ts[3] - ts[2] == old[3] - old[2]


def test_reroute_copies_a_real_path_and_its_gaps():
    run = execute_plan(TR, plan([{'op': 'REROUTE', 'from_activity': A, 'to_path': [A, C, P]}]), POOL)
    acts, ts = case(run.traces, 'straight-5')
    assert acts == [A, C, P]
    donors = POOL.reroute_donors(A, [A, C, P])
    assert (ts[1] - ts[0], ts[2] - ts[1]) in {tuple(int(g) for g in d[3]) for d in donors}
    assert 'direct-0' not in run.affected                              # already on that path


def test_prob_negative_moves_a_keyed_share_of_takers_away():
    step = {'op': 'PROB', 'source': A, 'target': B, 'relative_change': -0.5}
    run = execute_plan(TR, plan([step]), POOL)
    info = run.step_info[0]
    takers = sum(1 for c in TR.case_id.unique() if case(TR, c)[0][1] == B)
    assert info['changed'] + info['not_selected'] == takers and info['changed'] > 0
    for c in run.affected:
        assert case(run.traces, c)[0][1] != B
    assert execute_plan(TR, plan([step]), POOL).affected == run.affected          # reproducible


def test_cut_loop_without_enough_loops_does_nothing_and_says_why():
    run = execute_plan(TR, plan([{'op': 'CUT_LOOP', 'activity': B, 'share': 1.0}]), POOL)
    assert run.affected == () and run.step_info[0]['not_applicable'] == TR.case_id.nunique()


def test_pool_too_small_keeps_the_case_and_counts_the_reason():
    small = PathwayPool(TR, n_min=100)
    run = execute_plan(TR, plan([{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'}]), small)
    assert run.affected == () and run.step_info[0]['skipped']['pool_too_small'] > 0


# --- selection, contract, sweeps -------------------------------------------------------------------------------------
def test_adoption_share_is_keyed_nested_and_reproducible():
    def affected(share):
        sel = {'adoption_share': share}
        return set(execute_plan(TR, plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.3}],
                                         sel), POOL).affected)
    small, large = affected(.3), affected(.7)
    assert small <= large <= affected(1.0) and small == affected(.3)


def test_selector_by_activity_limits_the_changed_cases():
    sel = {'adoption_share': 1.0, 'contains': [R]}
    run = execute_plan(TR, plan([{'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.3}], sel), POOL)
    assert run.affected and all(c.startswith('loop') for c in run.affected)


def test_every_case_and_start_time_is_kept():
    steps = [{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'},
             {'op': 'REROUTE', 'from_activity': A, 'to_path': [A, C, P]}]
    run = execute_plan(TR, plan(steps), POOL)
    assert set(run.traces.case_id) == set(TR.case_id)
    assert run.traces.groupby('case_id').ts.min().equals(TR.groupby('case_id').ts.min())
    assert run.traces.groupby('case_id').ts.apply(lambda t: t.is_monotonic_increasing).all()


def test_sweep_points_are_one_at_a_time():
    p = macros.o5(A, .5, after=A, check_hours=4, sweep=(0, 4, 12))
    labels = [pt['overrides'] for pt in sweep_points(p)]
    assert labels == [{}, {1: 0}, {1: 12}]


# --- modes ------------------------------------------------------------------------------------------------------------
def test_run_plan_preview_evaluation_lock_and_invalid_plans():
    earlier, later = TR, make_traces(per_path=4)
    p = macros.o1(A, B, -.3)
    preview = run_plan(p, mode='preview', earlier_traces=earlier, n_min=3, bootstrap_replications=0)
    assert preview['mode'] == 'preview' and preview['points'][0]['affected_cases'] > 0
    assert preview['points'][0]['examples']
    with pytest.raises(PlanNotLocked):
        run_plan(p, mode='evaluation', earlier_traces=earlier, later_traces=later, n_min=3)
    done = run_plan(p, mode='evaluation', earlier_traces=earlier, later_traces=later, locked=True, n_min=3,
                    bootstrap_replications=50)
    assert done['n_cases'] == later.case_id.nunique() and 'verdict' in done['points'][0]
    with pytest.raises(PlanInvalid) as error:
        run_plan(plan([{'op': 'CUT_LOOP', 'activity': 'Teleport', 'share': .5}]), mode='preview',
                 earlier_traces=earlier, n_min=3)
    assert error.value.report.errors[0].code == 'unknown_activity'


def test_added_steps_are_reported_separately_and_not_counted_as_extra_events():
    earlier, later = TR, make_traces(per_path=4)
    p = macros.o5(A, 1.0, after=A, check_hours=4.0, sweep=(0, 4))
    out = run_plan(p, mode='evaluation', earlier_traces=earlier, later_traces=later, locked=True, n_min=3,
                   bootstrap_replications=50)
    point = out['points'][0]
    assert point['added_steps_total'] == later.case_id.nunique()
    assert point['added_steps_per_affected_case'] == 1.0
    assert 'caution' in point['verdict']
    events = {r['metric']: r for r in point['rows']}['events_per_case_mean']
    assert events['improved'] <= events['baseline']          # only the removed loops count, not the new check


def test_chosen_magnitudes_are_swept_like_assumed_durations():
    step = {'op': 'CUT_LOOP', 'activity': A, 'share': .5, 'sweep_values': [.25, .5, .75],
            'reason': 'share of resubmissions the new check could prevent is unknown'}
    p = plan([step], applicability='applicable_with_assumptions')
    assert [pt['overrides'] for pt in sweep_points(p)] == [{}, {0: .25}, {0: .75}]
    for share in (.25, .75):
        expected, affected = remove_rework(TR, A, share)
        run = execute_plan(TR, p, POOL, overrides={0: share})
        assert traces_equal(run.traces, expected) and run.affected == affected
