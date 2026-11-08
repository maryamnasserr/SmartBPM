"""Day 29 cache invalidation, approval revocation and fail-closed handoff."""
from copy import deepcopy
import pytest
from test_recommendations import package, FakeAdapter, adapter_config, completion
from smartbpm.recommendation_evidence import evidence_id, fingerprint
from smartbpm.recommendation_llm import LLMClient
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.simulation_interventions import approved_specs, intervention_for_simulation


def test_evidence_change_invalidates_and_reports_reuse(package, tmp_path):
    repo = RecommendationRepository(tmp_path/'cache.sqlite3')
    other = deepcopy(package)
    body = other['evidence'][0]; body.pop('evidence_id'); body['facts']['cases'] = 4
    body['evidence_id'] = evidence_id(body)
    other['package_id'] = fingerprint({k:v for k,v in other.items() if k != 'package_id'})
    adapter = FakeAdapter([completion(package), completion(other)])
    client = LLMClient(adapter_config(), adapter)
    first, reused = generate_recommendations(package, client, repo, return_status=True)
    assert not reused and len(adapter.calls) == 1
    second, reused = generate_recommendations(package, client, repo, return_status=True)
    assert reused and first == second and len(adapter.calls) == 1
    changed, reused = generate_recommendations(other, client, repo, return_status=True)
    assert not reused and changed['generation_id'] != first['generation_id'] and len(adapter.calls) == 2


def test_approval_rejection_and_compact_spec(package, tmp_path):
    repo = RecommendationRepository(tmp_path/'approval.sqlite3')
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)
    rid = repo.recommendations()[0]['recommendation_id']
    assert not approved_specs(repo)
    kwargs = dict(engine='trace-bootstrap-1.0', dataset_sha256=package['dataset_sha256'])
    with pytest.raises(ValueError, match='human approval'):
        intervention_for_simulation(repo, rid, **kwargs)
    repo.review(rid, 'approved', 'Reviewed evidence, assumptions and feasibility; not a proven benefit.')
    specs = approved_specs(repo)
    assert len(specs) == 1
    spec = specs[0]
    assert spec['support_status'] == 'unsupported' and not spec['simulation_ready']
    assert spec['source_activity'] is None and spec['parameter_units'] == 'case_fraction'
    assert spec['relative_change_bounds'] == {'minimum': -.5, 'exclusive_maximum': 0}
    assert 'suggested_change' not in spec and 'generation_metadata' not in spec
    assert not repo.export_approved()['recommendations'][0]['simulation_ready']
    with pytest.raises(ValueError, match='do not implement'):
        intervention_for_simulation(repo, rid, **kwargs)
    with pytest.raises(ValueError, match='dataset'):
        intervention_for_simulation(repo, rid, engine='trace-bootstrap-1.0', dataset_sha256='wrong')
    repo.review(rid, 'rejected', 'Owner rejected the intervention.')
    assert not approved_specs(RecommendationRepository(repo.path))
    with pytest.raises(ValueError, match='human approval'):
        intervention_for_simulation(repo, rid, **kwargs)
