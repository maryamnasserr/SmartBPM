"""Phase 3: change operators O1 scale_gap, O2 remove_rework, O3 stub (docs/simulation/SIMULATION_PROTOCOL.md §5).

Known-answer tests on synthetic logs, invariants on random logs, the keyed/nested selection of O2, and integration
checks on the real cleaned log. Nothing here reads ML features, labels, predictions or the locked test partition.
"""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartbpm.simulation.change_operators import (NEW_VARIANT_ID, O1_ID, O2_ID, O3_ID, ROBUSTNESS_SEEDS,
                                                  SELECTION_SEED, NotExecutable, RemoveRework, ScaleGap,
                                                  case_uniform, not_executable, relation_mask, remove_rework,
                                                  rework_selection, scale_gap, skip_activity)
from smartbpm.simulation.common import protected_hashes
from smartbpm.simulation.replay_cohort import PRIMARY, TRACE_COLUMNS, build_cohort, load_verified_events
from smartbpm.simulation.replay_metrics import compute_kpis
from smartbpm.simulation.trace_replay import replay

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp('2024-01-01T00:00:00Z')
SUB, APP, REJ, PAY = 'Submit by EMPLOYEE', 'Approve by ADMIN', 'Reject by ADMIN', 'Payment Handled'
TOY = {'c1': [(SUB, 0), (APP, 2), (PAY, 4)],
       'c2': [(SUB, 1), (REJ, 2), (SUB, 5), (PAY, 21)],
       'c3': [(SUB, 3), (APP, 3.5)],
       'c4': [(SUB, 10)]}


def log(cases, unit='D'):
    rows, order = [], 0
    for case, events in cases.items():
        for activity, offset in events:
            rows.append({'case:concept:name': case, 'concept:name': activity, 'org:resource': 'STAFF MEMBER',
                         'time:timestamp': T0 + pd.Timedelta(offset, unit=unit), '_source_order': order})
            order += 1
    return pd.DataFrame(rows)


def cohort(cases, unit='D'):
    return build_cohort(PRIMARY, events=log(cases, unit))


def by_case(traces):
    return {c: g.reset_index(drop=True) for c, g in traces[TRACE_COLUMNS].groupby('case_id', sort=True)}


def days(traces, case):
    rows = traces.loc[traces.case_id.eq(case)]
    return [((t - T0).total_seconds() / 86400) for t in rows.ts]


def spans(traces):
    g = traces.groupby('case_id').ts
    return g.max() - g.min()


@pytest.fixture
def toy():
    return cohort(TOY)


# --- O1 known answers ----------------------------------------------------------------------------------------------
def test_o1_known_answer_shifts_later_events_and_leaves_other_cases_identical(toy):
    out, affected = scale_gap(toy.traces, (SUB, APP), -0.5)
    assert affected == ('c1', 'c3')
    assert days(out, 'c1') == [0, 1, 3]          # gap 2 d -> 1 d; Payment keeps its own 2-day gap
    assert days(out, 'c3') == [3, 3.25]           # 12 h -> 6 h
    base = by_case(toy.traces)
    for case in ('c2', 'c4'):                     # no SUB -> APP relation: identical in every column
        assert by_case(out)[case].equals(base[case])
    assert out.loc[out.case_id.eq('c1'), 'gap_hours'].tolist() == pytest.approx([np.nan, 24.0, 48.0], nan_ok=True)
    assert out.ts.dtype == toy.traces.ts.dtype and list(out.columns) == TRACE_COLUMNS
    assert out.loc[out.case_id.eq('c1'), 'variant_id'].tolist() == base['c1'].variant_id.tolist()  # same sequence


def test_o1_every_occurrence_in_a_case_and_round_half_even():
    # Nanosecond gaps: SUB->APP occurs twice in one case (3 ns and 5 ns); r = -0.5 gives 1.5 -> 2 and 2.5 -> 2.
    c = cohort({'x': [(SUB, 0), (APP, 3), (REJ, 10), (SUB, 20), (APP, 25), (PAY, 26)]}, unit='ns')
    out, affected = scale_gap(c.traces, (SUB, APP), -0.5)
    assert [(t - T0).value for t in out.ts] == [0, 2, 9, 19, 21, 22] and affected == ('x',)
    assert relation_mask(c.traces, SUB, APP).sum() == 2


