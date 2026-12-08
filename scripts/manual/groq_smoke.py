"""Manual live Groq smoke check through the app's own requests-based client.

Uses smartbpm.recommendation_llm.load_config/GroqAdapter: the same endpoint, model,
timeout, token cap and no-retry policy as the AI Recommendations page. No extra SDK.

Refuses to run unless BOTH are present:
  * the explicit --live flag, and
  * GROQ_API_KEY in the backend environment.

    .\\.venv\\Scripts\\python.exe scripts/manual/groq_smoke.py --live

Sends one tiny, synthetic prompt (no event-log data). Nothing is saved.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]

MESSAGES = [
    {'role': 'system', 'content': 'You are a connectivity check. Reply only with a JSON object.'},
    {'role': 'user', 'content': 'Return {"status": "ok"} and nothing else.'},
]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--live', action='store_true', help='required: confirm that one live Groq request may be sent')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / 'src'))
    from smartbpm.recommendation_llm import GroqAdapter, ProviderError, load_config
    if not args.live:
        print('Refusing to run: pass --live to confirm one live Groq request. No request was sent.')
        return 2
    from smartbpm.env_config import load_env
    load_env()
    config = load_config(provider='groq')
    if config.provider != 'groq':
        print('Refusing to run: GROQ_API_KEY is not set in this environment. No request was sent.')
        return 2
    print(f'Sending one request to Groq (model {config.model}, timeout {config.timeout:g}s, no retries)...', flush=True)
    try:
        result = GroqAdapter().complete(messages=MESSAGES, schema={}, config=config)
    except ProviderError as error:
        print(f'Request failed: {error}')
        return 1
    print('finish_reason:', result['finish_reason'])
    print('usage:', json.dumps(result['usage']))
    print('content:', result['content'][:500])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
