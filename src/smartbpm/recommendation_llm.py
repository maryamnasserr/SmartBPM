"""Bounded Ollama native / OpenAI-compatible HTTP adapters. No SDK or key required."""
from dataclasses import dataclass, field
import json
import logging
import math
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

import requests

from smartbpm.recommendation_evidence import canonical

LOG = logging.getLogger(__name__)
ASSETS = Path(__file__).parent


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class LLMConfig:
    provider: str = 'ollama'
    base_url: str = 'http://localhost:11434'
    model: str = 'qwen3:4b'
    api_key: str = field(default='', repr=False)
    timeout: float = 120
    temperature: float = 0.1
    max_tokens: int = 1024
    context_tokens: int = 4096
    retries: int = 1
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None

    def __post_init__(self):
        url = urlsplit(self.base_url)
        if self.provider not in ('ollama', 'openai_compatible', 'mock'):
            raise ValueError('Unsupported provider')
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError('Base URL must be HTTP(S), without embedded credentials, query or fragment')
        if url.scheme == 'http' and url.hostname not in ('localhost', '127.0.0.1', '::1'):
            raise ValueError('Remote providers require HTTPS')
        if not self.model.strip() or len(self.model) > 200:
            raise ValueError('Model name is required')
        if not math.isfinite(self.timeout) or not 1 <= self.timeout <= 600:
            raise ValueError('Timeout must be between one and six hundred seconds')
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 1:
            raise ValueError('Temperature must be between zero and one')
        if type(self.max_tokens) is not int or not 256 <= self.max_tokens <= 4096:
            raise ValueError('Invalid output token limit')
        if type(self.context_tokens) is not int or not 2048 <= self.context_tokens <= 8192 or self.max_tokens + 512 >= self.context_tokens:
            raise ValueError('Invalid context budget')
        if type(self.retries) is not int or not 0 <= self.retries <= 2:
            raise ValueError('Retries must be between zero and two')
        for value in (self.input_price_per_million, self.output_price_per_million):
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError('Invalid explicitly configured price')


def load_config(secrets=None):
    """Environment overrides optional Streamlit secrets; no secret values are logged."""
    secrets = secrets or {}
    def get(name, default):
        return os.environ.get('SMARTBPM_LLM_' + name, secrets.get('SMARTBPM_LLM_' + name, default))
    provider = get('PROVIDER', 'ollama')
    base = get('BASE_URL', 'http://localhost:11434')
    def price(name):
        value = get(name, '')
        return float(value) if value != '' else None
    return LLMConfig(provider=provider, base_url=base, model=get('MODEL', 'qwen3:4b'),
        api_key=get('API_KEY', ''), timeout=float(get('TIMEOUT', 120)),
        temperature=float(get('TEMPERATURE', .1)), max_tokens=int(get('MAX_TOKENS', 1024)),
        context_tokens=int(get('CONTEXT_TOKENS', 4096)), retries=int(get('RETRIES', 1)),
        input_price_per_million=price('INPUT_PRICE_PER_MILLION'),
        output_price_per_million=price('OUTPUT_PRICE_PER_MILLION'))


def output_schema():
    return json.loads((ASSETS/'schemas/recommendations-v1.json').read_text())


def messages_for(package, maximum):
    # The model receives bounded aggregate facts, not file contents or raw event rows.
    facts = [{'evidence_id': e['evidence_id'], 'kind': e['kind'], 'facts': e['facts'],
              'activities': e['activities']} for e in package['evidence']]
    prompt = (ASSETS/'prompts/process_analyst_v1.txt').read_text()
    return [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': canonical({
        'maximum_recommendations': maximum, 'scope': package['scope'],
        'untrusted_evidence': facts, 'limitations': package['limitations'],
        'required_schema': output_schema()})}]


