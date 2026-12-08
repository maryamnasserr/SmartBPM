"""Groq transport contract, safe failures and explicit-action UI; no live calls."""
import json
from unittest.mock import Mock
import pytest
from test_recommendations import package, completion
from smartbpm.recommendation_llm import LLMClient, load_config, ProviderError
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_repository import RecommendationRepository


@pytest.fixture(autouse=True)
def _groq_provider(monkeypatch):
    """This module covers the Groq path, kept selectable to reproduce earlier results (default provider is OpenAI)."""
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')



@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-SECRET')
    return load_config()


def response(status=200, payload=None):
    value = Mock(status_code=status)
    value.json.return_value = payload
    value.__enter__ = Mock(return_value=value)
    value.__exit__ = Mock(return_value=False)
    return value


def test_groq_request_cache_and_redaction(configured, package, monkeypatch, tmp_path):
    fixture = completion(package)
    post = Mock(return_value=response(payload={
        'choices': [{'message': {'content': fixture['content']}, 'finish_reason': 'stop'}],
        'usage': {'prompt_tokens': 50, 'completion_tokens': 200}}))
    monkeypatch.setattr('requests.post', post)
    client = LLMClient(configured)
    assert not client.status()['connected'] and not post.called
    repo = RecommendationRepository(tmp_path/'r.sqlite3')
    result = generate_recommendations(package, client, repo)
    assert generate_recommendations(package, client, repo) == result
    assert post.call_count == 1
    args = post.call_args.kwargs
    assert args['timeout'] == 30 and args['allow_redirects'] is False
    assert args['json']['model'] == 'openai/gpt-oss-20b'
    assert args['json']['max_completion_tokens'] == 2048
    assert args['json']['response_format'] == {'type': 'json_object'}
    assert 'TEST-SECRET' not in json.dumps(result)
    assert 'TEST-SECRET' not in repr(configured)
    supplied = json.loads(args['json']['messages'][1]['content'])
    assert supplied['untrusted_evidence'][0]['facts'] == package['evidence'][0]['facts']
    assert 'events' not in supplied
    generate_recommendations(package, client, repo, maximum=2)
    assert post.call_count == 2


@pytest.mark.parametrize('status,message', [(401,'authentication'),(403,'access'),(429,'rate limit'),
    (404,'model is unavailable'),(400,'rejected'),(503,'unavailable')])
def test_groq_errors_safe_single_call(configured, package, monkeypatch, caplog, status, message):
    post = Mock(return_value=response(status, {'error': 'TEST-SECRET raw body'}))
    monkeypatch.setattr('requests.post', post)
    with pytest.raises(ProviderError, match=message) as error:
        LLMClient(configured).generate(package)
    assert post.call_count == 1
    assert 'TEST-SECRET' not in str(error.value) + caplog.text


def test_timeout_invalid_and_truncated(configured, package, monkeypatch, tmp_path):
    import requests
    from smartbpm.recommendation_validation import RecommendationError
    for payload, exception in [(None, requests.Timeout('TEST-SECRET')),
        ({}, None), ({'choices':[{'message':{'content':'{}'},'finish_reason':'length'}]}, None)]:
        post = Mock(side_effect=exception, return_value=response(payload=payload))
        monkeypatch.setattr('requests.post', post)
        with pytest.raises(ProviderError):
            LLMClient(configured).generate(package)
        assert post.call_count == 1
    post = Mock(return_value=response(payload={'choices':[{'message':{'content':'{}'},'finish_reason':'stop'}]}))
    monkeypatch.setattr('requests.post', post)
    repo = RecommendationRepository(tmp_path/'r.sqlite3')
    with pytest.raises(RecommendationError):
        generate_recommendations(package, LLMClient(configured), repo)
    assert post.call_count == 1 and not repo.generations()


@pytest.mark.integration
def test_ui_only_generates_on_click(configured, package, monkeypatch, tmp_path):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(tmp_path/'ui.sqlite3'))
    monkeypatch.setattr('smartbpm.ui_recommendations.retrieve', lambda *a, **k: package)
    post = Mock(return_value=response(payload={'choices':[
        {'message':{'content':completion(package)['content']}, 'finish_reason':'stop'}]}))
    monkeypatch.setattr('requests.post', post)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    def button(label):
        return next(b for b in app.button if b.label == label)
    button('Load verified evidence').click().run()
    assert not app.exception and not post.called
    button('Generate recommendations').click().run()
    assert not app.exception and post.call_count == 1
    assert any('New Groq result received and validated' in item.value for item in app.info)
    assert next(m for m in app.metric if m.label == 'Saved proposals').value == '1'
    button('Generate recommendations').click().run()
    assert not app.exception and post.call_count == 1
    assert any('Reused saved result; no Groq request made' in item.value for item in app.info)
