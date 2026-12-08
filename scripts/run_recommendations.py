"""Inspect recommendation readiness or export evidence; never generate fixtures implicitly."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from smartbpm.recommendation_evidence import retrieve
from smartbpm.recommendation_llm import LLMClient, load_config, ProviderError
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError
from smartbpm.recommendation_repository import RecommendationRepository


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--status', action='store_true', help='Report local configuration without any network request')
    parser.add_argument('--live', action='store_true', help='Explicitly request one recommendation from the configured provider, reusing saved results for unchanged inputs')
    parser.add_argument('--export-evidence', type=Path, help='Write verified aggregate evidence JSON; no LLM call')
    args = parser.parse_args(argv)
    from smartbpm.env_config import load_env
    load_env()
    if args.live:
        try:
            client = LLMClient(load_config())
        except ProviderError as exc:
            print(str(exc))
            return 2
        if not client.configured:
            print(client.status()['message'])
            return 2
        try:
            from smartbpm.recommendation_evidence import select_evidence
            package = retrieve(ROOT, include_ml=False)
            selected = [e['evidence_id'] for e in package['evidence']
                        if e['kind'] in ('historical_summary', 'repetition', 'observed_gap')][:4]
            result = generate_recommendations(select_evidence(package, selected), client, RecommendationRepository(Path(os.environ.get('SMARTBPM_RECOMMENDATION_DB', str(ROOT/'outputs/recommendations/recommendations.sqlite3')))))
            print(json.dumps(result['output'], indent=2))
            return 0
        except (ProviderError, RecommendationError) as exc:
            print(str(exc))
            return 2
        except (OSError, ValueError):
            print('Evidence or storage unavailable; verify analytical artifacts. No unvalidated output displayed.')
            return 1
    if args.export_evidence:
        try:
            package = retrieve(ROOT, include_ml=True, local_case=False)
            args.export_evidence.parent.mkdir(parents=True, exist_ok=True)
            args.export_evidence.write_text(json.dumps(package, indent=2, allow_nan=False), encoding='utf-8')
            print(f'Verified evidence exported; {len(package["unavailable"])} unavailable evidence sources. No recommendations generated.')
            return 0
        except (OSError, ValueError, KeyError, TypeError):
            print('Evidence export failed; verify the analytical artifacts. No recommendations generated.')
            return 1
    try:
        print(json.dumps(LLMClient(load_config()).status(), indent=2))
    except ProviderError as exc:
        print(str(exc))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
