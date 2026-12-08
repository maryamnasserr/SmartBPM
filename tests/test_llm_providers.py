"""Provider interface: selection, missing-key message, secret hygiene, OpenAI request/response mapping. No network."""
import json
import logging
import traceback

import pytest
import requests

from smartbpm import llm_providers as lp
from smartbpm import recommendation_llm as llm
from smartbpm.env_config import load_env
from smartbpm.recommendation_service import request_key
from test_recommendations import completion, package  # noqa: F401 (fixture)

FAKE_KEY = 'sk-TEST-ONLY-not-a-real-key-0123456789abcdef'   # obviously fake fixture


class FakeResponse:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body
    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False


def fake_post(monkeypatch, response=None, raises=None):
    """Patch requests.post; returns the list of captured calls (url, kwargs)."""
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs))
        if raises is not None:
            raise raises
        return response
    monkeypatch.setattr(requests, 'post', post)
    return calls


def openai_body(text, model='gpt-6-luna-2026-11-01', status='completed'):
    return {'id': 'resp_test', 'status': status, 'model': model,
            'incomplete_details': None if status == 'completed' else {'reason': 'max_output_tokens'},
            'output': [{'type': 'reasoning', 'summary': []},
                       {'type': 'message', 'role': 'assistant',
                        'content': [{'type': 'output_text', 'text': text, 'annotations': []}]}],
            'usage': {'input_tokens': 120, 'output_tokens': 300, 'output_tokens_details': {'reasoning_tokens': 64}}}


# --- (c) provider selection --------------------------------------------------------------------------------------

def test_default_provider_is_openai_gpt_6_luna(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', FAKE_KEY)
    config = llm.load_config()
    assert (config.provider, config.model, config.timeout, config.retries) == ('openai', 'gpt-6-luna', 60, 0)
    assert config.reasoning_effort == 'low' and config.temperature is None
    assert isinstance(llm.LLMClient(config).adapter, lp.OpenAIClient)


def test_provider_and_model_come_from_the_environment(monkeypatch):
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-groq-key')
    config = llm.load_config()
    assert config == llm.groq_config('TEST-ONLY-groq-key')          # unchanged Groq settings for reproduction
    assert isinstance(llm.LLMClient(config).adapter, lp.GroqClient)
    monkeypatch.setenv('SMARTBPM_LLM_MODEL', 'other-groq-model')
    assert llm.load_config().model == 'other-groq-model'
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', ' OpenAI ')
    assert llm.load_config().model == 'other-groq-model' and llm.load_config().provider == 'openai'
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'mock')
    assert llm.load_config().provider == 'mock'


def test_explicit_provider_ignores_the_model_override(monkeypatch):
    monkeypatch.setenv('SMARTBPM_LLM_MODEL', 'gpt-6-luna')
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-groq-key')
    assert llm.load_config(provider='groq').model == llm.GROQ_MODEL


def test_unknown_provider_is_a_clear_error(monkeypatch):
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'ollama')
    with pytest.raises(llm.ProviderError, match='Use one of: openai, groq, mock'):
        llm.load_config()


def test_cache_key_separates_provider_and_model_but_not_the_key(package):
    openai_a = request_key(package, llm.openai_config('one'))[0]
    assert openai_a == request_key(package, llm.openai_config('two'))[0]
    assert openai_a != request_key(package, llm.openai_config('one', model='gpt-6.1-terra'))[0]
    assert openai_a != request_key(package, llm.groq_config('one'))[0]
    key, prompt_hash, _ = request_key(package, llm.groq_config(''))
    assert prompt_hash == request_key(package, llm.openai_config(''))[1]   # same prompt, different cache entry


def test_groq_cache_key_unchanged_by_the_new_config_field(package):
    """Earlier Groq records stay reusable: the request identity has no reasoning_effort entry when it is unset."""
    from dataclasses import asdict
    from smartbpm.recommendation_evidence import fingerprint
    from smartbpm import recommendation_service as svc
    config = asdict(llm.groq_config(''))
    config.pop('api_key'); config.pop('reasoning_effort')
    key, prompt_hash, contract_hash = request_key(package, llm.groq_config(''))
    assert key == fingerprint([package['package_id'], config, 1, prompt_hash, contract_hash])
    assert svc is not None


# --- (a) missing key: clear message, no stack trace from the provider ---------------------------------------------

def test_missing_openai_key_gives_the_clear_message(monkeypatch, package):
    client = llm.LLMClient(llm.load_config())
    assert not client.configured
    assert 'Set OPENAI_API_KEY in .env' in client.status()['message']
    with pytest.raises(llm.ProviderError, match='Set OPENAI_API_KEY in .env'):
        client.generate(package)
    with pytest.raises(llm.ProviderError, match='Set OPENAI_API_KEY in .env'):
        lp.OpenAIClient(llm.openai_config('')).generate([{'role': 'user', 'content': 'x'}], {})
    assert llm.key_status() == 'OpenAI key: not found. Set OPENAI_API_KEY in .env'


