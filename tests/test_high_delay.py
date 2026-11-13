"""High-delay transitions: exact values on a hand-made toy log with known gaps."""
import math

import pandas as pd
import pytest

from smartbpm.process_mining import (HIGH_DELAY_COLUMNS, discover_transitions, gap_engine_reference,
                                     high_delay_transitions, parse_transition_label, transition_label)

T0 = pd.Timestamp('2020-01-01T00:00:00Z')


def toy_log(cases):
    """cases: {case_id: [(activity, hours_since_case_start), ...]} -> canonical event frame."""
    rows, order = [], 0
    for case, events in cases.items():
        for activity, hours in events:
            rows.append({'case:concept:name': case, 'concept:name': activity,
                         'time:timestamp': T0 + pd.Timedelta(hours=hours), 'org:resource': 'STAFF MEMBER',
                         '_source_order': order})
            order += 1
    frame = pd.DataFrame(rows, columns=['case:concept:name', 'concept:name', 'time:timestamp', 'org:resource', '_source_order'])
    frame['_source_order'] = frame['_source_order'].astype('int64')
    frame['time:timestamp'] = pd.to_datetime(frame['time:timestamp'], utc=True)
    return frame


# Gaps per transition (hours):
#   A -> B : 1, 2, 3, 10        (4 occurrences, 4 cases)  sum 16
#   B -> C : 5, 5, 5, 5         (4 occurrences, 4 cases)  sum 20
#   C -> A : 30                 (1 occurrence)            sum 30
#   C1: A B C ; C2: A B C ; C3: A B C ; C4: A B C A ; C5: single event (no transitions)
TOY = {
    'C1': [('A', 0), ('B', 1), ('C', 6)],
    'C2': [('A', 0), ('B', 2), ('C', 7)],
    'C3': [('A', 0), ('B', 3), ('C', 8)],
    'C4': [('A', 0), ('B', 10), ('C', 15), ('A', 45)],
    'C5': [('A', 0)],
}
TOTAL = 16 + 20 + 30


@pytest.fixture
def transitions():
    table, summary = discover_transitions(toy_log(TOY))
    assert summary['transition_occurrences'] == 9 and summary['cases'] == 5
    return table


def row(table, source, target):
    return table.loc[table.source.eq(source) & table.target.eq(target)].iloc[0]


def test_exact_statistics_and_shares(transitions):
    result = high_delay_transitions(transitions, min_frequency=1)
    assert list(result.columns) == HIGH_DELAY_COLUMNS
    ab = row(result, 'A', 'B')
    assert ab.transition == 'A → B'
    assert (ab.frequency, ab.case_count) == (4, 4)
    assert ab.mean_hours == pytest.approx(4.0) and ab.median_hours == pytest.approx(2.5)
    # pandas linear interpolation: sorted [1, 2, 3, 10], position 0.95 * 3 = 2.85 -> 3 + 0.85 * 7
    assert ab.p95_hours == pytest.approx(8.95)
    assert ab.total_delay_hours == pytest.approx(16.0)
    assert ab.delay_share_pct == pytest.approx(100 * 16 / TOTAL)
    bc, ca = row(result, 'B', 'C'), row(result, 'C', 'A')
    assert (bc.total_delay_hours, bc.p95_hours, bc.median_hours) == pytest.approx((20.0, 5.0, 5.0))
    assert (ca.total_delay_hours, ca.p95_hours, ca.case_count) == pytest.approx((30.0, 30.0, 1))
    assert result.delay_share_pct.sum() == pytest.approx(100.0)


def test_default_ranking_is_total_delay_and_p95_is_optional(transitions):
    by_total = high_delay_transitions(transitions, min_frequency=1)
    assert by_total.transition.tolist() == ['C → A', 'B → C', 'A → B']
    assert by_total['rank'].tolist() == [1, 2, 3]
    by_p95 = high_delay_transitions(transitions, rank_by='p95', min_frequency=1)
    assert by_p95.transition.tolist() == ['C → A', 'A → B', 'B → C']


def test_min_frequency_filter_keeps_share_denominator_over_all_transitions(transitions):
    result = high_delay_transitions(transitions, min_frequency=2)
    assert result.transition.tolist() == ['B → C', 'A → B']
    # The rare C -> A (30 h) is hidden, but the share still uses all recorded waiting (66 h).
    assert row(result, 'B', 'C').delay_share_pct == pytest.approx(100 * 20 / TOTAL)
    assert result.delay_share_pct.sum() == pytest.approx(100 * 36 / TOTAL)


def test_default_min_frequency_is_30_and_top_n(transitions):
    assert high_delay_transitions(transitions).empty  # no toy transition reaches 30 occurrences
    assert high_delay_transitions(transitions, min_frequency=1, top_n=2).transition.tolist() == ['C → A', 'B → C']


