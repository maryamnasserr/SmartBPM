"""Block 5 step 5: mocked end-to-end recommendation pipeline on the REAL evidence package.

evidence (incl. high-delay) -> optional RAG -> prompt build -> mocked Groq -> validation -> stored candidate
(pending review) -> blocked from simulation until a human approves. No network: requests is patched to fail.
"""
import json
from pathlib import Path

import pytest

from smartbpm.recommendation_evidence import canonical, retrieve, select_evidence
from smartbpm.recommendation_llm import LLMClient, LLMConfig
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import mock_response
from smartbpm.simulation_interventions import approved_specs, intervention_for_simulation

ROOT = Path(__file__).resolve().parents[1]
SOURCE, TARGET = 'Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'


@pytest.fixture(scope='module')
def real_package():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    return retrieve(ROOT, include_ml=False)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import requests
    monkeypatch.setattr(requests, 'post', lambda *a, **k: pytest.fail('Unexpected HTTP request'))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)


class MockGroq:
    """Stands in for GroqAdapter: records the exact messages and returns a fixed completion."""
    def __init__(self, content):
        self.content, self.messages = content, []

    def complete(self, *, messages, schema, config):
        self.messages.append(messages)
        return {'content': self.content, 'finish_reason': 'stop', 'usage': {'input_tokens': 1000, 'output_tokens': 300}}


def selection(package):
    """High-delay #3 (bindable only because Block 5 adds top-5 high-delay findings) + the repetition finding."""
    gap = next(e for e in package['evidence'] if e['kind'] == 'observed_gap'
               and (e['facts']['source'], e['facts']['target']) == (SOURCE, TARGET))
    assert gap['method'].startswith('high_delay_transitions')
    repeat = next(e for e in package['evidence'] if e['kind'] == 'repetition')
    return select_evidence(package, [gap['evidence_id'], repeat['evidence_id']]), gap


def proposal(chosen, gap, rag=None):
    rec = mock_response(dict(chosen, evidence=[gap]))['recommendations'][0]
    if rag is not None:
        passage = rag['passages'][0]
        rec['source_citations'] = [{'source_id': passage['source_id'], 'passage_id': passage['passage_id']}]
    return canonical({'recommendations': [rec], 'abstention_reason': ''})


def run(chosen, gap, tmp_path, rag=None):
    groq = MockGroq(proposal(chosen, gap, rag))
    client = LLMClient(LLMConfig(provider='groq', model='openai/gpt-oss-20b', api_key='TEST-ONLY', timeout=30,
                                 max_tokens=2048, context_tokens=8192, retries=0), groq)
    repository = RecommendationRepository(tmp_path / 'review.sqlite3')
    result = generate_recommendations(chosen, client, repository, rag=rag)
    return groq, repository, result


def assert_stored_pending_and_gated(repository, result, chosen):
    from smartbpm.simulation.gap_scenario import ENGINE
    record = repository.recommendations()[0]
    assert record['review_status'] == 'pending'
    assert record['content']['intervention_type'] == 'observed_gap_scale_adjustment'
    assert (record['content']['target_activity'], set(record['content']['affected_activities'])) == (TARGET, {SOURCE, TARGET})
    metadata = result['metadata']
    assert metadata['prompt_version'] == '2.2' and metadata['evidence_schema_version'] == '1.1'
    assert not metadata['mock'] and metadata['live_call_succeeded']  # mocked transport, real client path
    assert approved_specs(repository, engine=ENGINE) == []
    with pytest.raises(ValueError, match='human approval'):
        intervention_for_simulation(repository, record['recommendation_id'], engine=ENGINE,
                                    dataset_sha256=chosen['dataset_sha256'])


@pytest.mark.integration
def test_mocked_groq_only_pipeline(real_package, tmp_path):
    chosen, gap = selection(real_package)
    groq, repository, result = run(chosen, gap, tmp_path)
    payload = json.loads(groq.messages[0][1]['content'])
    assert len(groq.messages) == 1 and 'untrusted_retrieved_knowledge' not in payload
    assert [r['transition'] for r in payload['high_delay_transitions']['transitions']][0] == 'Request Payment → Payment Handled'
    assert {e['evidence_id'] for e in payload['untrusted_evidence']} == {e['evidence_id'] for e in chosen['evidence']}
    assert 'rag' not in result['metadata']
    assert_stored_pending_and_gated(repository, result, chosen)


@pytest.mark.integration
def test_mocked_groq_plus_rag_pipeline(real_package, tmp_path):
    from smartbpm.rag_knowledge import load_knowledge
    from smartbpm.rag_retrieval import retrieve_context
    chosen, gap = selection(real_package)
    rag = retrieve_context(load_knowledge(ROOT / 'data/rag_knowledge'), chosen)
    assert rag['passages'], 'retrieval should return domestic passages for this selection'
    groq, repository, result = run(chosen, gap, tmp_path, rag=rag)
    payload = json.loads(groq.messages[0][1]['content'])
    assert payload['untrusted_retrieved_knowledge']['passages'] == rag['passages']
    assert 'high_delay_transitions' in payload
    assert result['metadata']['rag']['passages'] == rag['passages']
    cited = repository.recommendations()[0]['content']['source_citations']
    assert {(c['source_id'], c['passage_id']) for c in cited} <= {(p['source_id'], p['passage_id']) for p in rag['passages']}
    assert_stored_pending_and_gated(repository, result, chosen)


@pytest.mark.integration
def test_same_inputs_reuse_and_rag_toggle_changes_key(real_package, tmp_path):
    """Step 8: one generation per (evidence, prompt version, RAG on/off) key; reruns reuse it."""
    from smartbpm.rag_knowledge import load_knowledge
    from smartbpm.rag_retrieval import retrieve_context
    chosen, gap = selection(real_package)
    rag = retrieve_context(load_knowledge(ROOT / 'data/rag_knowledge'), chosen)
    repository = RecommendationRepository(tmp_path / 'review.sqlite3')
    plain, grounded = MockGroq(proposal(chosen, gap)), MockGroq(proposal(chosen, gap, rag))
    config = LLMConfig(provider='groq', model='openai/gpt-oss-20b', api_key='TEST-ONLY', timeout=30,
                       max_tokens=2048, context_tokens=8192, retries=0)
    first = generate_recommendations(chosen, LLMClient(config, plain), repository, return_status=True)
    again = generate_recommendations(chosen, LLMClient(config, plain), repository, return_status=True)
    with_rag = generate_recommendations(chosen, LLMClient(config, grounded), repository, rag=rag, return_status=True)
    assert (first[1], again[1], with_rag[1]) == (False, True, False)
    assert len(plain.messages) == 1 and len(grounded.messages) == 1
    assert first[0]['request_key'] == again[0]['request_key'] != with_rag[0]['request_key']