def test_o1_identity_cases_and_input_not_mutated(toy):
    before = toy.traces.copy()
    for relation, r in [((SUB, APP), 0), (('absent', APP), -0.3), ((APP, SUB), -0.3)]:   # direction matters
        out, affected = scale_gap(toy.traces, relation, r)
        assert out.equals(toy.traces) and affected == ()
    out, _ = scale_gap(toy.traces, (SUB, APP), -0.3)
    out.loc[0, 'activity'] = 'mutated'            # the result is a copy, not a view of the input
    assert toy.traces.equals(before)


@pytest.mark.parametrize('bad', [-0.51, -1.0, 0.1, float('nan'), float('inf'), True, '0.2', None])
def test_o1_rejects_relative_change_outside_range(toy, bad):
    with pytest.raises(ValueError):
        scale_gap(toy.traces, (SUB, APP), bad)
    with pytest.raises(ValueError):
        ScaleGap(SUB, APP, bad)


@pytest.mark.parametrize('bad', [SUB, (SUB,), (SUB, APP, PAY), (SUB, 3), None])
def test_o1_rejects_malformed_relation(toy, bad):
    with pytest.raises(ValueError):
        scale_gap(toy.traces, bad, -0.2)


def test_o1_result_independent_of_row_order(toy):
    shuffled = toy.traces.sample(frac=1, random_state=7)
    a, ids_a = scale_gap(shuffled, (SUB, APP), -0.4)
    b, ids_b = scale_gap(toy.traces, (SUB, APP), -0.4)
    assert a.equals(b) and ids_a == ids_b


# --- O2 known answers ----------------------------------------------------------------------------------------------
def test_o2_known_answer_removes_the_loop_and_shifts_later_events(toy):
    out, affected = remove_rework(toy.traces, SUB, 1.0)
    assert affected == ('c2',)
    rows = out.loc[out.case_id.eq('c2')]
    assert rows.activity.tolist() == [SUB, PAY] and rows.pos.tolist() == [1, 2]   # events i+1..j = 2..3 removed
    assert days(out, 'c2') == [1, 17]            # Payment shifted by -(t_j - t_i) = -(5 - 1) d, keeps its 16-day gap
    assert rows.gap_hours.tolist()[1] == 384.0
    base = by_case(toy.traces)
    for case in ('c1', 'c3', 'c4'):              # X occurs once at most: not eligible, identical in every column
        assert by_case(out)[case].equals(base[case])


def test_o2_case_ending_with_the_target_ends_at_first_occurrence():
    c = cohort({'e': [(SUB, 0), (REJ, 2), (SUB, 3), (APP, 4), (SUB, 9)]})
    out, _ = remove_rework(c.traces, SUB, 1.0)
    assert out.activity.tolist() == [SUB] and days(out, 'e') == [0]
    selection = rework_selection(c.traces, SUB, 1.0)
    assert selection[['first_pos', 'last_pos', 'removable_days']].iloc[0].tolist() == [1, 5, 9.0]


def test_o2_three_occurrences_removes_everything_between_first_and_last():
    c = cohort({'m': [(SUB, 0), (REJ, 1), (SUB, 2), (REJ, 3), (SUB, 6), (APP, 8), (PAY, 10)]})
    out, _ = remove_rework(c.traces, SUB, 1.0)
    assert out.activity.tolist() == [SUB, APP, PAY] and days(out, 'm') == [0, 2, 4]


def test_o2_recomputes_variant_ids_against_the_input_variant_table():
    # 'w' becomes <SUB, PAY>, which is the recorded sequence of 'p' -> takes p's variant; 'n' becomes unseen -> NEW.
    c = cohort({'p': [(SUB, 0), (PAY, 1)], 'p2': [(SUB, 0), (PAY, 2)],
                'w': [(SUB, 0), (REJ, 1), (SUB, 2), (PAY, 3)],
                'n': [(SUB, 0), (APP, 1), (SUB, 2), (REJ, 3)]})
    out, affected = remove_rework(c.traces, SUB, 1.0)
    assert affected == ('n', 'w')
    first = out.drop_duplicates('case_id').set_index('case_id')
    base = c.traces.drop_duplicates('case_id').set_index('case_id')
    assert first.loc['w', 'variant_id'] == base.loc['p', 'variant_id'] != base.loc['w', 'variant_id']
    assert first.loc['w', 'variant_pooled'] == base.loc['p', 'variant_pooled']
    assert first.loc['n', ['variant_id', 'variant_pooled']].tolist() == [NEW_VARIANT_ID, NEW_VARIANT_ID]
    assert out.groupby('case_id').variant_id.nunique().eq(1).all()
    assert first.loc['w', 'is_complete'] and not first.loc['n', 'is_complete']


