"""Prompt v2.3 - the FINAL evaluation prompt (frozen): changes from v2.2 and nothing else, arm-specific citations,
no example answer and no default scenario sizes; plus the report-only near-duplicate check (A3)."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re

import pytest

from smartbpm.eval_similarity import near_duplicate_flags, previous_examples
from smartbpm.recommendation_llm import (ASSETS, CITATION_RULES, PROMPT_FILE, PROMPT_VERSION, groq_config,
                                         output_schema, system_prompt)
from smartbpm.recommendation_validation import RecommendationError, mock_response, validate_output

ROOT = Path(__file__).resolve().parents[1]
V2_3_SHA256 = '1ae0adc37812c7116c3d26bc98ef83cbd21a4c4f93cdff16e8a2d9f5ed88c50d'  # LF-normalised: FROZEN
RAG_RULE = ('You MUST cite at least one retrieved passage ID in source_citations that supports your proposal. '
            'If none of the retrieved passages is relevant, abstain and say so.')
ONLY_RULE = 'source_citations must be an empty list.'


def template(name):
    return (ASSETS / 'prompts' / name).read_text(encoding='utf-8')


def test_v2_3_is_active_and_frozen():
    assert PROMPT_VERSION == '2.3' and PROMPT_FILE == 'prompts/process_analyst_v2_3.txt'
    raw = (ASSETS / PROMPT_FILE).read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(raw).hexdigest() == V2_3_SHA256
    for rag in (False, True):
        assert system_prompt(rag=rag).startswith('SmartBPM AI Process Improvement Analyst. Prompt version 2.3.')


def test_every_other_v2_2_rule_is_kept_word_for_word():
    v22, v23 = template('process_analyst_v2_2.txt').splitlines(), template('process_analyst_v2_3.txt').splitlines()
    changed = {0,          # version line
               12, 13,     # the two-arm citation sentence -> one arm-specific rule
               38, 39, 40}  # the example answer (removed)
    assert v22[12].startswith('Without retrieved knowledge') and v22[38].startswith('EXAMPLE ONLY')
    kept = [line for i, line in enumerate(v22) if i not in changed]
    assert all(line in v23 for line in kept), [line for line in kept if line not in v23]


def test_no_example_answer_no_sample_sentences_and_no_default_sizes():
    for rag in (False, True):
        text = system_prompt(rag=rag)
        assert 'EXAMPLE ONLY' not in text and '{"recommendations"' not in text and 'Step X' not in text
        example = json.loads(template('process_analyst_v2_2.txt').splitlines()[40])['recommendations'][0]
        for sentence in (example['suggested_change'], example['expected_mechanism'], *example['assumptions'],
                         *example['risks'], *example['uncertainty']):
            assert sentence.rstrip('.').replace('Step X', '').replace('Step Y', '')[:40] not in text
        numbers = set(re.findall(r'-?\d+(?:\.\d+)?', text))
        assert numbers == {'-0.5', '0', '2.3'}  # only the allowed range and the version; no -0.1 / -0.2 defaults
    assert 'There is no default scenario size.' in system_prompt()


def test_writing_from_the_selected_evidence_and_scenario_justification_are_required():
    text = system_prompt()
    assert 'WRITE FROM THE SELECTED EVIDENCE.' in text
    assert 'name its specific\nactivities or transition' in text and 'Do not use\ngeneric wording' in text
    assert 'Choose each relative_change yourself, within\nthe allowed range, from what the selected finding shows' in text
    assert 'explain that choice in words,\nwithout digits, in an assumption.' in text


def test_field_by_field_description_covers_every_schema_field():
    text = system_prompt()
    fields = output_schema()['properties']['recommendations']['items']['properties']
    for name in fields:
        assert f'- {name}: ' in text, name
    assert 'recommendations is an array' in text and 'abstention_reason is a string' in text


def test_each_arm_sees_only_its_own_citation_rule():
    only, rag = system_prompt(rag=False), system_prompt(rag=True)
    assert ONLY_RULE in only and RAG_RULE not in only and 'MUST cite' not in only
    assert RAG_RULE in rag and ONLY_RULE not in rag
    assert CITATION_RULES[False] == ONLY_RULE and CITATION_RULES[True].startswith(RAG_RULE)
    assert '{CITATION_RULE}' not in only + rag and '{ALLOWED_INTERVENTIONS}' not in only + rag


def test_prompt_hash_in_the_request_key_is_arm_specific():
    from smartbpm import recommendation_service
    from smartbpm.recommendation_evidence import fingerprint
    calls = []
    original = recommendation_service.system_prompt
    try:
        recommendation_service.system_prompt = lambda **kw: calls.append(kw) or original(**kw)
        spec = importlib.util.spec_from_file_location('ev23', ROOT / 'scripts/evaluate_rag.py')
        ev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ev)
        if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
            pytest.skip('Local dataset unavailable')
        requests = ev.build_requests(*ev._real_inputs(ev.SELECTIONS), groq_config(''))
    finally:
        recommendation_service.system_prompt = original
    assert {c['rag'] for c in calls} == {False, True}
    only = next(r for r in requests if r['arm'] == 'groq_only')
    key, prompt_hash, _ = recommendation_service.request_key(only['package'], groq_config(''))
    assert prompt_hash == fingerprint(system_prompt(rag=False)) != fingerprint(system_prompt(rag=True))


# --- A3: validation unchanged; near-duplicate check is report-only ------------------------------------------------

@pytest.fixture(scope='module')
def requests():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    spec = importlib.util.spec_from_file_location('ev23b', ROOT / 'scripts/evaluate_rag.py')
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    built = ev.build_requests(*ev._real_inputs(ev.SELECTIONS), groq_config(''))
    return {(r['selection_id'], r['arm']): r for r in built}


@pytest.mark.integration
@pytest.mark.parametrize('selection,folder', [('SEL-C-rejection-resubmission', 'live_20261113T193303Z'),
                                              ('SEL-D-budget-owner-path', 'live_20261113T193303Z')])
def test_v2_2_rag_failures_still_fail_for_the_same_reason(requests, selection, folder):
    raw = json.loads((ROOT / 'outputs/eval' / folder / f'{selection}__groq_rag__attempt1.json').read_text(encoding='utf-8'))
    request = requests[(selection, 'groq_rag')]
    with pytest.raises(RecommendationError, match='RAG recommendation requires retrieved source citations'):
        validate_output(raw['raw_response']['content'], request['package'], rag=request['rag'])


@pytest.mark.integration
def test_v2_3_rag_answer_with_one_valid_citation_passes(requests):
    request = requests[('SEL-C-rejection-resubmission', 'groq_rag')]
    output = mock_response(request['package'])
    passage = request['rag']['passages'][0]
    output['recommendations'][0]['source_citations'] = [{'source_id': passage['source_id'], 'passage_id': passage['passage_id']}]
    assert validate_output(json.dumps(output), request['package'], rag=request['rag'])['recommendations']


@pytest.mark.integration
def test_copy_of_the_old_example_is_flagged_but_stays_valid(requests):
    request = requests[('SEL-A-payment-end', 'groq_only')]
    example = json.loads(template('process_analyst_v2_2.txt').splitlines()[40])['recommendations'][0]
    gap = next(e for e in request['package']['evidence'] if e['kind'] == 'observed_gap')
    copied = json.loads(json.dumps(example).replace('Step X', gap['facts']['source']).replace('Step Y', gap['facts']['target']))
    copied.update(evidence_ids=[gap['evidence_id']], affected_activities=[gap['facts']['source'], gap['facts']['target']],
                  target_activity=gap['facts']['target'])
    assert validate_output(json.dumps({'recommendations': [copied], 'abstention_reason': ''}), request['package'])
    flags = near_duplicate_flags(copied)
    assert len(flags) == 1 and 'near-duplicate of a previous example' in flags[0] and 'validity unchanged' in flags[0]
    own = mock_response(request['package'])['recommendations'][0]  # differently worded proposal
    assert near_duplicate_flags(own) == []
    assert set(previous_examples()) == {'prompt v2.2 example'}


def test_review_flags_report_near_duplicates_without_touching_validity():
    spec = importlib.util.spec_from_file_location('ev23c', ROOT / 'scripts/evaluate_rag.py')
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    example = json.loads(template('process_analyst_v2_2.txt').splitlines()[40])
    assert any('near-duplicate' in f for f in ev.review_flags(json.dumps(example)))
    assert ev.review_flags(json.dumps({'recommendations': [], 'abstention_reason': 'No supporting finding.'})) == []
