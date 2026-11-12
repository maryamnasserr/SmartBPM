"""One-shot verification through the real Streamlit page, never the standalone demo.

Uses backend environment credentials if present. No automatic retry; records
only safe UI messages, request counts and validated recommendation content.
"""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'src'))


def main():
    import requests
    from streamlit.testing.v1 import AppTest
    from smartbpm.ui_recommendations import repository_for
    calls = 0
    real_post = requests.post
    def counted_post(url, *args, **kwargs):
        nonlocal calls
        if url == 'https://api.groq.com/openai/v1/chat/completions':
            calls += 1
            if calls > 1:
                raise RuntimeError('Day 29 verification permits at most one live request')
        return real_post(url, *args, **kwargs)
    result = {'credential_present': bool(os.environ.get('GROQ_API_KEY', '').strip()),
              'live_request_count': 0, 'live_success_inside_streamlit': False}
    with patch('requests.post', counted_post):
        app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=120).run()
        app.sidebar.radio[0].set_value('AI Recommendations').run()
        def button(label):
            return next(b for b in app.button if b.label == label)
        button('Load verified evidence').click().run()
        result['evidence_loaded'] = bool(app.session_state['rec_package']) and not app.exception
        button('Generate recommendations').click().run()
        result['live_request_count'] = calls
        result['ui_exceptions'] = len(app.exception)
        result['errors'] = [item.value for item in app.error]
        result['success_messages'] = [item.value for item in app.success]
        result['live_success_inside_streamlit'] = calls == 1 and not app.exception and not app.error
        # Only repeat after success; this must be a cache hit and must not call Groq.
        if result['live_success_inside_streamlit']:
            button('Generate recommendations').click().run()
            result['reuse_without_second_request'] = calls == 1 and any('Reused saved result' in item.value for item in app.info)
        if not result['credential_present']:
            result['blocked_reason'] = 'GROQ_API_KEY is not available in the backend environment. No live request attempted.'
    repository = repository_for(ROOT)
    result['real_recommendations'] = [
        {'recommendation_id': r['recommendation_id'], 'content': r['content'],
         'observed_problem': r['observed_problem'], 'review_status': r['review_status']}
        for r in repository.recommendations() if not r['generation']['metadata']['mock']]
    path = ROOT/'outputs/reports/day29/live_verification.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
    return 0 if not app.exception and (result['live_success_inside_streamlit'] or not result['credential_present']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