def test_cli_reports_the_missing_key_without_a_traceback(capsys):
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('provider_cli', root / 'scripts/run_recommendations.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    assert module.main(['--live']) == 2
    out = capsys.readouterr().out
    assert 'Set OPENAI_API_KEY in .env' in out and 'Traceback' not in out


# --- (b) the key never appears in logs, exceptions, reprs or cache identity --------------------------------------

@pytest.mark.parametrize('failure', [
    dict(raises=requests.ConnectionError(f'connection to api failed, header Bearer {FAKE_KEY}')),
    dict(raises=requests.Timeout(f'timeout {FAKE_KEY}')),
    dict(response=FakeResponse(401, {'error': {'message': f'Incorrect API key provided: {FAKE_KEY}'}})),
    dict(response=FakeResponse(429, {'error': {'message': FAKE_KEY}})),
    dict(response=FakeResponse(500, {'error': {'message': FAKE_KEY}})),
    dict(response=FakeResponse(200, ValueError(FAKE_KEY))),
    dict(response=FakeResponse(200, {'status': 'completed', 'output': FAKE_KEY})),
])
def test_key_never_leaks_into_errors_or_logs(monkeypatch, caplog, package, failure):
    caplog.set_level(logging.DEBUG)
    calls = fake_post(monkeypatch, **failure)
    client = llm.LLMClient(llm.openai_config(FAKE_KEY))
    with pytest.raises(llm.ProviderError) as info:
        client.generate(package)
    shown = ''.join(traceback.format_exception(info.value)) + str(info.value) + repr(info.value)
    assert FAKE_KEY not in shown and FAKE_KEY not in caplog.text
    assert info.value.__cause__ is None and (info.value.__context__ is None or info.value.__suppress_context__)
    assert calls[0][1]['headers'] == {'Authorization': 'Bearer ' + FAKE_KEY}   # only place the key goes


def test_key_not_in_config_repr_status_or_request_identity(package):
    config = llm.openai_config(FAKE_KEY)
    client = llm.LLMClient(config)
    assert FAKE_KEY not in repr(config) and FAKE_KEY not in json.dumps(client.status())
    assert FAKE_KEY not in json.dumps(request_key(package, config)) and FAKE_KEY not in llm.key_status('openai')


def test_mask_secret():
    assert lp.mask_secret(f'a {FAKE_KEY} b', FAKE_KEY, '') == 'a *** b'


# --- OpenAI request and response mapping (Responses API) ----------------------------------------------------------

def test_openai_request_body_and_provenance(monkeypatch, package, tmp_path):
    from smartbpm.recommendation_repository import RecommendationRepository
    from smartbpm.recommendation_service import generate_recommendations
    content = completion(package)['content']
    calls = fake_post(monkeypatch, FakeResponse(200, openai_body(content)))
    result = generate_recommendations(package, llm.LLMClient(llm.openai_config(FAKE_KEY)),
                                      RecommendationRepository(tmp_path / 'r.sqlite3'))
    (url, kwargs), = calls
    body = kwargs['json']
    assert url == 'https://api.openai.com/v1/responses' and kwargs['timeout'] == 60
    assert kwargs['allow_redirects'] is False
    assert body['model'] == 'gpt-6-luna' and body['store'] is False and body['max_output_tokens'] == 2048
    assert body['reasoning'] == {'effort': 'low'} and 'temperature' not in body
    assert body['input'][0]['role'] == 'system' and body['input'][1]['role'] == 'user'
    fmt = body['text']['format']
    assert fmt['type'] == 'json_schema' and fmt['strict'] is True and fmt['name'] == lp.SCHEMA_NAME
    item = fmt['schema']['properties']['recommendations']['items']
    assert 'source_citations' in item['required'] and item['additionalProperties'] is False
    assert 'uniqueItems' not in json.dumps(fmt['schema']) and 'minLength' not in json.dumps(fmt['schema'])
    assert item['properties']['expected_direction'] == {'enum': [llm.output_schema()['properties']['recommendations']
        ['items']['properties']['expected_direction']['const']], 'type': 'string'}
    meta = result['generation']['metadata'] if 'generation' in result else result['metadata']
    assert meta['provider'] == 'openai' and meta['model'] == 'gpt-6-luna'
    assert meta['provider_model_id'] == 'gpt-6-luna-2026-11-01'            # exact id returned by the API
    assert meta['usage'] == {'input_tokens': 120, 'output_tokens': 300}
    assert FAKE_KEY not in json.dumps(result, default=str)


def test_strict_schema_leaves_the_validation_schema_untouched():
    original = llm.output_schema()
    before = json.dumps(original, sort_keys=True)
    lp.strict_schema(original)
    assert json.dumps(original, sort_keys=True) == before


@pytest.mark.parametrize('body,match', [
    (openai_body('{}', status='incomplete'), 'stopped before finishing'),
    ({'status': 'completed', 'model': 'm', 'output': [{'type': 'message', 'content': [
        {'type': 'refusal', 'refusal': 'no'}]}], 'usage': {}}, 'declined'),
    ({'status': 'failed', 'output': []}, 'did not complete'),
    ({'status': 'completed', 'output': []}, 'invalid response'),
])
def test_openai_unfinished_or_refused_responses_are_safe_errors(monkeypatch, body, match):
    fake_post(monkeypatch, FakeResponse(200, body))
    with pytest.raises(lp.ProviderError, match=match):
        lp.OpenAIClient(llm.openai_config(FAKE_KEY)).generate([{'role': 'user', 'content': 'x'}], {'type': 'object'})


def test_openai_generate_interface_returns_parsed_usage_model_and_tool_calls(monkeypatch):
    body = openai_body('{"a": 1}')
    body['output'].append({'type': 'function_call', 'name': 'lookup', 'call_id': 'call_1', 'arguments': '{"q": "x"}'})
    calls = fake_post(monkeypatch, FakeResponse(200, body))
    tool = {'name': 'lookup', 'description': 'd', 'parameters': {'type': 'object', 'properties': {'q': {'type': 'string'}}}}
    result = lp.OpenAIClient(llm.openai_config(FAKE_KEY)).generate(
        [{'role': 'user', 'content': 'x'}], {'type': 'object', 'properties': {'a': {'type': 'integer'}}},
        tools=[tool], reasoning_effort='high')
    assert result.parsed == {'a': 1} and result.model == 'gpt-6-luna-2026-11-01'
    assert result.usage == {'input_tokens': 120, 'output_tokens': 300, 'reasoning_tokens': 64}
    assert result.tool_calls == ({'name': 'lookup', 'call_id': 'call_1', 'arguments': {'q': 'x'}},)
    sent = calls[0][1]['json']
    assert sent['reasoning'] == {'effort': 'high'}
    assert sent['tools'] == [{'type': 'function', 'name': 'lookup', 'description': 'd', 'strict': True,
        'parameters': {'type': 'object', 'properties': {'q': {'type': 'string'}}, 'additionalProperties': False,
                       'required': ['q']}}]


def test_groq_request_body_is_unchanged(monkeypatch):
    calls = fake_post(monkeypatch, FakeResponse(200, {'model': 'openai/gpt-oss-20b', 'choices': [
        {'message': {'content': '{}'}, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 1, 'completion_tokens': 2}}))
    config = llm.groq_config('TEST-ONLY-groq-key')
    out = lp.GroqClient().complete(messages=[{'role': 'user', 'content': 'x'}], schema={}, config=config)
    assert out == {'content': '{}', 'finish_reason': 'stop', 'usage': {'input_tokens': 1, 'output_tokens': 2},
                   'model': 'openai/gpt-oss-20b'}
    url, kwargs = calls[0]
    assert url == 'https://api.groq.com/openai/v1/chat/completions' and kwargs['timeout'] == 30
    assert kwargs['json'] == {'model': 'openai/gpt-oss-20b', 'messages': [{'role': 'user', 'content': 'x'}],
        'temperature': .1, 'max_completion_tokens': 2048, 'reasoning_effort': 'low', 'include_reasoning': False,
        'response_format': {'type': 'json_object'}, 'stream': False}
    assert llm.GroqAdapter is lp.GroqClient


def test_mock_client_is_offline_and_implements_the_interface(package):
    mock = lp.MockClient([completion(package)])
    result = mock.generate([{'role': 'user', 'content': 'x'}], llm.output_schema())
    assert result.parsed['recommendations'] and result.model == 'mock-model' and len(mock.calls) == 1


# --- .env loading -----------------------------------------------------------------------------------------------

def test_dotenv_is_skipped_under_tests_and_never_overrides_the_environment(monkeypatch, tmp_path):
    env = tmp_path / '.env'
    env.write_text('OPENAI_API_KEY=from-file-TEST-ONLY\nSMARTBPM_LLM_MODEL=file-model\n', encoding='utf-8')
    assert load_env(env) is False                          # SMARTBPM_NO_DOTENV=1 from conftest
    monkeypatch.delenv('SMARTBPM_NO_DOTENV')
    monkeypatch.setenv('SMARTBPM_LLM_MODEL', 'shell-model')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    try:
        assert load_env(env) is True
        import os
        assert os.environ['OPENAI_API_KEY'] == 'from-file-TEST-ONLY' and os.environ['SMARTBPM_LLM_MODEL'] == 'shell-model'
    finally:
        monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    assert load_env(tmp_path / 'missing.env') is False
