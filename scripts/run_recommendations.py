"""Explicit offline workflow or opt-in real generation; never installs a model."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from smartbpm.recommendation_evidence import retrieve, select_evidence
from smartbpm.recommendation_llm import LLMClient, load_config, ProviderError
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Call configured provider; may incur charges for external providers')
    parser.add_argument('--status', action='store_true', help='Check provider/model availability; does not prove generation')
    args = parser.parse_args()
    config = load_config()
    if args.status:
        print(json.dumps(LLMClient(config).status(), indent=2))
        return 0
    if args.live and config.provider == 'mock':
        print('Live test refused: configured provider is mock.')
        return 1
    client = LLMClient(config if args.live else replace(config, provider='mock'))
    try:
        package = retrieve(ROOT, include_ml=True)
        if package['unavailable']:
            print('ML/XAI unavailable; repair artifact verification before the full-stage CLI demonstration.')
            return 1
        # One real repetition finding plus selected-model and global-XAI context.
        selection = [e['evidence_id'] for e in package['evidence'] if e['kind'] == 'repetition'][:1]
        selection += [e['evidence_id'] for e in package['evidence'] if e['kind'] in ('predictive_association', 'global_xai')]
        package = select_evidence(package, selection)
        repository = RecommendationRepository(ROOT/'outputs/recommendations/recommendations.sqlite3')
        generation = generate_recommendations(package, client, repository)
        result = {'generation_id': generation['generation_id'], 'metadata': generation['metadata'],
                  'output': generation['output'], 'evidence_package_id': package['package_id']}
        output = ROOT/'outputs/reports/day13_15'
        output.mkdir(parents=True, exist_ok=True)
        (output/('live_generation.json' if args.live else 'MOCK_generation.json')).write_text(
            json.dumps(result, indent=2, allow_nan=False), encoding='utf-8')
        print(json.dumps(result, indent=2))
        return 0
    except (ProviderError, RecommendationError, OSError, ValueError, KeyError):
        print('Generation failed; no valid recommendation saved. Check provider availability, evidence integrity, context budget and schema support. No live success is claimed.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
