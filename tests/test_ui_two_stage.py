"""S8: the Two-stage AI recommendations page end to end (AppTest, synthetic log, MockClient only, no network)."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from smartbpm.pathway.trail import DecisionTrail

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'

PACKAGE = {
    'package_id': 'pkg-test', 'dataset_identifier': 'synthetic', 'dataset_sha256': 'abc', 'scope': 'full_log',
    'schema_version': '1.0', 'limitations': ['Synthetic test log.'], 'unavailable': [],
    'evidence': [
        {'evidence_id': 'ev-sum', 'kind': 'historical_summary', 'activities': [],
         'facts': {'total_cases': 24, 'total_events': 100}},
        {'evidence_id': 'ev-rep', 'kind': 'repetition', 'activities': [A],
         'facts': {'activity': A, 'cases': 6, 'cohort_cases': 24, 'excess_occurrences': 6}},
        {'evidence_id': 'ev-gap', 'kind': 'observed_gap', 'activities': [A, B],
         'facts': {'source': A, 'target': B, 'case_count': 12, 'median_hours': 30.0}}]}


def idea(title, evidence):
    return {'title': title, 'problem': 'Declarations are resubmitted after a rejection.',
            'idea': 'Validate the declaration form before it can be submitted.',
            'mechanism': 'Errors caught early mean fewer rejections.',
            'process_change': 'Fewer declarations go through the rejection and resubmission loop.',
            'affected_cases': 'All declarations', 'expected_effect': 'Cycle time could fall.',
            'evidence_ids': [evidence], 'controls_affected': 'none', 'needs_data_not_in_log': ['rejection reasons'],
            'assumptions': ['The check catches common omissions.'], 'risks': ['Slower form.'],
            'uncertainty': ['Reasons are not recorded.'], 'source_citations': []}


LLM_A = json.dumps({'recommendations': [idea('Pre-submission validation', 'ev-rep'),
                                         idea('Faster administration hand-over', 'ev-gap')],
                    'abstention_reason': ''})
LLM_B = json.dumps({
    'applicability': 'partly_executable',
    'case_selector': {'contains': [A], 'excludes': [], 'path_groups': [], 'variant_ids': [], 'attribute_filters': [],
                      'ml_flagged': False, 'adoption_share': 1.0, 'expected_cases': None},
    'steps': [{'op': 'CUT_LOOP', 'activity': A, 'share': .5, 'sweep_values': [.25, .5, .75],
               'reason': 'share of preventable resubmissions is unknown'}],
    'target_variant': [], 'assumptions': ['share is assumed'],
    'not_simulable_parts': ['The validation itself happens before the first recorded step.'],
    'fidelity_note': 'Cuts a share of resubmission loops; the check itself is outside the log.'})


def _page():
    import json as _json
    import os

    import pandas as pd
    import streamlit as st

    from smartbpm.llm_providers import MockClient
    from smartbpm.ui_two_stage import TwoStageContext, render_two_stage

    cfg = _json.loads(open(os.environ['TS_TEST_CONFIG'], encoding='utf-8').read())

    def traces(per_path, day0):
        a, b, c = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', \
            'Declaration FINAL_APPROVED by SUPERVISOR'
        r, p = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
        paths = {'straight': [a, b, c, p], 'direct': [a, c, p], 'loop': [a, r, a, b, c, p]}
        rows = []
        for n, (group, path) in enumerate(paths.items()):
            for k in range(per_path):
                start = pd.Timestamp(day0, tz='UTC') + pd.Timedelta(days=n * per_path + k)
                hours = 0.0
                for pos, activity in enumerate(path, start=1):
                    hours += 0 if pos == 1 else 10.0 + 7.0 * k + 3.0 * pos
                    rows.append({'case_id': f'{day0}-{group}-{k}', 'pos': pos, 'activity': activity,
                                 'resource': 'R', 'ts': start + pd.Timedelta(hours=hours)})
        df = pd.DataFrame(rows)
        df['ts'] = df.ts.dt.as_unit('ns')
        df['gap_hours'] = df.groupby('case_id').ts.diff().dt.total_seconds() / 3600
        seq = df.groupby('case_id').activity.agg(tuple)
        ids = {s: f'V{i}' for i, s in enumerate(sorted(set(seq)))}
        df['variant_id'] = df.case_id.map(seq.apply(ids.get))
        df['variant_pooled'] = df.variant_id
        df['path_group'] = 'g'
        df['start_ts'] = df.case_id.map(df.groupby('case_id').ts.first())
        df['is_complete'] = df.case_id.map(df.groupby('case_id').activity.last().eq(p))
        df['design_weight'] = 1.0
        return df

    if 'ts_context' not in st.session_state:
        st.session_state['ts_context'] = TwoStageContext(traces(6, '2018-01-01'), traces(4, '2018-08-01'), None,
                                                         None, '2018-06-27', n_min=3, preview_replications=20,
                                                         evaluation_replications=20)
        st.session_state['ts_trail_path'] = cfg['trail']
        st.session_state['ts_package'] = cfg['package']
        st.session_state['ts_client'] = MockClient(cfg['responses'], model='gpt-6-luna')
    render_two_stage(cfg['root'])


@pytest.fixture
def app(tmp_path, monkeypatch):
    import smartbpm.recommendation_evidence as evidence
    monkeypatch.setattr(evidence, 'select_evidence',
                        lambda package, ids: dict(package, evidence=[e for e in package['evidence']
                                                                     if e['evidence_id'] in ids]))
    trail = tmp_path / 'two_stage_trail.sqlite3'
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'trail': str(trail), 'package': PACKAGE, 'root': str(tmp_path),
                                  'responses': [LLM_A, LLM_B]}), encoding='utf-8')
    monkeypatch.setenv('TS_TEST_CONFIG', str(config))
    test = AppTest.from_function(_page, default_timeout=120).run()
    assert not test.exception, [e.value for e in test.exception]
    return test, trail


def click(test, key):
    test.button(key=key).click().run()
    assert not test.exception, [e.value for e in test.exception]
    assert not test.error, [e.value for e in test.error]


def test_opening_the_page_creates_no_file_and_generation_needs_a_click(app):
    test, trail = app
    assert not trail.exists()
    assert not test.button(key='ts_generate').disabled
    assert any('LLM-A sees only verified findings' in c.value for c in test.caption)


def test_full_workflow_with_the_three_checkpoints(app):
    test, trail_path = app
    click(test, 'ts_generate')
    trail = DecisionTrail(trail_path)
    records = trail.recommendations()
    assert [r['content']['title'] for r in records] == ['Pre-submission validation', 'Faster administration hand-over']
    rid = records[0]['rec_id']
    assert test.selectbox(key='ts_selected').value == rid

    click(test, f'ts_plan_{rid}')                                         # checkpoint 1 -> LLM-B
    assert trail.status(rid) == 'plan_review'
    assert any('Partly simulable' in m.value for m in test.markdown)
    assert any('For 50% of the declarations that repeat' in m.value for m in test.markdown)
    assert test.button(key=f'ts_preview_{rid}_1').disabled                 # no result before a fidelity score
    assert test.button(key=f'ts_lock_{rid}_1').disabled

    test.slider(key=f'ts_fid_{rid}_1').set_value(4).run()                  # checkpoint 2
    click(test, f'ts_fid_save_{rid}_1')
    assert trail.fidelity(rid, 1) == 4
    click(test, f'ts_preview_{rid}_1')
    tables = [d.value for d in test.dataframe if 'Tested value' in d.value.columns]
    assert tables and len(tables[0]) == 3                                  # as stated + two other tested shares
    click(test, f'ts_lock_{rid}_1')
    assert trail.status(rid) == 'locked'

    click(test, f'ts_eval_{rid}')                                         # step 3: later period
    assert trail.status(rid) == 'evaluated'
    assert any('EVALUATION · later period' in m.value for m in test.markdown)
    test.radio(key=f'ts_dec_{rid}').set_value('accept_with_caution').run()
    test.text_area(key=f'ts_dec_notes_{rid}').set_value('Helps if at least a third of loops are prevented.').run()
    click(test, f'ts_dec_save_{rid}')                                     # checkpoint 3
    assert trail.status(rid) == 'accept_with_caution'
    assert any('Decision trail' in e.label for e in test.expander)


def test_reject_an_idea_and_edits_after_the_evaluation_are_post_hoc(app):
    test, trail_path = app
    click(test, 'ts_generate')
    trail = DecisionTrail(trail_path)
    first, second = [r['rec_id'] for r in trail.recommendations()]
    test.selectbox(key='ts_selected').set_value(second).run()
    test.text_input(key=f'ts_reject_reason_{second}').set_value('Same problem as the first idea.').run()
    click(test, f'ts_reject_{second}')
    assert trail.status(second) == 'rejected'

    test.selectbox(key='ts_selected').set_value(first).run()
    click(test, f'ts_plan_{first}')
    test.slider(key=f'ts_fid_{first}_1').set_value(3).run()
    click(test, f'ts_fid_save_{first}_1')
    click(test, f'ts_lock_{first}_1')
    click(test, f'ts_eval_{first}')
    test.number_input(key=f'ts_he_share_{first}_1').set_value(0.5).run()   # reviewer edit after the result
    click(test, f'ts_he_save_{first}_1')
    plans = trail.trail(first)['plans']
    assert [p['version'] for p in plans] == [1, 2]
    assert plans[1]['created_by'] == 'human_edit' and plans[1]['post_hoc'] is True
    assert trail.arm_results()['post_hoc_versions'] == [{'rec_id': first, 'version': 2}]