def test_o2_identity_cases_and_input_not_mutated(toy):
    before = toy.traces.copy()
    for target, s in [(SUB, 0), ('absent', 1.0), (PAY, 1.0)]:              # PAY is never repeated
        out, affected = remove_rework(toy.traces, target, s)
        assert out.equals(toy.traces) and affected == ()
    remove_rework(toy.traces, SUB, 1.0)
    assert toy.traces.equals(before)


@pytest.mark.parametrize('bad', [-0.1, 1.01, float('nan'), True, None])
def test_o2_rejects_invalid_share(toy, bad):
    with pytest.raises(ValueError):
        remove_rework(toy.traces, SUB, bad)
    with pytest.raises(ValueError):
        RemoveRework(SUB, bad)


@pytest.mark.parametrize('seed', [-1, 1.5, True, '52001'])
def test_o2_rejects_invalid_seed(toy, seed):
    with pytest.raises(ValueError):
        remove_rework(toy.traces, SUB, .5, seed)


# --- O2 keyed selection ----------------------------------------------------------------------------------------------
def test_case_uniform_matches_the_protocol_formula():
    for case in ('c1', 'declaration 86791', 'ÄÖü-7'):
        h = int.from_bytes(hashlib.sha256(case.encode('utf-8')).digest()[:8], 'big')
        expected = np.random.default_rng(np.random.SeedSequence([SELECTION_SEED, h])).random()
        assert case_uniform(case) == expected == case_uniform(case, SELECTION_SEED)
    assert case_uniform('c1', 52001) != case_uniform('c1', 52002)
    assert SELECTION_SEED == 52001 and ROBUSTNESS_SEEDS == tuple(range(52002, 52011))


def many_rework_cases(n, prefix='k'):
    return {f'{prefix}{i:05d}': [(SUB, 0), (REJ, 1), (SUB, 2 + i % 5), (PAY, 9)] for i in range(n)}


def test_o2_affected_set_at_03_is_subset_of_set_at_05():
    c = cohort(many_rework_cases(500))
    _, low = remove_rework(c.traces, SUB, 0.3)
    _, high = remove_rework(c.traces, SUB, 0.5)
    assert set(low) < set(high) and len(low) > 0


def test_o2_affected_sets_are_nested_in_s_and_close_to_s():
    c = cohort(many_rework_cases(2000))
    previous = set()
    for s in np.round(np.arange(0, 1.01, .1), 1):
        sel = rework_selection(c.traces, SUB, s)
        affected = set(sel.case_id[sel.affected])
        assert previous <= affected
        assert abs(len(affected) / 2000 - s) < 4 * np.sqrt(.25 / 2000)   # binomial, 4 sd
        previous = affected
    assert len(previous) == 2000


def test_o2_same_seed_identical_result_and_independent_of_row_order():
    full = cohort(many_rework_cases(300))
    a, ids_a = remove_rework(full.traces, SUB, .4, 52001)
    b, ids_b = remove_rework(full.traces, SUB, .4, 52001)
    assert a.equals(b) and ids_a == ids_b
    shuffled = full.traces.sample(frac=1, random_state=3)
    c, ids_c = remove_rework(shuffled, SUB, .4, 52001)
    assert c.equals(a) and ids_c == ids_a


def test_o2_selection_is_stable_across_cohorts():
    full = cohort(many_rework_cases(300))
    sub = cohort({k: v for k, v in many_rework_cases(300).items() if int(k[1:]) % 3 == 0})
    a = rework_selection(full.traces, SUB, .4).set_index('case_id')
    b = rework_selection(sub.traces, SUB, .4).set_index('case_id')
    assert a.loc[b.index, ['u', 'affected']].equals(b[['u', 'affected']])


def test_o2_seed_changes_selection_but_is_reproducible():
    c = cohort(many_rework_cases(400))
    one = rework_selection(c.traces, SUB, .5, 52001).affected
    assert one.equals(rework_selection(c.traces, SUB, .5, 52001).affected)
    assert not one.equals(rework_selection(c.traces, SUB, .5, 52002).affected)


