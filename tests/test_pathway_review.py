"""S8: plain-language views and reviewer edits used by the two-stage page (no Streamlit needed)."""
import pandas as pd
import pytest

from smartbpm.pathway import macros
from smartbpm.pathway.profile import LogProfile
from smartbpm.pathway.review import (assumption_rows, human_edit, issue_lines, parse_values, path_text, plain_step,
                                     result_rows, result_summary, selector_text)
from smartbpm.pathway.validator import validate_plan

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
PATHS = {'straight': [A, B, C, P], 'direct': [A, C, P], 'loop': [A, R, A, B, C, P]}
N = {'straight': 5, 'direct': 4, 'loop': 4}


def profile():
    rows = []
    for group, path in PATHS.items():
        for k in range(N[group]):
            for pos, activity in enumerate(path, start=1):
                rows.append({'case_id': f'{group}-{k}', 'pos': pos, 'activity': activity,
                             'gap_hours': None if pos == 1 else 24.0, 'path_group': group, 'variant_id': group})
    return LogProfile.from_traces(pd.DataFrame(rows), n_min=3)


LOOP = {'op': 'CUT_LOOP', 'activity': A, 'share': .5, 'sweep_values': [.25, .5, .75],
        'reason': 'share of preventable resubmissions unknown'}
CHECK = {'op': 'INSERT', 'activity': 'Plausibility check', 'after': A, 'timing_source': 'assumed', 'value_hours': 2,
         'sweep_hours': [0, 2, 8], 'reason': 'new step'}


def plan(steps, **extra):
    base = {'recommendation_id': 'TS-x-1', 'plan_version': 1, 'parent_version': None, 'created_by': 'llm_b',
            'applicability': 'applicable_with_assumptions', 'data_checks': [],
            'case_selector': {'adoption_share': 1.0, 'contains': [], 'excludes': [], 'path_groups': [],
                              'variant_ids': [], 'attribute_filters': [], 'ml_flagged': False, 'expected_cases': None},
            'steps': steps, 'target_variant': [], 'assumptions': [], 'not_simulable_parts': [], 'fidelity_note': 'x'}
    base.update(extra)
    return base


def short(name):
    return name.split(' by ')[0].replace('Declaration ', '').title()


def test_every_step_reads_as_a_sentence():
    steps = [{'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'}, CHECK,
             {'op': 'SCALE_GAP', 'source': A, 'target': B, 'relative_change': -.8}, LOOP,
             {'op': 'PARALLEL', 'first': B, 'second': C}, {'op': 'REORDER', 'first': B, 'second': C},
             {'op': 'REROUTE', 'from_activity': A, 'to_path': [A, C, P]},
             {'op': 'PROB', 'source': A, 'target': C, 'relative_change': .3}]
    texts = [plain_step(s) for s in steps]
    assert texts[0].startswith(f'Remove “{B}”') and 'real declarations that skip it' in texts[0]
    assert 'takes about 2 h (assumed)' in texts[1]
    assert '80% shorter' in texts[2] and 'For 50% of the declarations that repeat' in texts[3]
    assert 'same time' in texts[4] and texts[5].startswith(f'“{C}” happens before')
    assert f'{A} → {C} → {P}' in texts[6] and '30% more declarations' in texts[7]
    assert plain_step(LOOP, short) == 'For 50% of the declarations that repeat “Submitted”, the repeat loop disappears.'


def test_selector_and_path_text():
    selector = {'adoption_share': .5, 'contains': [R], 'excludes': [], 'ml_flagged': True,
                'attribute_filters': [{'name': 'amount', 'op': '<', 'value': 200}]}
    text = selector_text(selector, short, selected_cases=1234)
    assert text == ('Declarations containing “Rejected” and amount < 200 and flagged as likely slow by the '
                    'early-warning model; 50% of them adopt the change (1,234 in the earlier period).')
    assert selector_text({'adoption_share': 1}) == 'All declarations.'
    assert path_text([A, C], short) == 'Submitted → Final_Approved' and path_text([]) == '—'


