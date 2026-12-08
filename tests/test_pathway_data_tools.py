"""S4: read-only data tools for LLM-B (synthetic log)."""
import json

import pandas as pd

from smartbpm.llm_providers import strict_schema
from smartbpm.pathway.data_tools import TOOL_DEFINITIONS, TOOL_NAMES, DataTools

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
T0 = pd.Timestamp('2018-01-01', tz='UTC')
PATHS = {'straight': [A, B, C, P], 'direct': [A, C, P], 'loop': [A, R, A, B, C, P]}
N = {'straight': 5, 'direct': 4, 'loop': 4}


def make_traces():
    rows = []
    for group, path in PATHS.items():
        for k in range(N[group]):
            ts = T0 + pd.Timedelta(days=k)
            for pos, activity in enumerate(path, start=1):
                if pos > 1:
                    ts += pd.Timedelta(hours=24)
                rows.append({'case_id': f'{group}-{k}', 'pos': pos, 'activity': activity, 'ts': ts,
                             'gap_hours': None if pos == 1 else 24.0, 'path_group': group, 'variant_id': group})
    return pd.DataFrame(rows)


def tools(ml=True, max_calls=8):
    traces = make_traces()
    cases = sorted(traces.case_id.unique())
    attrs = pd.DataFrame({'amount': [100 * (i + 1) for i in range(len(cases))]}, index=cases)
    flagged = [c for c in cases if c.startswith('loop')] if ml else None
    return DataTools.from_traces(traces, case_attributes=attrs, ml_flagged=flagged, n_min=3, max_calls=max_calls)


def test_definitions_match_methods_and_pass_strict_conversion():
    t = tools()
    for definition in TOOL_DEFINITIONS:
        assert callable(getattr(t, definition['name']))
        converted = strict_schema(definition['parameters'])
        assert converted['additionalProperties'] is False
        assert set(converted['required']) == set(definition['parameters']['properties'])
    assert len(set(TOOL_NAMES)) == len(TOOL_NAMES)


def test_activities_successors_and_edges():
    t = tools()
    acts = {a['activity']: a for a in t.list_activities()['activities']}
    assert acts[A] == {'activity': A, 'cases': 13, 'cases_repeating': 4}
    successors = t.next_steps(A)['successors']
    assert [s['activity'] for s in successors] == [B, C, R]
    assert successors[0]['cases'] == 9 and successors[0]['median_gap_hours'] == 24.0
    assert t.edge_stats(A, C)['cases'] == 4 and t.edge_stats(A, C)['enough_for_observed_timing']
    assert t.edge_stats(C, B)['cases'] == 0
    assert 'error' in t.edge_stats('Teleport', B)


def test_bypass_loop_path_and_variants():
    t = tools()
    bypass = t.bypass_stats(B)
    assert bypass['most_frequent_predecessor'] == A and bypass['most_frequent_successor'] == C
    assert bypass['cases_going_directly'] == 4
    loops = t.loop_stats(A)
    assert loops['cases_repeating'] == 4 and loops['median_days_first_to_last'] == 2.0
    assert t.path_cases(A, [A, C, P])['cases'] == 4
    paths = t.variant_lookup(contains=[B], excludes=None)
    assert paths['matching_cases'] == 9 and paths['paths'][0] == {'path': [A, B, C, P], 'cases': 5, 'median_days': 3.0}


def test_count_cases_attributes_and_ml():
    t = tools()
    small = t.count_cases({'contains': None, 'excludes': None, 'ml_flagged': None,
                           'attribute_filters': [{'name': 'amount', 'op': '<=', 'value': 500}]})
    assert small['cases'] == 5 and small['enough_cases']
    assert t.count_cases({'contains': [R], 'excludes': None, 'attribute_filters': None, 'ml_flagged': True})['cases'] == 4
    assert 'error' in t.count_cases({'contains': None, 'excludes': None, 'ml_flagged': None,
                                     'attribute_filters': [{'name': 'colour', 'op': '==', 'value': 'red'}]})
    summary = t.attribute_summary('amount')
    assert summary['cases'] == 13 and summary['min'] == 100 and summary['max'] == 1300
    assert t.ml_flag_stats()['flagged_cases'] == 4
    assert tools(ml=False).ml_flag_stats()['available'] is False
    assert 'error' in tools(ml=False).count_cases({'contains': None, 'excludes': None, 'attribute_filters': None,
                                                   'ml_flagged': True})


def test_dispatcher_budget_errors_and_provenance():
    t = tools(max_calls=3)
    assert 'activities' in t.call('list_activities', {})
    assert 'error' in t.call('drop_table', {})
    assert 'error' in t.call('edge_stats', {'source': A})               # missing argument -> error, no exception
    assert 'budget' in t.call('list_activities', {})['error']
    assert [c['tool'] for c in t.calls] == ['list_activities', 'drop_table', 'edge_stats', 'list_activities']
    json.dumps(t.calls)                                                   # every answer is plain JSON


def test_answers_never_contain_case_ids():
    t = tools()
    text = json.dumps([t.call(name, args) for name, args in [
        ('list_activities', {}), ('next_steps', {'activity': A}), ('variant_lookup', {'contains': None, 'excludes': None}),
        ('count_cases', {'selector': {'contains': [R], 'excludes': None, 'attribute_filters': None, 'ml_flagged': None}}),
        ('ml_flag_stats', {})]])
    assert 'loop-0' not in text and 'straight-1' not in text