def test_empty_input_and_single_event_case():
    empty, _ = discover_transitions(toy_log({}))
    result = high_delay_transitions(empty, min_frequency=1)
    assert result.empty and list(result.columns) == HIGH_DELAY_COLUMNS
    single, summary = discover_transitions(toy_log({'S': [('A', 0)]}))
    assert summary['transition_occurrences'] == 0
    assert high_delay_transitions(single, min_frequency=1).empty


def test_ties_are_broken_by_frequency_then_name():
    # X -> Y: 2 occurrences of 3 h (sum 6); P -> Q: 3 occurrences of 2 h (sum 6); M -> N: 3 x 2 h (sum 6)
    log = toy_log({'1': [('X', 0), ('Y', 3)], '2': [('X', 0), ('Y', 3)],
                   '3': [('P', 0), ('Q', 2)], '4': [('P', 0), ('Q', 2)], '5': [('P', 0), ('Q', 2)],
                   '6': [('M', 0), ('N', 2)], '7': [('M', 0), ('N', 2)], '8': [('M', 0), ('N', 2)]})
    table, _ = discover_transitions(log)
    result = high_delay_transitions(table, min_frequency=1)
    assert result.total_delay_hours.tolist() == pytest.approx([6, 6, 6])
    assert result.transition.tolist() == ['M → N', 'P → Q', 'X → Y']


def test_all_zero_gaps_give_zero_share():
    table, _ = discover_transitions(toy_log({'1': [('A', 0), ('B', 0)], '2': [('A', 0), ('B', 0)]}))
    result = high_delay_transitions(table, min_frequency=1)
    assert result.delay_share_pct.tolist() == [0.0] and not math.isnan(result.total_delay_hours.iloc[0])


def test_invalid_arguments(transitions):
    for kwargs in ({'rank_by': 'median'}, {'min_frequency': 0}, {'top_n': 0}, {'min_frequency': 1.5}):
        with pytest.raises(ValueError):
            high_delay_transitions(transitions, **kwargs)


def test_transition_label_round_trip_and_gap_engine_reference():
    from smartbpm.simulation.gap_scenario import edge_positions
    label = transition_label('Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION')
    assert label == 'Declaration SUBMITTED by EMPLOYEE → Declaration APPROVED by ADMINISTRATION'
    assert parse_transition_label(label) == ('Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION')
    reference = gap_engine_reference(label)
    assert reference == {'source_activity': 'Declaration SUBMITTED by EMPLOYEE',
                         'target_activity': 'Declaration APPROVED by ADMINISTRATION'}
    # The gap engine locates exactly this directly-follows pair in a history.
    history = ['Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Payment Handled']
    assert edge_positions(history, reference['source_activity'], reference['target_activity']) == [0]
    for bad in ('A -> B', 'A → ', ' → B', 'A → B → C', 7):
        with pytest.raises(ValueError):
            parse_transition_label(bad)
    with pytest.raises(ValueError):
        transition_label('A → X', 'B')


def test_real_activity_names_never_contain_the_arrow():
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / 'data/processed/domestic_declarations_cleaned.parquet'
    if not path.exists():
        pytest.skip('Local dataset unavailable')
    names = pd.read_parquet(path, columns=['concept:name'])['concept:name'].unique()
    assert not any(' → ' in name for name in names)


def test_total_delay_equals_sum_of_case_spans(transitions):
    # Every recorded hour between a case's first and last event lies on exactly one transition:
    # C1..C4 spans are 6, 7, 8 and 45 hours; C5 (single event) contributes 0. Total 66 h.
    result = high_delay_transitions(transitions, min_frequency=1)
    assert result.total_delay_hours.sum() == pytest.approx(66.0)


def test_high_delay_row_calibrates_the_gap_engine_on_the_same_edge():
    """The 'A → B' label maps onto simulation.gap_scenario without any renaming beyond source/target."""
    from smartbpm.simulation.gap_scenario import fit_gap_model
    events = toy_log(TOY)
    table, _ = discover_transitions(events)
    row = high_delay_transitions(table, min_frequency=1).set_index('transition').loc['A → B']
    reference = gap_engine_reference('A → B')
    model = fit_gap_model(events, reference['source_activity'], reference['target_activity'], {'scope': 'toy'})
    assert (model['source_activity'], model['target_activity']) == ('A', 'B')
    assert model['edge_occurrences'] == row.frequency and model['affected_cases'] == row.case_count
    assert model['baseline_mean_gap_hours'] == pytest.approx(row.mean_hours)
    assert model['baseline_median_gap_hours'] == pytest.approx(row.median_hours)
