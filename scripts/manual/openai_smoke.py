"""Manual live OpenAI (GPT-6 Luna) smoke check through the app's own requests-based client.

Uses smartbpm.recommendation_llm.load_config + smartbpm.llm_providers.OpenAIClient: the same endpoint, model,
timeout, token cap, reasoning effort and no-retry policy as the AI Recommendations page. No provider SDK.

Refuses to run unless BOTH are present:
  * the explicit --live flag, and
  * OPENAI_API_KEY in the environment (loaded from .env).

    .\\.venv\\Scripts\\python.exe scripts/manual/openai_smoke.py --live

Sends one tiny, synthetic prompt (no event-log data) with a strict JSON schema. Nothing is saved.
The key is never printed.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]

MESSAGES = [
    {'role': 'system', 'content': 'You are a connectivity check. Reply only with the requested JSON object.'},
    {'role': 'user', 'content': 'Return status "ok".'},
]
SCHEMA = {'type': 'object', 'properties': {'status': {'type': 'string', 'enum': ['ok']}},
          'required': ['status'], 'additionalProperties': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--live', action='store_true',
                        help='required: confirm that one live OpenAI request may be sent')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / 'src'))
    from smartbpm.llm_providers import OpenAIClient, ProviderError
    from smartbpm.recommendation_llm import load_config
    if not args.live:
        print('Refusing to run: pass --live to confirm one live OpenAI request. No request was sent.')
        return 2
    from smartbpm.env_config import load_env
    load_env()
    config = load_config(provider='openai')
    if not config.api_key:
        print('Refusing to run: OPENAI_API_KEY is not set (.env). No request was sent.')
        return 2
    print(f'Sending one request to OpenAI (model {config.model}, timeout {config.timeout:g}s, '
          f'reasoning {config.reasoning_effort}, no retries)...', flush=True)
    try:
        result = OpenAIClient(config).generate(MESSAGES, SCHEMA)
    except ProviderError as error:
        print(f'Request failed: {error}')
        return 1
    print('model returned:', result.model)
    print('finish_reason:', result.finish_reason)
    print('usage:', json.dumps(result.usage))
    print('parsed JSON:', json.dumps(result.parsed))
    print('schema respected:', result.parsed == {'status': 'ok'})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