# --- invariants on random logs --------------------------------------------------------------------------------------
def random_log(seed, n=120):
    rng = np.random.default_rng(seed)
    labels = [SUB, APP, REJ, PAY]
    cases = {}
    for i in range(n):
        length = int(rng.integers(1, 9))
        times = np.cumsum(np.r_[0, rng.exponential(2.0, length - 1)]) + rng.uniform(0, 30)
        cases[f'r{i:04d}'] = [(labels[int(rng.integers(0, 4))], float(t)) for t in np.round(times, 4)]
    return cohort(cases)


def assert_o2_shape(b, o, target):
    """Kept events = b[:i] + b[j:] where b[i-1] is the first and b[j-1] the last occurrence of the target;
    events after the loop keep their own recorded gaps, i.e. shift by -(t_j - t_i) (protocol §5)."""
    acts = b.activity.tolist()
    first = acts.index(target) + 1                        # 1-based position i
    last = len(acts) - acts[::-1].index(target)           # 1-based position j
    assert last > first and len(b) - len(o) == last - first
    expected = pd.concat([b.iloc[:first], b.iloc[last:]])
    assert o.activity.tolist() == expected.activity.tolist()
    assert o.resource.tolist() == expected.resource.tolist()
    assert o.ts.iloc[:first].equals(b.ts.iloc[:first])
    shift = b.ts.iloc[last - 1] - b.ts.iloc[first - 1]
    assert (o.ts.iloc[first:].reset_index(drop=True)
            .equals((b.ts.iloc[last:] - shift).reset_index(drop=True)))


OPERATORS = [ScaleGap(SUB, APP, -0.5), ScaleGap(REJ, SUB, -0.2), ScaleGap(APP, PAY, -0.01),
             RemoveRework(SUB, .5), RemoveRework(REJ, 1.0), RemoveRework(APP, .3, 52005)]


@pytest.mark.parametrize('seed', [1, 2, 3])
@pytest.mark.parametrize('operator', OPERATORS, ids=lambda o: f'{o.operator_id}')
def test_invariants(seed, operator):
    c = random_log(seed)
    result, affected = operator.apply(c.traces)
    base, out = by_case(c.traces), by_case(result)
    assert set(base) == set(out) and list(result.columns) == TRACE_COLUMNS
    if operator.operator_id == O1_ID:
        ordered = c.traces.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)
        expected = set(ordered.case_id[relation_mask(ordered, operator.source, operator.target)])
    else:
        sel = rework_selection(c.traces, operator.target, operator.share, operator.seed)
        expected = set(sel.case_id[sel.affected])
    assert set(affected) == expected and affected, 'test log must exercise the operator'
    for case in set(base) - expected:
        assert out[case].equals(base[case])                                   # unaffected: identical, all columns
    for case in expected:
        assert not out[case].equals(base[case])
    for case, b in base.items():
        o = out[case]
        assert o.ts.iloc[0] == b.ts.iloc[0]                                    # t_1 unchanged
        assert o.ts.iloc[-1] - o.ts.iloc[0] <= b.ts.iloc[-1] - b.ts.iloc[0]   # never lengthens
        assert o.ts.is_monotonic_increasing and o.pos.tolist() == list(range(1, len(o) + 1))
        gaps = (o.ts - o.ts.shift()).dt.total_seconds() / 3600
        assert gaps.equals(o.gap_hours)                                        # gap_hours recomputed
        if operator.operator_id == O1_ID:
            assert len(o) == len(b) and o.activity.tolist() == b.activity.tolist()
        elif len(o) < len(b):
            assert_o2_shape(b, o, operator.target)
        else:
            assert len(o) == len(b)                                            # O2 never adds events


@pytest.mark.parametrize('seed', [1, 2])
def test_replay_accepts_operators_and_keeps_unaffected_cases(seed):
    c = random_log(seed)
    for operator in OPERATORS:
        direct, replayed = by_case(operator(c.traces)), by_case(replay(c, operator))
        for case in direct:
            assert replayed[case].equals(direct[case])
        compute_kpis(replay(c, operator))   # KPI code runs on every scenario arm


def test_operators_are_pure_and_describe_themselves(toy):
    before = toy.traces.copy()
    for operator in OPERATORS:
        operator(toy.traces)
    assert toy.traces.equals(before)
    assert ScaleGap(SUB, APP, -.2).describe()['relation'] == f'{SUB} -> {APP}'
    d = RemoveRework(SUB, .3).describe()
    assert d['operator_id'] == O2_ID and d['seed'] == SELECTION_SEED and 'final successful' in d['assumption']


