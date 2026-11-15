"""Block 5: high-delay context in the prompt, version metadata, and simulation-compatible validation."""
from copy import deepcopy
import json

import pandas as pd
import pytest

from smartbpm.process_mining import discover_transitions
from smartbpm.recommendation_evidence import (LIMITATIONS, canonical, evidence_id, fingerprint, high_delay_summary,
                                              validate_package)
from smartbpm.recommendation_llm import HIGH_DELAY_NOTE, PROMPT_VERSION, LLMClient, LLMConfig, messages_for, system_prompt
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError, mock_response, validate_output
from smartbpm.simulation_interventions import approved_specs, intervention_for_simulation

T0 = pd.Timestamp('2020-01-01T00:00:00Z')
BUDGET = dict(max_tokens=2048, context_tokens=8192)  # the production Groq budget (groq_config)


def toy_transitions():
    rows = []
    for i in range(40):  # A -> B (1..3 h), B -> C (20 h), plus a repeated B in every 4th case
        hours = [('A', 0), ('B', 1 + i % 3), ('C', 21 + i % 3)]
        if i % 4 == 0:
            hours = [('A', 0), ('B', 1), ('B', 5), ('C', 30)]
        rows += [(f'CASE-{i}', a, T0 + pd.Timedelta(hours=h)) for a, h in hours]
    frame = pd.DataFrame(rows, columns=['case:concept:name', 'concept:name', 'time:timestamp'])
    frame['org:resource'] = 'SYSTEM'
    frame['_source_order'] = range(len(frame))
    return discover_transitions(frame)[0]


def item(kind, facts, activities):
    body = dict(kind=kind, facts=facts, activities=activities, method='Synthetic isolated test', source='synthetic-fixture',
                source_sha256='a' * 64, dataset_sha256='b' * 64, scope='full_log', analysis_version='test-v1',
                limitations=LIMITATIONS)
    return dict(evidence_id=evidence_id(body), **body)


@pytest.fixture
def package():
    transitions = toy_transitions()
    gaps = [json.loads(row.to_json(double_precision=15)) for _, row in transitions.iterrows() if row.source != row.target]
    evidence = [item('repetition', {'activity': 'B', 'cases': 10, 'excess_occurrences': 10, 'cohort_cases': 40}, ['B'])]
    evidence += [item('observed_gap', g, sorted({g['source'], g['target']})) for g in gaps]
    p = dict(schema_version='1.1', analysis_version='test-v1', dataset_sha256='b' * 64, dataset_identifier='SYNTHETIC TEST ONLY',
             scope='full_log', activities=['A', 'B', 'C'], evidence=evidence, unavailable=[], limitations=LIMITATIONS,
             high_delay_transitions=high_delay_summary(transitions, min_frequency=1))
    p['package_id'] = fingerprint(p)
    return validate_package(p)


def gap_item(package, source, target):
    return next(e for e in package['evidence'] if e['kind'] == 'observed_gap'
                and (e['facts']['source'], e['facts']['target']) == (source, target))


def gap_proposal(package, source='B', target='C'):
    evidence = gap_item(package, source, target)
    only = dict(package, evidence=[evidence])
    rec = mock_response(only)['recommendations'][0]
    assert rec['intervention_type'] == 'observed_gap_scale_adjustment'
    return rec


def check(package, rec):
    return validate_output(canonical({'recommendations': [rec], 'abstention_reason': ''}), package)


# --- Step 2: what the LLM receives ----------------------------------------------------------------------------

def test_prompt_payload_carries_bounded_top5_high_delay_block(package):
    payload = json.loads(messages_for(package, 1)[1]['content'])
    block = payload['high_delay_transitions']
    assert block['note'] == HIGH_DELAY_NOTE and 'not active work time' in block['note']
    assert len(block['transitions']) <= 5
    assert set(block['transitions'][0]) == {'transition', 'occurrences', 'median_hours', 'p95_hours', 'delay_share_pct'}
    assert block['transitions'][0]['transition'] == package['high_delay_transitions']['transitions'][0]['transition']
    assert 'CASE-' not in canonical(payload)  # aggregates only, no case identifiers
    assert 'high_delay_transitions' in system_prompt() and 'not active work time' in system_prompt()


def test_old_1_0_package_sends_no_high_delay_block(package):
    old = {k: v for k, v in package.items() if k not in ('high_delay_transitions', 'package_id')}
    old['schema_version'] = '1.0'
    old['package_id'] = fingerprint(old)
    assert 'high_delay_transitions' not in json.loads(messages_for(validate_package(old), 1)[1]['content'])


class Adapter:
    def __init__(self, content):
        self.content, self.calls = content, 0

    def complete(self, **kwargs):
        self.calls += 1
        return {'content': self.content, 'finish_reason': 'stop', 'usage': {'input_tokens': 10, 'output_tokens': 20}}


