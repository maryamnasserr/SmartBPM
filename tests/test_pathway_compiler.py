"""S6: LLM-B (planner/compiler, prompt c1.0) with the offline MockClient: tool loop, repairs, budget, revise."""
import json

import pandas as pd

from smartbpm.llm_providers import MockClient, ProviderError, strict_schema
from smartbpm.pathway.compiler import (PROMPT_B_VERSION, CallBudget, compile_plan, compiler_schema, revise,
                                       system_prompt_b)
from smartbpm.pathway.data_tools import DataTools

A, B, C = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'
R, P = 'Declaration REJECTED by ADMINISTRATION', 'Payment Handled'
PATHS = {'straight': [A, B, C, P], 'direct': [A, C, P], 'loop': [A, R, A, B, C, P]}
N = {'straight': 5, 'direct': 4, 'loop': 4}
RECOMMENDATION = {'title': 'Pre-submission validation', 'problem': 'Declarations are resubmitted.',
                  'idea': 'Validate the form before submission.', 'process_change': 'Fewer declarations repeat the '
                  'submission.', 'mechanism': 'Errors caught early.', 'affected_cases': 'All declarations',
                  'expected_effect': 'Less rework.', 'evidence_ids': ['ev-rep'], 'controls_affected': 'none',
                  'needs_data_not_in_log': ['reasons for resubmission'], 'assumptions': [], 'risks': [],
                  'uncertainty': [], 'source_citations': []}


def make_tools(max_calls=8):
    rows = []
    t0 = pd.Timestamp('2018-01-01', tz='UTC')
    for group, path in PATHS.items():
        for k in range(N[group]):
            ts = t0 + pd.Timedelta(days=k)
            for pos, activity in enumerate(path, start=1):
                if pos > 1:
                    ts += pd.Timedelta(hours=24)
                rows.append({'case_id': f'{group}-{k}', 'pos': pos, 'activity': activity, 'ts': ts,
                             'gap_hours': None if pos == 1 else 24.0, 'path_group': group, 'variant_id': group})
    return DataTools.from_traces(pd.DataFrame(rows), n_min=3, max_calls=max_calls)


def program(steps, applicability='applicable_with_assumptions', **extra):
    core = {'applicability': applicability,
            'case_selector': {'contains': [], 'excludes': [], 'path_groups': [], 'variant_ids': [],
                              'attribute_filters': [], 'ml_flagged': False, 'adoption_share': 1.0,
                              'expected_cases': None},
            'steps': steps, 'target_variant': [], 'assumptions': ['share caught is unknown'],
            'not_simulable_parts': [], 'fidelity_note': 'Implements the validation as fewer resubmission loops.'}
    core.update(extra)
    return json.dumps(core)


GOOD = [{'op': 'CUT_LOOP', 'activity': A, 'share': .5, 'sweep_values': [.25, .5, .75],
         'reason': 'share of avoidable resubmissions is unknown'}]
BAD = [{'op': 'CUT_LOOP', 'activity': 'Declaration SUBMITTED', 'share': .5, 'sweep_values': [.25, .5],
        'reason': 'x'}]


def tool_call(name, arguments, call_id='c1'):
    return {'content': '', 'finish_reason': 'stop', 'usage': {'input_tokens': 10, 'output_tokens': 5},
            'tool_calls': [{'name': name, 'call_id': call_id, 'arguments': arguments}]}


def test_schema_for_the_model_is_strict_compatible_and_has_no_code_fields():
    schema = compiler_schema()
    text = json.dumps(schema)
    assert '$ref' not in text and 'oneOf' not in text and '"minimum"' not in text
    for field in ('recommendation_id', 'plan_version', 'created_by', 'data_checks'):
        assert field not in schema['properties']
    strict = strict_schema(schema)
    step_variants = strict['properties']['steps']['items']['anyOf']
    assert len(step_variants) == 8 and all(v['additionalProperties'] is False for v in step_variants)


def test_prompt_is_versioned_and_free_of_the_old_catalogue():
    text = system_prompt_b()
    assert f'Prompt version {PROMPT_B_VERSION}.' in text
    assert 'never replace it with an easier' in text
    flat = ' '.join(text.split())
    assert 'UNKNOWN SIZES ARE ASSUMPTIONS, NOT REASONS TO GIVE UP' in flat and 'outside the recorded cycle time' in flat
    for banned in ('O1', 'O2', 'O5', 'repeat_probability_adjustment'):
        assert banned not in text