def test_o3_is_a_non_executable_stub(toy):
    before = toy.traces.copy()
    result = skip_activity(toy.traces, APP)
    assert isinstance(result, NotExecutable) and result == not_executable('no_operator', O3_ID, result.detail)
    assert result.reason_code == 'no_operator' and result.executable is False and result.operator_id == O3_ID
    assert toy.traces.equals(before)
    with pytest.raises(ValueError):
        not_executable('because')


# --- real log --------------------------------------------------------------------------------------------------------
REAL_SUB, REAL_ADM = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION'
REAL_RP, REAL_PH = 'Request Payment', 'Payment Handled'


@pytest.fixture(scope='module')
def real():
    before = protected_hashes(ROOT)
    events, provenance = load_verified_events(ROOT)
    return {'cohort': build_cohort(PRIMARY, events=events, provenance=provenance), 'before': before}


def total_span_ns(traces):
    return int(spans(traces).dt.as_unit('ns').astype('int64').sum())


def mean_days(traces):
    return float(spans(traces).dt.total_seconds().mean() / 86_400)


@pytest.mark.integration
@pytest.mark.parametrize('target, s', [(REAL_ADM, 0.3), (REAL_SUB, 1.0)])
def test_real_o2_smoke(real, target, s, capsys):
    base = real['cohort'].traces
    selection = rework_selection(base, target, s)
    out, affected = remove_rework(base, target, s)
    assert set(affected) == set(selection.case_id[selection.affected]) and len(affected) > 0
    before, after = mean_days(base), mean_days(out)
    assert after <= before
    assert (spans(out).reindex(spans(base).index) <= spans(base)).all()
    with capsys.disabled():
        print(f'\n[O2 smoke] {target!r} s={s}: eligible={len(selection)} affected={len(affected)} '
              f'mean_days {before:.6f} -> {after:.6f}')


@pytest.mark.integration
def test_real_o1_known_answer_on_the_top_delay_relation(real):
    base = real['cohort'].traces
    out = replay(real['cohort'], ScaleGap(REAL_RP, REAL_PH, -0.2))
    ordered = base.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)
    mask = relation_mask(ordered, REAL_RP, REAL_PH)
    gaps = ordered.ts.dt.as_unit('ns').astype('int64').diff().to_numpy()[mask].astype(np.int64)
    expected = int((np.rint(gaps.astype(float) * 0.8).astype(np.int64) - gaps).sum())
    assert total_span_ns(out) - total_span_ns(base) == expected < 0
    assert ordered.case_id[mask].nunique() == 10_037 and len(out) == len(base)
    k = compute_kpis(out, include_series=False)
    assert k['wip']['relative_error'] < 1e-9 and k['events_per_case_mean'] == 56_437 / 10_500


@pytest.mark.integration
def test_real_o2_full_share_removes_all_eligible_rework(real):
    base = real['cohort'].traces
    selection = rework_selection(base, REAL_SUB, 1.0)
    assert len(selection) == 1_019 and selection.affected.all()
    out = replay(real['cohort'], RemoveRework(REAL_SUB, 1.0))
    removed_ns = int(((selection.t_last - selection.t_first).dt.as_unit('ns').astype('int64')).sum())
    assert total_span_ns(base) - total_span_ns(out) == removed_ns
    assert len(base) - len(out) == int((selection.last_pos - selection.first_pos).sum())
    assert compute_kpis(out, include_series=False)['wip']['relative_error'] < 1e-9


@pytest.mark.integration
def test_real_o2_selection_seed_52001_is_nested_and_reproducible(real):
    base = real['cohort'].traces
    shares = [rework_selection(base, REAL_SUB, s) for s in (.1, .3, 1.0)]
    sets = [set(sel.case_id[sel.affected]) for sel in shares]
    assert sets[0] <= sets[1] <= sets[2] and len(sets[2]) == 1_019
    assert abs(len(sets[1]) / 1_019 - .3) < 4 * np.sqrt(.21 / 1_019)
    again = rework_selection(base, REAL_SUB, .3)
    assert again.affected.equals(shares[1].affected)


@pytest.mark.integration
def test_real_protected_hashes_unchanged(real):
    for operator in (ScaleGap(REAL_RP, REAL_PH, -0.5), RemoveRework(REAL_SUB, .3)):
        replay(real['cohort'], operator)
    assert protected_hashes(ROOT) == real['before']
