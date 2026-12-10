"""Manual live try of LLM-A (free recommender, prompt v4.0) on the real verified evidence package.

Sends exactly ONE request (historical evidence only, no ML items, no RAG). Nothing is saved to the recommendation
store; the answer is printed and written to outputs/two_stage/llm_a_try.json for your review. Requires --live.

    python scripts/manual/llm_a_try.py --live
    python scripts/manual/llm_a_try.py --live --max 2
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--live', action='store_true', help='required: confirm one live OpenAI request')
    parser.add_argument('--max', type=int, default=3, help='maximum recommendations (1-3)')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / 'src'))
    if not args.live:
        print('Refusing to run: pass --live to confirm one live OpenAI request. No request was sent.')
        return 2
    from smartbpm.env_config import load_env
    from smartbpm.pathway.clients import stage_client
    from smartbpm.pathway.recommender import generate_recommendations
    from smartbpm.recommendation_evidence import retrieve, select_evidence
    from smartbpm.recommendation_llm import load_config
    load_env()
    config = load_config(provider='openai')
    if not config.api_key:
        print('Refusing to run: OPENAI_API_KEY is not set (.env). No request was sent.')
        return 2
    package = retrieve(ROOT, include_ml=False)
    historical = [e['evidence_id'] for e in package['evidence'] if e['kind'] in ('historical_summary', 'repetition', 'observed_gap')]
    package = select_evidence(package, historical)
    print(f'Evidence items sent: {len(package["evidence"])} (historical only). One request to {config.model}...',
          flush=True)
    result = generate_recommendations(stage_client(config, 'llm_a'), package, args.max)
    out = ROOT / 'outputs/two_stage/llm_a_try.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'ok': result.ok, 'recommendations': result.recommendations,
                               'abstention_reason': result.abstention_reason, 'errors': result.errors,
                               'warnings': result.warnings, 'provenance': result.provenance}, indent=2,
                              ensure_ascii=False), encoding='utf-8')
    print('ok:', result.ok, '| model:', result.provenance.get('model'), '| usage:', result.provenance.get('usage'))
    for e in result.errors:
        print('ERROR:', e)
    for w in result.warnings:
        print('warning:', w)
    for i, r in enumerate(result.recommendations, 1):
        print(f'\n[{i}] {r["title"]}\n  idea: {r["idea"]}\n  process change: {r.get("process_change", "")}\n  mechanism: {r["mechanism"]}\n'
              f'  affected: {r["affected_cases"]}\n  controls: {r["controls_affected"]}\n'
              f'  not in log: {r["needs_data_not_in_log"]}')
    if result.abstention_reason:
        print('abstained:', result.abstention_reason)
    print(f'\nFull answer saved to {out.relative_to(ROOT)}')
    return 0 if result.ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