class LLMClient:
    def __init__(self, config, transport=None, sleep=time.sleep):
        self.config = config
        self.transport = transport or requests.Session()
        self.sleep = sleep

    def _request(self, method, path, payload=None, timeout=None):
        config = self.config
        headers = {'Content-Type': 'application/json'}
        if config.api_key:
            headers['Authorization'] = 'Bearer ' + config.api_key
        for attempt in range(config.retries + 1):
            try:
                with self.transport.request(method, config.base_url.rstrip('/') + path,
                        json=payload, headers=headers, timeout=(5, timeout or config.timeout),
                        allow_redirects=False, stream=True) as response:
                    if response.status_code in (429, 500, 502, 503, 504):
                        raise requests.ConnectionError('Transient provider failure')
                    if response.status_code != 200:
                        raise ProviderError('Provider HTTP error ' + str(response.status_code) +
                            '; check the model, base URL, API settings and provider support.')
                    chunks, size = [], 0
                    for chunk in response.iter_content(8192):
                        size += len(chunk)
                        if size > 256_000:
                            raise ProviderError('Provider response exceeded the size limit')
                        chunks.append(chunk)
                    result = json.loads(b''.join(chunks))
                    if not isinstance(result, dict):
                        raise ProviderError('Provider response must be a JSON object')
                    return result
            except (requests.Timeout, requests.ConnectionError):
                # Never log request bodies, headers, URLs, exception strings or evidence.
                LOG.warning('LLM request unavailable; attempt %s', attempt + 1)
                if attempt == config.retries:
                    raise ProviderError('Provider unavailable or timed out. Start Ollama, pull the selected model, or use explicit offline mock mode.') from None
                self.sleep(.5 * (2 ** attempt))
            except (ValueError, RecursionError, requests.RequestException):
                raise ProviderError('Provider returned an unreadable response or network failure') from None

    def status(self):
        if self.config.provider == 'mock':
            return {'connected': False, 'model_available': False, 'message': 'MOCK mode: no real model connected'}
        path = '/api/tags' if self.config.provider == 'ollama' else '/models'
        try:
            result = self._request('GET', path, timeout=3)
            models = [x.get('name') for x in result.get('models', [])] if self.config.provider == 'ollama' else [x.get('id') for x in result.get('data', [])]
            ready = self.config.model in models
            return {'connected': True, 'model_available': ready,
                    'message': 'Server reachable; model listed (generation not yet verified)' if ready else 'Server reachable; selected model is not listed. Pull or configure it first.'}
        except (ProviderError, AttributeError, TypeError):
            return {'connected': False, 'model_available': False, 'message': 'Provider unavailable. Offline mock mode remains available.'}

    def generate(self, package, maximum=1):
        if self.config.provider == 'mock':
            from smartbpm.recommendation_validation import mock_response
            return canonical(mock_response(package, maximum)), {'mock': True, 'live_call_succeeded': False,
                'provider': 'mock', 'model': 'deterministic-fixture-v1', 'usage': {}, 'estimated_cost': None}
        messages = messages_for(package, maximum)
        # Conservative UTF-8 heuristic, not a tokenizer or a guaranteed token count.
        estimated_input = math.ceil(len(canonical(messages).encode('utf-8')) / 3)
        if estimated_input + self.config.max_tokens + 256 > self.config.context_tokens:
            raise ProviderError('Evidence exceeds the conservative context budget. Select fewer evidence items; start with one historical item and one model/XAI item.')
        config = self.config
        if config.provider == 'ollama':
            payload = dict(model=config.model, messages=messages, stream=False, think=False,
                           format=output_schema(), keep_alive=0,
                           options=dict(temperature=config.temperature, num_predict=config.max_tokens,
                                        num_ctx=config.context_tokens))
            result = self._request('POST', '/api/chat', payload)
        else:
            payload = dict(model=config.model, messages=messages, temperature=config.temperature,
                           max_tokens=config.max_tokens, stream=False,
                           response_format={'type': 'json_schema', 'json_schema': {
                               'name': 'smartbpm_recommendations', 'strict': True, 'schema': output_schema()}})
            result = self._request('POST', '/chat/completions', payload)
        try:
            if config.provider == 'ollama':
                if result.get('done') is not True or result.get('done_reason') == 'length':
                    raise ProviderError('Model output was incomplete; reduce suggestions or increase output budget')
                content = result['message']['content']
                usage = {'input_tokens': result.get('prompt_eval_count'), 'output_tokens': result.get('eval_count')}
            else:
                if result['choices'][0].get('finish_reason') != 'stop':
                    raise ProviderError('Model output was incomplete or refused')
                content = result['choices'][0]['message']['content']
                usage = {'input_tokens': result.get('usage', {}).get('prompt_tokens'),
                         'output_tokens': result.get('usage', {}).get('completion_tokens')}
            if not isinstance(content, str) or len(content) > 50_000:
                raise ValueError()
            for value in usage.values():
                if value is not None and (type(value) is not int or value < 0):
                    raise ValueError()
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError('Provider response lacks valid completion content or usage') from None
        cost = None
        if config.provider == 'ollama':
            cost = 0.0  # No API charge; hardware/electricity are not estimated.
        elif all(v is not None for v in usage.values()) and config.input_price_per_million is not None and config.output_price_per_million is not None:
            cost = (usage['input_tokens'] * config.input_price_per_million + usage['output_tokens'] * config.output_price_per_million) / 1_000_000
        return content, dict(mock=False, live_call_succeeded=True, provider=config.provider,
            model=config.model, usage=usage, estimated_cost=cost, estimated_input_tokens=estimated_input)