def test_tool_call_then_valid_program():
    tools = make_tools()
    client = MockClient([tool_call('loop_stats', {'activity': A}),
                         {'content': program(GOOD), 'finish_reason': 'stop', 'usage': {'input_tokens': 50},
                          'model': 'gpt-6-luna'}])
    result = compile_plan(client, RECOMMENDATION, 'rec-1', tools.profile, tools)
    assert result.ok and result.repairs == 0 and result.model_calls == 2
    assert result.report['outcome_class'] == 'applicable_with_assumptions'
    plan = result.plan
    assert (plan['recommendation_id'], plan['plan_version'], plan['created_by']) == ('rec-1', 1, 'llm_b')
    assert plan['data_checks'][0]['tool'] == 'loop_stats' and 'cases_repeating' in plan['data_checks'][0]['finding']
    assert client.calls[0]['tools'] and client.calls[0]['reasoning_effort'] == 'medium'
    sent = client.calls[1]['messages']
    assert any(m.get('type') == 'function_call_output' for m in sent)
    assert result.provenance['model'] == 'gpt-6-luna' and result.provenance['usage']['input_tokens'] == 60


def test_validator_errors_are_sent_back_and_repaired():
    tools = make_tools()
    client = MockClient([program(BAD), program(GOOD)])
    result = compile_plan(client, RECOMMENDATION, 'rec-1', tools.profile, tools)
    assert result.ok and result.repairs == 1 and len(result.versions) == 2
    assert result.versions[0]['report']['errors'][0]['code'] == 'unknown_activity'
    feedback = json.loads(client.calls[1]['messages'][-1]['content'])
    assert feedback['validator_feedback']['errors'][0]['code'] == 'unknown_activity'


def test_repairs_run_out_and_invalid_json_counts_as_a_repair():
    tools = make_tools()
    result = compile_plan(MockClient(['not json', program(BAD), program(BAD)]), RECOMMENDATION, 'r', tools.profile,
                          tools)
    assert not result.ok and result.repairs == 2 and result.model_calls == 3
    assert result.versions[0]['report']['errors'][0]['code'] == 'not_json'
    assert 'after the allowed repairs' in result.errors[-1]


def test_tool_budget_then_tools_are_no_longer_offered():
    tools = make_tools(max_calls=2)
    client = MockClient([tool_call('list_activities', {}, 'a'), tool_call('loop_stats', {'activity': A}, 'b'),
                         program(GOOD)])
    result = compile_plan(client, RECOMMENDATION, 'r', tools.profile, tools)
    assert result.ok and len(result.tool_calls) == 2
    assert client.calls[2]['tools'] is None


def test_call_budget_and_provider_errors_stop_cleanly():
    tools = make_tools()
    budget = CallBudget(limit=1)
    result = compile_plan(MockClient([program(BAD), program(GOOD)]), RECOMMENDATION, 'r', tools.profile, tools,
                          budget=budget)
    assert not result.ok and 'budget' in result.errors[-1] and budget.used == 1
    failed = compile_plan(MockClient([ProviderError('OpenAI rate limit reached.')]), RECOMMENDATION, 'r',
                          tools.profile, tools)
    assert not failed.ok and failed.errors == ['OpenAI rate limit reached.']


def test_not_simulable_recommendations_are_kept_honest():
    tools = make_tools()
    answer = program([], 'not_simulable', not_simulable_parts=['Staff training has no effect on recorded steps.'])
    result = compile_plan(MockClient([answer]), RECOMMENDATION, 'r', tools.profile, tools)
    assert result.ok and result.report['outcome_class'] == 'not_simulable'


def test_revise_makes_the_next_version_from_a_reviewer_instruction():
    tools = make_tools()
    first = compile_plan(MockClient([program(GOOD)]), RECOMMENDATION, 'rec-1', tools.profile, tools).plan
    client = MockClient([program(GOOD, case_selector={'contains': [R], 'excludes': [], 'path_groups': [],
                                                      'variant_ids': [], 'attribute_filters': [], 'ml_flagged': False,
                                                      'adoption_share': 1.0, 'expected_cases': 4})])
    result = revise(client, first, 'Only apply it to declarations that were rejected once.', RECOMMENDATION,
                    tools.profile, tools)
    assert result.ok and (result.plan['plan_version'], result.plan['parent_version']) == (2, 1)
    assert result.plan['created_by'] == 'llm_b_revision'
    payload = json.loads(client.calls[0]['messages'][1]['content'])
    assert payload['reviewer_instruction'].startswith('Only apply') and payload['current_program']['steps'] == GOOD


def test_no_tools_arm_never_offers_tools():
    tools = make_tools()
    client = MockClient([program(GOOD)])
    result = compile_plan(client, RECOMMENDATION, 'r', tools.profile, tools, use_tools=False)
    assert result.ok and client.calls[0]['tools'] is None and result.tool_calls == []
    assert json.loads(client.calls[0]['messages'][1]['content'])['tools_available'] is False