def test_stored_generation_records_prompt_and_schema_versions(package, tmp_path):
    adapter = Adapter(canonical({'recommendations': [gap_proposal(package)], 'abstention_reason': ''}))
    client = LLMClient(LLMConfig(provider='injected-test-only', model='fixture-model', **BUDGET), adapter)
    result = generate_recommendations(package, client, RecommendationRepository(tmp_path / 'r.sqlite3'))
    metadata = result['metadata']
    assert PROMPT_VERSION == '2.3' and metadata['prompt_version'] == '2.3'
    assert metadata['evidence_schema_version'] == '1.1' and metadata['recommendation_schema_version'] == '1.0'
    assert len(metadata['prompt_sha256']) == 64


# --- Step 3: simulation-compatible by construction --------------------------------------------------------------

def test_valid_gap_and_repetition_recommendations_pass(package):
    assert check(package, gap_proposal(package))['recommendations']
    repetition = mock_response(dict(package, evidence=[package['evidence'][0]]))['recommendations'][0]
    assert check(package, repetition)['recommendations']


@pytest.mark.parametrize('field,value,reason', [
    ('intervention_type', 'staff_capacity_adjustment', 'unknown intervention'),
    ('intervention_type', ['observed_gap_scale_adjustment', 'repeat_probability_adjustment'], 'more than one intervention'),
    ('parameter', 'service_time', 'unsupported parameter'),
    ('parameter', 'repeated_activity_probability', 'parameter of a different intervention'),
    ('target_activity', 'Invented activity', 'unknown activity'),
    ('affected_activities', ['B', 'Invented activity'], 'unknown activity'),
    ('proposed_scenarios', [{'name': 'conservative', 'relative_change': -0.6}], 'out of range (below -0.5)'),
    ('proposed_scenarios', [{'name': 'conservative', 'relative_change': 0}], 'out of range (zero)'),
    ('proposed_scenarios', [{'name': 'conservative', 'relative_change': 0.1}], 'out of range (positive)'),
    ('title', 'Investigate the 20 hour gap', 'invented statistic in title'),
    ('expected_mechanism', 'Might shorten the median gap of 19.5 hours.', 'invented statistic in mechanism'),
    ('assumptions', ['Hypothetical: about 40% of cases wait here.'], 'invented statistic in assumptions'),
    ('risks', ['Roughly 3 approvals could be skipped.'], 'invented statistic in risks'),
    ('evidence_ids', ['EV-00000000000000000000'], 'nonexistent evidence'),
    ('second_intervention', {'intervention_type': 'repeat_probability_adjustment'}, 'extra field'),
])
def test_rejections(package, field, value, reason):
    rec = gap_proposal(package)
    rec[field] = value
    with pytest.raises(RecommendationError):
        check(package, rec)


def test_unknown_transition_is_rejected(package):
    # A -> C never occurs as a directly-follows transition: no observed_gap finding can bind it.
    rec = gap_proposal(package, 'B', 'C')
    rec['affected_activities'] = ['A', 'C']
    with pytest.raises(RecommendationError):
        check(package, rec)
    # Citing the A -> B finding while targeting C is also rejected.
    rec = gap_proposal(package, 'B', 'C')
    rec['evidence_ids'] = [gap_item(package, 'A', 'B')['evidence_id']]
    with pytest.raises(RecommendationError):
        check(package, rec)


def test_approved_high_delay_gap_recommendation_maps_to_gap_engine(package, tmp_path):
    from smartbpm.simulation.gap_scenario import ENGINE
    repository = RecommendationRepository(tmp_path / 'r.sqlite3')
    adapter = Adapter(canonical({'recommendations': [gap_proposal(package)], 'abstention_reason': ''}))
    generate_recommendations(package, LLMClient(LLMConfig(provider='injected-test-only', model='fixture-model', **BUDGET), adapter), repository)
    rid = repository.recommendations()[0]['recommendation_id']
    assert repository.recommendations()[0]['review_status'] == 'pending'
    assert approved_specs(repository, engine=ENGINE) == []
    with pytest.raises(ValueError, match='human approval'):
        intervention_for_simulation(repository, rid, engine=ENGINE, dataset_sha256='b' * 64)
    repository.review(rid, 'approved', 'Hypothetical gap scenario reviewed for a retrospective sensitivity test only.', 'Test reviewer')
    spec = approved_specs(repository, engine=ENGINE)[0]
    assert spec['simulation_ready'] and (spec['source_activity'], spec['target_activity']) == ('B', 'C')
    assert deepcopy(spec['engine']) == ENGINE


def test_cache_key_depends_on_evidence_prompt_version_and_rag_toggle(package, monkeypatch):
    from smartbpm import recommendation_service
    from smartbpm.recommendation_llm import groq_config
    config = groq_config('')
    base = recommendation_service.request_key(package, config)[0]
    assert recommendation_service.request_key(package, config)[0] == base  # deterministic: reruns reuse
    assert recommendation_service.request_key(package, groq_config('another-key'))[0] == base  # never the credential
    other = {k: v for k, v in package.items() if k != 'package_id'}
    other['evidence'] = package['evidence'][:1]
    other['package_id'] = fingerprint(other)
    assert recommendation_service.request_key(other, config)[0] != base
    monkeypatch.setattr(recommendation_service, 'system_prompt', lambda **kw: system_prompt(**kw).replace('2.3', '2.4'))
    assert recommendation_service.request_key(package, config)[0] != base
