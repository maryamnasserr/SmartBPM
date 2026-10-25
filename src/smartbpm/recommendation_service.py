"""Orchestrate retrieval snapshots, bounded model calls, validation and persistence."""
from dataclasses import asdict
from pathlib import Path

from smartbpm.recommendation_evidence import fingerprint, validate_package
from smartbpm.recommendation_validation import RecommendationError, validate_output


def generate_recommendations(package, client, repository, maximum=1):
    validate_package(package)
    if type(maximum) is not int or not 1 <= maximum <= 3:
        raise ValueError('Choose between one and three suggestions')
    config = asdict(client.config)
    config.pop('api_key', None)
    # Do not persist provider URLs, credentials or headers. URL identity is hashed.
    config['base_url'] = fingerprint(config['base_url'])
    prompt_hash = fingerprint((Path(__file__).parent/'prompts/process_analyst_v1.txt').read_text())
    key = fingerprint([package['package_id'], config, maximum, prompt_hash])
    previous = repository.by_request(key)
    if previous:
        return previous
    usages, costs = [], []
    # At most two generation attempts for structural/grounding failures. Transport
    # retry limits apply independently; no raw invalid output is ever persisted.
    for attempt in range(2):
        text, metadata = client.generate(package, maximum)
        usages.append(metadata['usage'])
        costs.append(metadata['estimated_cost'])
        try:
            output = validate_output(text, package, maximum)
        except RecommendationError:
            repository.log_validation(key, False, 'Structured/grounding validation rejected output')
            if attempt == 1:
                raise RecommendationError('Model output failed validation twice. No recommendations saved. Reduce scope or try another model.') from None
            continue
        repository.log_validation(key, True, 'Schema, evidence references, activities, parameters and conservative safety checks passed; semantic human review required')
        metadata.update(prompt_version='1.0', prompt_sha256=prompt_hash, schema_version='1.0',
            validation_attempts=attempt+1, usage_by_attempt=usages, configured_temperature=client.config.temperature,
            total_estimated_cost=sum(costs) if all(c is not None for c in costs) else None,
            quality_status='mechanically_validated_human_review_required')
        return repository.save(key, package, output, metadata)
