"""LLM provider clients behind one small interface (plain `requests`, no provider SDK).

    generate(messages, json_schema, tools=None, reasoning_effort=None) -> LLMResult
        LLMResult = parsed JSON + raw text + finish reason + token usage + the model id the provider returned.

Implementations:
    OpenAIClient  default provider; OpenAI Responses API (POST /v1/responses), strict JSON-schema output.
    GroqClient    the original Groq transport, unchanged request body, kept to reproduce earlier results.
    MockClient    offline test double: queued responses, records calls, never touches the network.

Every client also offers the older `complete(messages=, schema=, config=)` adapter call used by
`recommendation_llm.LLMClient`, which returns {'content', 'finish_reason', 'usage', 'model'}.

Secrets: the API key comes only from the config object (built from the environment), goes only into the
Authorization header and never into a log line, exception message, repr, cache key or database row.
Every error raised here is a fixed message; provider bodies and transport exceptions are dropped (`from None`).
One request per call: no automatic retries, no fallback model.
"""
from dataclasses import dataclass, field
import json
from typing import Protocol

OPENAI_RESPONSES_URL = 'https://api.openai.com/v1/responses'
GROQ_CHAT_URL = 'https://api.groq.com/openai/v1/chat/completions'
OPENAI_KEY_MISSING = 'OpenAI is not configured. Set OPENAI_API_KEY in .env (see .env.example).'
GROQ_KEY_MISSING = 'Groq is not yet configured. Set GROQ_API_KEY in the backend environment.'
REASONING_EFFORTS = ('none', 'low', 'medium', 'high', 'xhigh', 'max')  # documented for gpt-6-luna
SCHEMA_NAME = 'smartbpm_output'


class ProviderError(RuntimeError):
    """Safe error that can be presented without credentials or provider bodies."""


class RetryableProviderError(ProviderError):
    """Adapter-normalized timeout, temporary failure or rate limit."""


def mask_secret(text, *secrets):
    """`text` with every given secret replaced by '***' (defence in depth for any message built from foreign text)."""
    text = str(text)
    for secret in secrets:
        if secret:
            text = text.replace(secret, '***')
    return text


def _parse(content):
    try:
        return json.loads(content)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class LLMResult:
    content: str                 # raw text exactly as returned (the strict local validator re-parses it)
    parsed: object               # json.loads(content), or None when the text is not JSON
    finish_reason: str           # 'stop' when the provider finished normally
    usage: dict                  # input_tokens, output_tokens (and reasoning_tokens when reported)
    model: str | None            # model id as returned by the provider, for provenance
    tool_calls: tuple = field(default=())   # ({'name', 'call_id', 'arguments'}, ...) when tools were offered

    def as_completion(self):
        return {'content': self.content, 'finish_reason': self.finish_reason, 'usage': self.usage,
                'model': self.model}


class LLMProvider(Protocol):
    def generate(self, messages, json_schema, tools=None, reasoning_effort=None) -> LLMResult:
        ...


_UNSUPPORTED_STRICT = ('$schema', 'uniqueItems', 'minLength', 'maxLength', 'patternProperties')