def test_assumptions_are_listed_with_their_tested_range():
    rows = assumption_rows(plan([LOOP, CHECK, {'op': 'REMOVE', 'activity': B, 'timing_source': 'observed'}]))
    assert rows == [{'Step': 1, 'What': 'share', 'Value': .5, 'Tested values': '0.25, 0.5, 0.75',
                     'Why it is assumed': 'share of preventable resubmissions unknown'},
                    {'Step': 2, 'What': 'duration (hours)', 'Value': 2, 'Tested values': '0, 2, 8',
                     'Why it is assumed': 'new step'}]


def test_validator_issues_in_words():
    report = validate_plan(plan([dict(LOOP, activity='Teleport')]), profile()).to_dict()
    errors, warnings = issue_lines(report)
    assert errors[0].startswith('step 1: An activity is not in the event log') and 'Teleport' in errors[0]
    assert warnings == []


def test_human_edit_makes_a_valid_next_version():
    first = plan([LOOP, CHECK])
    edited = human_edit(first, adoption_share=.8, values={0: .3, 1: 4}, sweeps={0: [.1, .3, .5], 1: [2, 4, 12]},
                        note='More conservative share.')
    assert (edited['plan_version'], edited['parent_version'], edited['created_by']) == (2, 1, 'human_edit')
    assert edited['case_selector']['adoption_share'] == .8
    assert edited['steps'][0]['share'] == .3 and edited['steps'][0]['sweep_values'] == [.1, .3, .5]
    assert edited['steps'][1]['value_hours'] == 4 and edited['steps'][1]['sweep_hours'] == [2, 4, 12]
    assert edited['fidelity_note'].endswith('Reviewer note: More conservative share.')
    assert first['steps'][0]['share'] == .5                                       # the original is untouched
    assert validate_plan(edited, profile()).valid


def test_removing_steps_and_removing_everything():
    edited = human_edit(plan([LOOP, CHECK]), removed_steps=[1])
    assert [s['op'] for s in edited['steps']] == ['CUT_LOOP'] and 'removed step(s) 2' in edited['fidelity_note']
    empty = human_edit(plan([LOOP], not_simulable_parts=['training']), removed_steps=[0])
    assert empty['steps'] == [] and empty['applicability'] == 'not_simulable'
    assert validate_plan(empty, profile()).outcome_class == 'not_simulable'


def test_macro_plans_also_read_well():
    assert plain_step(macros.o1(A, B, -.3)['steps'][0]) == f'Waiting between “{A}” and “{B}” becomes 30% shorter.'


def test_parse_values():
    assert parse_values('0.25, 0.5; 0.75') == [.25, .5, .75] and parse_values(' ') == []
    with pytest.raises(ValueError):
        parse_values('0.2, lots')
    with pytest.raises(ValueError):
        parse_values('nan')


def test_result_rows_and_summary():
    def row(metric, base, new, ci):
        return {'metric': metric, 'baseline': base, 'improved': new, 'difference': new - base, 'ci95': ci}
    result = {'mode': 'preview', 'n_cases': 6357, 'points': [
        {'label': 'as stated', 'affected_cases': 289, 'added_steps_per_affected_case': 0.0,
         'rows': [row('cycle_time_mean_days', 11.43, 10.62, [-1.07, -.63]),
                  row('share_long_running', .25, .232, [-.03, -.01]), row('rework_rate', .09, .045, None)],
         'verdict': {'code': 'supported', 'label': 'Supported (provisional)'}},
        {'label': 'step 1 (CUT_LOOP) share = 0.25', 'affected_cases': 150, 'rows': [
            row('cycle_time_mean_days', 11.43, 11.02, [-.61, -.26])],
         'verdict': {'code': 'immaterial', 'label': 'Below threshold', 'caution': 'adds steps'}}]}
    rows = result_rows(result)
    assert rows[0]['Mean days (before → after)'] == '11.43 → 10.62'
    assert rows[0]['Change in days [95% range]'] == '-0.81 [-1.07, -0.63]'
    assert rows[0]['Long-running change (pp)'] == '-1.8 [-3.00, -1.00]' and rows[0]['Rework change (pp)'] == '-4.5'
    assert rows[1]['Caution'] == 'adds steps' and rows[1]['Long-running change (pp)'] == ''
    assert result_summary(result) == ('earlier (preview) period, 6,357 declarations: supported at 1 of 2 tested '
                                      'values.')
    assert result_summary({'points': []}) == 'No simulation result.'
