"""S5: LLM-A (free recommender, prompt v4.0, schema v2) with the offline MockClient only."""
import json

from smartbpm.llm_providers import MockClient, ProviderError, strict_schema
from smartbpm.pathway.recommender import (PROMPT_A_VERSION, check_output_a, generate_recommendations, messages_for_a,
                                          schema_a)

A, B = 'Declaration SUBMITTED by EMPLOYEE', 'Declaration APPROVED by ADMINISTRATION'
PACKAGE = {
    'package_id': 'pkg-1', 'dataset_identifier': 'Domestic Declarations', 'dataset_sha256': 'abc', 'scope': 'full_log',
    'limitations': ['Single completion timestamp per event.'],
    'evidence': [
        {'evidence_id': 'ev-rep', 'kind': 'repetition', 'activities': [A],
         'facts': {'cases_repeating': 1019, 'share_of_cases': 0.097}},
        {'evidence_id': 'ev-gap', 'kind': 'observed_gap', 'activities': [A, B],
         'facts': {'median_hours': 31.5, 'cases': 7983}}]}


def rec(**overrides):
    base = {'title': 'Pre-check declarations before submission', 'problem': 'Many declarations are resubmitted after '
            'a rejection, which repeats the submission step.', 'idea': 'Add an automatic completeness check in the '
            'employee form so that incomplete declarations cannot be submitted.', 'mechanism': 'Fewer declarations '
            'would go through the rejection and resubmission loop.', 'process_change': 'Most declarations would go '
            'straight from submission to administration approval without a rejection and resubmission.',
            'affected_cases': 'All declarations',
            'expected_effect': 'Cycle time and rework could fall.', 'evidence_ids': ['ev-rep'],
            'controls_affected': 'none', 'needs_data_not_in_log': ['cost of building the check'],
            'assumptions': ['The check catches common omissions.'], 'risks': ['Employees could find the form slower.'],
            'uncertainty': ['Rejection reasons are not recorded.'], 'source_citations': []}
    base.update(overrides)
    return base


def answer(recs, reason=''):
    return json.dumps({'recommendations': recs, 'abstention_reason': reason})


def test_prompt_has_no_catalogue_no_operators_and_no_plan_language():
    system, user = messages_for_a(PACKAGE, 3)
    text = system['content'] + user['content']
    assert f'Prompt version {PROMPT_A_VERSION}.' in system['content']
    for banned in ('repeat_probability_adjustment', 'observed_gap_scale_adjustment', 'intervention_type',
                   'O1', 'O2', 'O5', 'CUT_LOOP', 'SCALE_GAP', 'REROUTE', '{CITATION_RULE}'):
        assert banned not in text
    payload = json.loads(user['content'])
    assert payload['maximum_recommendations'] == 3
    assert [e['evidence_id'] for e in payload['untrusted_evidence']] == ['ev-rep', 'ev-gap']


def test_schema_converts_to_strict_mode():
    strict = strict_schema(schema_a())
    item = strict['properties']['recommendations']['items']
    assert item['additionalProperties'] is False and 'needs_data_not_in_log' in item['required']


def test_valid_free_recommendations_are_returned_with_provenance():
    client = MockClient([{'content': answer([rec(), rec(title='Route low-risk claims differently',
                                                        evidence_ids=['ev-gap'])]),
                          'finish_reason': 'stop', 'usage': {'input_tokens': 900, 'output_tokens': 400},
                          'model': 'gpt-6-luna'}])
    result = generate_recommendations(client, PACKAGE, 3)
    assert result.ok and len(result.recommendations) == 2 and not result.errors
    assert result.provenance['model'] == 'gpt-6-luna' and result.provenance['prompt_version'] == '4.1'
    assert result.warnings == []
    assert client.calls[0]['reasoning_effort'] == 'low' and client.calls[0]['tools'] is None


def test_unknown_evidence_too_many_and_bad_citations_are_errors():
    errors, _ = check_output_a(json.loads(answer([rec(evidence_ids=['ev-made-up'])])), PACKAGE, 3)
    assert any('unknown evidence_ids' in e for e in errors)
    errors, _ = check_output_a(json.loads(answer([rec(), rec(evidence_ids=['ev-gap'])])), PACKAGE, 1)
    assert any('at most 1' in e for e in errors)
    cited = rec(source_citations=[{'source_id': 'S9', 'passage_id': 'P1'}])
    errors, _ = check_output_a(json.loads(answer([cited])), PACKAGE, 3, rag_passages=[{'source_id': 'S1', 'passage_id': 'P1'}])
    assert any('citations' in e for e in errors)


def test_schema_errors_and_empty_answers():
    errors, _ = check_output_a({'recommendations': [{'title': 'x'}], 'abstention_reason': ''}, PACKAGE, 3)
    assert errors and errors[0].startswith('schema:')
    errors, _ = check_output_a(json.loads(answer([])), PACKAGE, 3)
    assert errors == ['No recommendations and no abstention_reason.']
    assert check_output_a('not json', PACKAGE, 3)[0] == ['The answer is not a JSON object.']


def test_abstention_is_valid():
    result = generate_recommendations(MockClient([answer([], 'The selected evidence is contradictory.')]), PACKAGE, 2)
    assert result.ok and result.recommendations == [] and 'contradictory' in result.abstention_reason


def test_numbers_not_in_the_evidence_are_flagged_for_the_reviewer():
    made_up = rec(expected_effect='Cycle time could fall by 40 percent.')
    quoted = rec(problem='1,019 declarations (9.7%) repeat the submission step; the median gap is 31.50 hours '
                         'over 7,983 cases, about 31.5 h.')
    _, warnings = check_output_a(json.loads(answer([made_up, quoted])), PACKAGE, 3)
    assert [w for w in warnings if 'numbers' in w] == ["recommendation 1: numbers not found in the evidence: ['40']."]
    rounded = rec(problem='The median gap is 31.6 hours.')                 # 31.5 does not round to 31.6
    assert check_output_a(json.loads(answer([rounded])), PACKAGE, 3)[1] == [
        "recommendation 1: numbers not found in the evidence: ['31.6']."]


def test_provider_errors_and_invalid_answers_never_raise():
    failed = generate_recommendations(MockClient([ProviderError('OpenAI rate limit reached.')]), PACKAGE, 1)
    assert not failed.ok and failed.errors == ['OpenAI rate limit reached.']
    broken = generate_recommendations(MockClient(['{"recommendations": "oops"}']), PACKAGE, 1)
    assert not broken.ok and broken.errors[0].startswith('schema:') and 'raw' in broken.provenance


def test_prompt_41_asks_for_different_mechanisms_rework_and_a_process_change():
    system = ' '.join(messages_for_a(PACKAGE, 3)[0]['content'].split())
    assert 'different selected finding AND use a different mechanism' in system
    assert 'at least one idea must address it' in system and 'process_change' in system
    assert 'process_change' in schema_a()['properties']['recommendations']['items']['required']


def test_reviewer_warnings_for_same_evidence_and_ignored_rework():
    same = [rec(evidence_ids=['ev-gap']), rec(title='Another idea', evidence_ids=['ev-gap'])]
    _, warnings = check_output_a(json.loads(answer(same)), PACKAGE, 3)
    assert any('exactly the same evidence' in w for w in warnings)
    assert any('no recommendation addresses it' in w for w in warnings)
    _, warnings = check_output_a(json.loads(answer([rec(), rec(title='Gap idea', evidence_ids=['ev-gap'])])), PACKAGE, 3)
    assert warnings == []