def strict_schema(schema):
    """Copy of a JSON schema in the subset OpenAI strict structured output accepts.

    Strict mode requires `additionalProperties: false` and every property in `required` on each object, and does
    not support minLength/maxLength/uniqueItems. This only loosens or tightens what the provider enforces while
    decoding; the original schema stays the authority (recommendation_validation re-validates every output).
    Previously optional properties become required (for recommendations: `source_citations`, which the prompt
    already asks for, as an empty list when there is nothing to cite).
    """
    def walk(node):
        if isinstance(node, list):
            return [walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        out = {}
        for key, value in node.items():
            if key in _UNSUPPORTED_STRICT:
                continue
            if key in ('properties', '$defs', 'definitions') and isinstance(value, dict):
                out[key] = {name: walk(sub) for name, sub in value.items()}
            else:
                out[key] = walk(value)
        if 'const' in out:
            out['enum'] = [out.pop('const')]
        if 'enum' in out and 'type' not in out:
            kinds = {type(v) for v in out['enum']}
            if kinds == {str}:
                out['type'] = 'string'
        if out.get('type') == 'object' or 'properties' in out:
            out['additionalProperties'] = False
            out['required'] = list(out.get('properties', {}))
        return out
    return walk(schema)


class _Client:
    """Shared plumbing: the interface call uses the client's own config, the adapter call a passed one."""
    label = ''

    def __init__(self, config=None):
        self.config = config

    def generate(self, messages, json_schema, tools=None, reasoning_effort=None):
        if self.config is None:
            raise ProviderError(f'{self.label} client has no configuration.')
        return self._send(messages, json_schema, tools, reasoning_effort, self.config)

    def complete(self, *, messages, schema, config):
        return self._send(messages, schema, None, None, config).as_completion()

    def _post(self, url, body, config):
        """One bounded POST; returns the decoded JSON body. Maps every failure to a fixed, key-free message."""
        import requests
        name = self.label
        try:
            with requests.post(url, headers={'Authorization': 'Bearer ' + config.api_key}, json=body,
                               timeout=config.timeout, allow_redirects=False) as response:
                if response.status_code == 429:
                    raise ProviderError(f'{name} rate limit reached. Wait before explicitly trying again; '
                                        'no automatic retry was made.')
                if response.status_code in (401, 403):
                    raise ProviderError(f'{name} authentication or access failed. Check the backend '
                                        f'{self.key_name} and model access.')
                if response.status_code in (400, 404):
                    raise ProviderError(f'{name} rejected the request or the configured model is unavailable. '
                                        'Check model access and request compatibility.')
                if response.status_code != 200:
                    raise ProviderError(f'{name} is unavailable. No automatic retry was made; try again later.')
                return response.json()
        except ProviderError:
            raise
        except requests.Timeout:
            raise ProviderError(f'{name} request timed out. No automatic retry was made; try again explicitly.') from None
        except requests.RequestException:
            raise ProviderError(f'Could not reach {name}. Check backend network access; no automatic retry was made.') from None
        except (ValueError, TypeError):
            raise ProviderError(f'{name} returned an invalid response. No recommendations saved.') from None


class GroqClient(_Client):
    """The original Groq transport: Chat Completions, JSON-object mode, reasoning 'low'. Request body unchanged."""
    label, key_name = 'Groq', 'GROQ_API_KEY'

    def _send(self, messages, schema, tools, reasoning_effort, config):
        if not config.api_key:
            raise ProviderError(GROQ_KEY_MISSING)
        body = {'model': config.model, 'messages': messages,
                'temperature': config.temperature, 'max_completion_tokens': config.max_tokens,
                'reasoning_effort': reasoning_effort or 'low', 'include_reasoning': False,
                'response_format': {'type': 'json_object'}, 'stream': False}
        if tools:
            body['tools'] = [{'type': 'function', 'function': {
                'name': t['name'], 'description': t.get('description', ''), 'parameters': t['parameters']}}
                for t in tools]
        result = self._post(GROQ_CHAT_URL, body, config)
        try:
            choice = result['choices'][0]
            usage = result.get('usage') or {}
            content = choice['message'].get('content') or ''
            calls = tuple({'name': c['function']['name'], 'call_id': c.get('id'),
                           'arguments': _parse(c['function']['arguments'])}
                          for c in choice['message'].get('tool_calls') or ())
            return LLMResult(content=content, parsed=_parse(content), finish_reason=choice['finish_reason'],
                             usage={'input_tokens': usage.get('prompt_tokens'),
                                    'output_tokens': usage.get('completion_tokens')},
                             model=result.get('model'), tool_calls=calls)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ProviderError('Groq returned an invalid response. No recommendations saved.') from None


class OpenAIClient(_Client):
    """OpenAI Responses API: strict json_schema output, optional function tools, reasoning effort, store=false."""
    label, key_name = 'OpenAI', 'OPENAI_API_KEY'

    def request_body(self, messages, schema, tools, reasoning_effort, config):
        body = {'model': config.model, 'input': messages, 'max_output_tokens': config.max_tokens,
                'store': False}   # the API stores responses for 30 days unless told not to
        if schema:
            body['text'] = {'format': {'type': 'json_schema', 'name': SCHEMA_NAME,
                                       'schema': strict_schema(schema), 'strict': True}}
        effort = reasoning_effort or config.reasoning_effort
        if effort:
            if effort not in REASONING_EFFORTS:
                raise ProviderError('Unsupported reasoning effort.')
            body['reasoning'] = {'effort': effort}
        if config.temperature is not None:   # not sent by default: acceptance for gpt-6-luna is not documented
            body['temperature'] = config.temperature
        if tools:
            body['tools'] = [{'type': 'function', 'name': t['name'], 'description': t.get('description', ''),
                              'parameters': strict_schema(t['parameters']), 'strict': True} for t in tools]
        return body

    def _send(self, messages, schema, tools, reasoning_effort, config):
        if not config.api_key:
            raise ProviderError(OPENAI_KEY_MISSING)
        result = self._post(OPENAI_RESPONSES_URL, self.request_body(messages, schema, tools, reasoning_effort, config),
                            config)
        try:
            status = result.get('status')
            if status == 'incomplete':
                raise ProviderError('OpenAI stopped before finishing (output token limit or content filter). '
                                    'No recommendations saved.')
            if status != 'completed':
                raise ProviderError('OpenAI did not complete the response. No recommendations saved.')
            texts, calls = [], []
            for item in result.get('output') or ():
                if item.get('type') == 'function_call':
                    calls.append({'name': item['name'], 'call_id': item.get('call_id'),
                                  'arguments': _parse(item['arguments'])})
                if item.get('type') != 'message':
                    continue          # reasoning items and others carry no answer text
                for part in item.get('content') or ():
                    if part.get('type') == 'refusal':
                        raise ProviderError('OpenAI declined to answer this request. No recommendations saved.')
                    if part.get('type') == 'output_text':
                        texts.append(part['text'])
            if not texts and not calls:
                raise ValueError('no output')
            content = ''.join(texts)
            usage = result.get('usage') or {}
            details = usage.get('output_tokens_details') or {}
            usage = {'input_tokens': usage.get('input_tokens'), 'output_tokens': usage.get('output_tokens'),
                     'reasoning_tokens': details.get('reasoning_tokens')}
            return LLMResult(content=content, parsed=_parse(content), finish_reason='stop', usage=usage,
                             model=result.get('model'), tool_calls=tuple(calls))
        except ProviderError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ProviderError('OpenAI returned an invalid response. No recommendations saved.') from None


class MockClient:
    """Offline test double. Responses are returned in order; an Exception in the queue is raised.

    A queued response is a completion dict ({'content', 'finish_reason', 'usage', optional 'model'}), a plain
    string (treated as content that finished normally) or any other value, which the adapter call passes through
    unchanged so tests can exercise invalid payloads.
    """
    label = 'Mock'

    def __init__(self, responses=(), model='mock-model'):
        self.responses, self.calls, self.model = list(responses), [], model

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def generate(self, messages, json_schema, tools=None, reasoning_effort=None):
        response = self.complete(messages=messages, schema=json_schema, tools=tools, reasoning_effort=reasoning_effort)
        if isinstance(response, str):
            response = {'content': response, 'finish_reason': 'stop', 'usage': {}}
        content = response['content']
        return LLMResult(content=content, parsed=_parse(content), finish_reason=response.get('finish_reason', 'stop'),
                         usage=response.get('usage', {}), model=response.get('model', self.model),
                         tool_calls=tuple(response.get('tool_calls', ())))


CLIENTS = {'openai': OpenAIClient, 'groq': GroqClient}
