"""Orchestrate retrieval snapshots, bounded model calls, validation and persistence."""
from dataclasses import asdict
from pathlib import Path
from threading import Lock

from smartbpm.recommendation_evidence import fingerprint, validate_package
from smartbpm.recommendation_validation import RecommendationError, validate_output
from smartbpm.recommendation_llm import PROMPT_VERSION, system_prompt

# Bound memory and coalesce simultaneous identical clicks across Streamlit sessions
# in this process. SQLite remains the immutable persistence authority.
_REQUEST_LOCKS = [Lock() for _ in range(32)]


def request_key(package, config, maximum=1, rag=None):
    """Cache identity of one generation request: (key, prompt_hash, contract_hash).

    Covers the evidence package, model settings (never credentials), suggestion count, rendered prompt,
    output schema/catalogue/validator code and, when RAG is on, the exact retrieved context.
    """
    validate_package(package)
    if type(maximum) is not int or not 1 <= maximum <= 3:
        raise ValueError('Choose between one and three suggestions')
    config = asdict(config)   # includes provider and model, so each provider/model pair has its own cache entry
    config.pop('api_key', None)
    if config.get('reasoning_effort') is None:
        config.pop('reasoning_effort', None)   # field added with OpenAI; keeps earlier Groq request keys identical
    # Credentials and transport details never enter persisted request identity.
    prompt_hash = fingerprint(system_prompt(rag=rag is not None))  # the exact prompt this arm receives
    contract_hash = fingerprint([(Path(__file__).parent/'schemas/recommendations-v1.json').read_text(),
                                 (Path(__file__).parent/'interventions_catalog.py').read_text(),
                                 (Path(__file__).parent/'recommendation_validation.py').read_text()])
    key = fingerprint([package['package_id'], config, maximum, prompt_hash, contract_hash])
    if rag is not None:
        from smartbpm.rag_validation import validate_context
        validate_context(rag, package['package_id'], require_passages=True)
        key = fingerprint([key, rag, rag_code_hash_for_metadata()])
    return key, prompt_hash, contract_hash


def generate_recommendations(package, client, repository, maximum=1, *, return_status=False, rag=None):
    key, prompt_hash, contract_hash = request_key(package, client.config, maximum, rag)
    with _REQUEST_LOCKS[int(key[:8],16) % len(_REQUEST_LOCKS)]:
        return _generate(package, client, repository, maximum, return_status, rag,
                         key, prompt_hash, contract_hash)


def _generate(package, client, repository, maximum, return_status, rag, key, prompt_hash, contract_hash):
    previous = repository.by_request(key)
    if previous:
        return (previous, True) if return_status else previous
    usages, costs = [], []
    # One generation per explicit action; invalid output never triggers another call.
    for attempt in range(1):
        text, metadata = client.generate(package, maximum, rag=rag) if rag is not None else client.generate(package, maximum)
        usages.append(metadata['usage'])
        costs.append(metadata['estimated_cost'])
        try:
            output = validate_output(text, package, maximum, rag=rag)
        except RecommendationError:
            repository.log_validation(key, False, 'Structured/grounding validation rejected output')
            if attempt == 0:
                raise RecommendationError('Model output failed validation. No recommendations saved. Review the evidence and explicitly try again.') from None
            continue
        repository.log_validation(key, True, 'Schema, evidence references, activities, parameters and conservative safety checks passed; semantic human review required')
        metadata.update(validation_contract_sha256=contract_hash, prompt_version=PROMPT_VERSION, prompt_sha256=prompt_hash, schema_version='1.0',
            evidence_schema_version=package['schema_version'], recommendation_schema_version='1.0',
            validation_attempts=attempt+1, usage_by_attempt=usages, configured_temperature=client.config.temperature,
            total_estimated_cost=sum(costs) if all(c is not None for c in costs) else None,
            quality_status='mechanically_validated_human_review_required')
        if rag is not None:
            metadata.update(rag=rag, rag_code_sha256=rag_code_hash_for_metadata(),
                            rag_prompt_version='1.0')
        result = repository.save(key, package, output, metadata)
        return (result, False) if return_status else result


def rag_code_hash_for_metadata():
    assets = Path(__file__).parent
    return fingerprint([(assets/name).read_text(encoding='utf-8') for name in
        ('rag_knowledge.py','rag_retrieval.py','rag_context.py','rag_validation.py')])
