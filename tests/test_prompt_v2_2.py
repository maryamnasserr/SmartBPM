"""Prompt v2.2 (pilot 2, FROZEN file): its rules and its neutral example stay exactly as recorded; v2.1 untouched.

v2.3 is the active prompt (tests/test_prompt_v2_3.py); these checks read the frozen v2.2 file directly.
"""
import hashlib
import json
from pathlib import Path

import pytest

from smartbpm.recommendation_evidence import LIMITATIONS, evidence_id, fingerprint, validate_package
from smartbpm.recommendation_llm import ASSETS, HIGH_DELAY_NOTE, PROMPT_FILE
from smartbpm.recommendation_validation import validate_output

ROOT = Path(__file__).resolve().parents[1]
V2_1_SHA256 = '9e7a910328673d8849b8de829b2bf0aca556283c53e9511dc9770d45b833067f'  # LF-normalised, as committed
V2_2_SHA256 = '10967103b79263f47909d9adae1b0a6bd2d51ea470836ab1034084c1c06608b6'  # LF-normalised, as committed


def v22():
    """The frozen v2.2 template rendered exactly as it was sent (catalogue paragraph filled in)."""
    from smartbpm import interventions_catalog as catalogue
    template = (ASSETS / 'prompts/process_analyst_v2_2.txt').read_text(encoding='utf-8')
    return template.replace('{ALLOWED_INTERVENTIONS}', catalogue.prompt_paragraph())


def test_v2_1_and_v2_2_prompt_files_are_unchanged():
    v21 = (ASSETS / 'prompts/process_analyst_v2.txt').read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(v21).hexdigest() == V2_1_SHA256
    assert b'Prompt version 2.1.' in v21
    v22_bytes = (ASSETS / 'prompts/process_analyst_v2_2.txt').read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(v22_bytes).hexdigest() == V2_2_SHA256
    assert v22().startswith('SmartBPM AI Process Improvement Analyst. Prompt version 2.2.')
    assert PROMPT_FILE != 'prompts/process_analyst_v2_2.txt'  # pilot 2 is no longer the active prompt


@pytest.mark.parametrize('rule', [
    'top-level keys are\nexactly recommendations and abstention_reason; title and every other proposal field go inside',
    'contain no digits and no % sign, not even the scenario size',
    'lives only in proposed_scenarios relative_change',
    'Without retrieved knowledge, source_citations is an empty list.',
    'never put evidence_ids there',
    'cite\nonly source_id and passage_id values of the supplied passages',
    'is CONTEXT ONLY',
    'A transition that appears only in that table,\nand not as an observed_gap item in untrusted_evidence, must never be proposed.',
    'A proposal may target only a transition or activity that appears in a\nselected finding',
    'suggested_change begins with Investigate, Review, Examine, Check or Explore',
    'At least one assumption contains the word\nhypothetical',
    'Abstain (empty recommendations and an explicit abstention_reason) only when no\nselected repetition or '
    'observed_gap finding supports an allowed intervention',
    'An abstention_reason must not cite finding IDs as if they supported a change.',
])
def test_v2_2_states_each_rule_explicitly(rule):
    assert rule in v22()


def test_high_delay_note_is_context_only():
    assert HIGH_DELAY_NOTE.startswith('Context only.') and 'not active work time' in HIGH_DELAY_NOTE
    assert 'Propose a change only for a transition that is a selected' in HIGH_DELAY_NOTE


def example_output():
    lines = v22().splitlines()
    return json.loads(lines[lines.index(next(l for l in lines if l.startswith('EXAMPLE ONLY'))) + 2])


def test_example_uses_neutral_made_up_activities_only():
    example = example_output()
    rec = example['recommendations'][0]
    assert set(rec['affected_activities']) == {'Step X', 'Step Y'}
    selections = (ROOT / 'outputs/eval/evidence_selections.json').read_text(encoding='utf-8')
    for real in ('Declaration', 'Payment', 'SUPERVISOR', 'BUDGET OWNER', 'ADMINISTRATION', 'EMPLOYEE'):
        assert real in selections and real not in json.dumps(example)


def test_example_is_a_correct_output_for_a_matching_step_x_to_step_y_finding():
    """The example passes the real validator once its made-up ID is replaced by a real finding's ID."""
    body = dict(kind='observed_gap', facts={'source': 'Step X', 'target': 'Step Y', 'cases': 40, 'median_hours': 20.0},
                activities=['Step X', 'Step Y'], method='Synthetic isolated test', source='synthetic-fixture',
                source_sha256='a' * 64, dataset_sha256='b' * 64, scope='full_log', analysis_version='test-v1',
                limitations=LIMITATIONS)
    item = dict(evidence_id=evidence_id(body), **body)
    package = dict(schema_version='1.1', analysis_version='test-v1', dataset_sha256='b' * 64,
                   dataset_identifier='SYNTHETIC TEST ONLY', scope='full_log', activities=['Step X', 'Step Y'],
                   evidence=[item], unavailable=[], limitations=LIMITATIONS)
    package['package_id'] = fingerprint(package)
    package = validate_package(package)
    example = example_output()
    example['recommendations'][0]['evidence_ids'] = [item['evidence_id']]
    assert validate_output(json.dumps(example), package)['recommendations']
