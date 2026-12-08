"""Provider selection, LLM settings and the provider-independent recommendation completion contract.

Transports live in `llm_providers` (OpenAI default, Groq for reproducing earlier results, Mock for tests).
Provider and model come from SMARTBPM_LLM_PROVIDER / SMARTBPM_LLM_MODEL; keys only from the environment
(OPENAI_API_KEY; GROQ_API_KEY may also come from a Streamlit secrets file, as before).
"""
from dataclasses import dataclass, field
import json
import logging
import math
import os
from pathlib import Path
import time
from typing import Protocol

from smartbpm.llm_providers import (CLIENTS, GROQ_KEY_MISSING, OPENAI_KEY_MISSING, REASONING_EFFORTS, GroqClient,
                                    MockClient, OpenAIClient, ProviderError, RetryableProviderError)
from smartbpm.recommendation_evidence import canonical

LOG = logging.getLogger(__name__)
ASSETS = Path(__file__).parent
UNCONFIGURED_MESSAGE = GROQ_KEY_MISSING
PROVIDER_ENV, MODEL_ENV, OPENAI_KEY_NAME = 'SMARTBPM_LLM_PROVIDER', 'SMARTBPM_LLM_MODEL', 'OPENAI_API_KEY'
DEFAULT_PROVIDER = 'openai'
PROVIDERS = ('openai', 'groq', 'mock')
OPENAI_MODEL = 'gpt-6-luna'
GROQ_MODEL = 'openai/gpt-oss-20b'
GroqAdapter = GroqClient   # former name, kept for scripts and recorded tests


class CompletionAdapter(Protocol):
    def complete(self, *, messages: list, schema: dict, config: 'LLMConfig') -> dict:
        """Return content, finish_reason='stop', and optional token usage.

        Adapters own authentication, supported model selection and
        transport timeouts. Normalize rate limits/timeouts to RetryableProviderError;
        never include credentials, request bodies or raw provider errors in messages.
        """
        ...


@dataclass(frozen=True)
class LLMConfig:
    provider: str = 'unconfigured'
    model: str = ''
    api_key: str = field(default='', repr=False)
    timeout: float = 120
    temperature: float | None = .1   # None: not sent, provider default applies
    max_tokens: int = 1024
    context_tokens: int = 4096
    retries: int = 1
    input_price_per_million: float | None = None
    output_price_per_million: float | None = None
    reasoning_effort: str | None = None   # None keeps the request identity of earlier Groq runs unchanged

    def __post_init__(self):
        if not isinstance(self.provider, str) or not self.provider.strip():
            raise ValueError('Provider identifier must be nonblank')
        if not isinstance(self.model, str) or len(self.model) > 200:
            raise ValueError('Invalid model name')
        if self.provider not in ('unconfigured', 'mock') and not self.model.strip():
            raise ValueError('Explicitly configured adapters require a model name')
        if not math.isfinite(self.timeout) or not 1 <= self.timeout <= 600:
            raise ValueError('Timeout must be between one and six hundred seconds')
        if self.temperature is not None and (not math.isfinite(self.temperature) or not 0 <= self.temperature <= 1):
            raise ValueError('Temperature must be between zero and one')
        if type(self.max_tokens) is not int or not 256 <= self.max_tokens <= 4096:
            raise ValueError('Invalid output token limit')
        if type(self.context_tokens) is not int or not 2048 <= self.context_tokens <= 8192 or self.max_tokens + 512 >= self.context_tokens:
            raise ValueError('Invalid context budget')
        if type(self.retries) is not int or not 0 <= self.retries <= 2:
            raise ValueError('Retries must be between zero and two')
        if self.reasoning_effort is not None and self.reasoning_effort not in REASONING_EFFORTS:
            raise ValueError('Invalid reasoning effort')
        for value in (self.input_price_per_million, self.output_price_per_million):
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError('Invalid explicitly configured price')


KEY_NAME = 'GROQ_API_KEY'
NO_KEY_SOURCE = 'not found'


def secret_files():
    """Streamlit secrets files that may hold GROQ_API_KEY, in priority order: (path, label)."""
    home = Path(os.environ.get('USERPROFILE') or Path.home())
    project = Path(__file__).resolve().parents[2]
    return ((home / '.streamlit' / 'secrets.toml', 'user secrets file'),
            (project / '.streamlit' / 'secrets.toml', 'project secrets file'))


def resolve_api_key():
    """The ONE place that finds the Groq key: (key, source). Order: GROQ_API_KEY environment variable, then the
    user-level %USERPROFILE%\\.streamlit\\secrets.toml, then the project's .streamlit\\secrets.toml.

    The key is never logged, printed or put into an error message; callers may show only `source`.
    """
    key = os.environ.get(KEY_NAME, '').strip()
    if key:
        return key, 'environment'
    import tomllib
    for path, label in secret_files():
        try:
            # utf-8-sig: Windows PowerShell 5.1 (Set-Content/Out-File -Encoding UTF8) writes a byte-order mark
            data = tomllib.loads(Path(path).read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            LOG.warning('The %s could not be read as TOML; it was ignored.', label)  # no content, no key
            continue
        value = data.get(KEY_NAME)
        if isinstance(value, str) and value.strip():
            return value.strip(), label
    return '', NO_KEY_SOURCE


def active_provider():
    """Provider named by SMARTBPM_LLM_PROVIDER (default openai), lower-cased; not validated here."""
    return (os.environ.get(PROVIDER_ENV, '').strip() or DEFAULT_PROVIDER).lower()


def openai_api_key():
    """OPENAI_API_KEY from the environment only (.env is loaded into the environment at application start)."""
    return os.environ.get(OPENAI_KEY_NAME, '').strip()


def key_status(provider=None):
    """Display-safe status line for the active provider: where the key came from, never the key or any part of it."""
    provider = provider or active_provider()
    if provider == 'openai':
        return 'OpenAI key: loaded from environment' if openai_api_key() else             'OpenAI key: not found. Set OPENAI_API_KEY in .env'
    if provider == 'mock':
        return 'Mock provider: offline fixture, no key needed'
    source = resolve_api_key()[1]
    return 'Groq key: not found' if source == NO_KEY_SOURCE else f'Groq key: loaded from {source}'


def load_config(secrets=None, provider=None):
    """Settings for the selected provider (argument, else SMARTBPM_LLM_PROVIDER, else openai); never probes a server.

    SMARTBPM_LLM_MODEL overrides the default model only when the provider also comes from the environment; an
    explicit `provider` argument (e.g. a Groq reproduction script) always gets that provider's default model. OpenAI without a key gives an OpenAI config with an
    empty key, so the app still starts and generation fails with OPENAI_KEY_MISSING. Groq without a key keeps the
    earlier behaviour (unconfigured client). An unknown provider name raises ProviderError.
    """
    model = '' if provider else os.environ.get(MODEL_ENV, '').strip()
    provider = (provider or active_provider()).strip().lower()
    if provider == 'openai':
        return openai_config(openai_api_key(), model or OPENAI_MODEL)
    if provider == 'groq':
        key = resolve_api_key()[0]
        return groq_config(key, model or GROQ_MODEL) if key else LLMConfig()
    if provider == 'mock':
        return LLMConfig(provider='mock')
    raise ProviderError(f'Unknown {PROVIDER_ENV}. Use one of: {", ".join(PROVIDERS)}.')


def groq_config(api_key='', model=GROQ_MODEL):
    """The single Groq setting set used by the app, CLI and evaluation runner (no retries). Unchanged for reproduction."""
    return LLMConfig(provider='groq', model=model, api_key=api_key,
                     timeout=30, max_tokens=2048, context_tokens=8192, retries=0)


def openai_config(api_key='', model=OPENAI_MODEL):
    """OpenAI Responses API settings: 60 s timeout, no retries, reasoning effort low, temperature not sent.

    The output budget (max_output_tokens, which includes reasoning tokens) and the local context guard match the Groq
    setting so both providers see the same prompt under the same limits.
    """
    return LLMConfig(provider='openai', model=model, api_key=api_key, timeout=60, temperature=None,
                     max_tokens=2048, context_tokens=8192, retries=0, reasoning_effort='low')


def missing_key_message(config):
    """The clear 'set your key' message when a real provider has no key, else None."""
    if config.provider == 'openai' and not config.api_key:
        return OPENAI_KEY_MISSING
    if config.provider in ('groq', 'unconfigured') and not config.api_key:
        return GROQ_KEY_MISSING
    return None


PROMPT_VERSION = '2.3'  # FINAL evaluation prompt: frozen after the v2.3 run (no further prompt or rule changes)
# Kept unchanged as recorded pilots: v2.1 (prompts/process_analyst_v2.txt) = pilot 1,
# v2.2 (prompts/process_analyst_v2_2.txt) = pilot 2.
HIGH_DELAY_NOTE = ('Context only. Elapsed time between recorded events, not active work time. A high value shows '
                   'where cases wait, not why. Propose a change only for a transition that is a selected '
                   'observed_gap finding in untrusted_evidence.')
PROMPT_FILE = 'prompts/process_analyst_v2_3.txt'
# Each arm sees only its own citation instruction (the {CITATION_RULE} slot of the v2.3 template).
CITATION_RULES = {
    False: 'source_citations must be an empty list.',
    True: ('You MUST cite at least one retrieved passage ID in source_citations that supports your proposal. '
           'If none of the retrieved passages is relevant, abstain and say so. Cite only source_id and passage_id '
           'values of the supplied passages; never put evidence_ids there.'),
}


def output_schema():
    """Recommendation schema v1; its intervention enums must equal the executable catalogue."""
    from smartbpm import interventions_catalog as catalogue
    schema = json.loads((ASSETS/'schemas/recommendations-v1.json').read_text())
    item = schema['properties']['recommendations']['items']['properties']
    if item['intervention_type']['enum'] != catalogue.types() or item['parameter']['enum'] != catalogue.parameters():
        raise RuntimeError('Recommendation schema enums differ from the intervention catalogue')
    return schema


def system_prompt(rag=False):
    """Rendered system prompt for one arm: catalogue paragraph plus that arm's citation rule (rag=True: Groq + RAG)."""
    from smartbpm import interventions_catalog as catalogue
    template = (ASSETS/PROMPT_FILE).read_text(encoding='utf-8')
    if f'Prompt version {PROMPT_VERSION}.' not in template.splitlines()[0]:
        raise RuntimeError('Prompt file header differs from PROMPT_VERSION')
    if template.count('{ALLOWED_INTERVENTIONS}') != 1:
        raise RuntimeError('Prompt template must contain exactly one catalogue placeholder')
    if template.count('{CITATION_RULE}') != 1:
        raise RuntimeError('Prompt template must contain exactly one citation-rule placeholder')
    return (template.replace('{ALLOWED_INTERVENTIONS}', catalogue.prompt_paragraph())
            .replace('{CITATION_RULE}', CITATION_RULES[bool(rag)]))


def messages_for(package, maximum, *, rag=None):
    # Bounded aggregate facts only: no raw histories, personal IDs or file contents.
    facts = [{'evidence_id': e['evidence_id'], 'kind': e['kind'], 'facts': e['facts'],
              'activities': e['activities']} for e in package['evidence']]
    prompt = system_prompt(rag=rag is not None)
    payload = {
        'maximum_recommendations': maximum, 'dataset_identifier': package['dataset_identifier'],
        'dataset_sha256': package['dataset_sha256'], 'scope': package['scope'],
        'untrusted_evidence': facts, 'limitations': package['limitations'],
        'required_schema': output_schema()}
    high_delay = package.get('high_delay_transitions')
    if high_delay:
        from smartbpm.recommendation_evidence import PROMPT_HIGH_DELAY_TOP_N
        payload['high_delay_transitions'] = {'note': HIGH_DELAY_NOTE, 'transitions': [
            {'transition': row['transition'], 'occurrences': row['frequency'], 'median_hours': round(row['median_hours'], 2),
             'p95_hours': round(row['p95_hours'], 2), 'delay_share_pct': round(row['delay_share_pct'], 2)}
            for row in high_delay['transitions'][:PROMPT_HIGH_DELAY_TOP_N]]}
    if rag is not None:
        from smartbpm.rag_context import INSTRUCTIONS, prompt_context
        prompt += '\n' + INSTRUCTIONS
        payload['untrusted_retrieved_knowledge'] = prompt_context(rag, package['package_id'])
    return [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': canonical(payload)}]


class LLMClient:
    def __init__(self, config, adapter: CompletionAdapter | None = None, sleep=time.sleep):
        self.config, self.sleep = config, sleep
        if adapter is None and config.provider in CLIENTS:
            adapter = CLIENTS[config.provider]()
        self.adapter = adapter

    @property
    def configured(self):
        """True when a generation could be attempted (mock, an injected adapter, or a real provider with a key)."""
        if self.config.provider == 'mock':
            return True
        return self.adapter is not None and self.config.provider != 'unconfigured' and \
            (self.config.provider not in CLIENTS or bool(self.config.api_key))

    def status(self):
        # Status is local configuration only and never probes a server.
        missing = missing_key_message(self.config) if self.config.provider in CLIENTS or self.adapter is None else None
        label = {'openai': 'OpenAI', 'groq': 'Groq'}.get(self.config.provider)
        return {'connected': False, 'model_available': False, 'configured': self.configured,
                'provider': self.config.provider, 'model': self.config.model,
                'message': missing if missing else
                f'{label} is configured locally ({self.config.model}); no connection or model availability has been verified.' if label else
                'An adapter was explicitly supplied; no generation or connection has been verified.'}

    def generate(self, package, maximum=1, *, rag=None):
        if type(maximum) is not int or not 1 <= maximum <= 3:
            raise ValueError('Choose between one and three suggestions')
        if self.config.provider == 'mock':
            from smartbpm.recommendation_validation import mock_response
            fixture = mock_response(package, maximum)
            if rag is not None:
                from smartbpm.rag_validation import validate_context
                validate_context(rag, package['package_id'], require_passages=True)
                # Explicit fixture only, not a semantic evaluation of the sources.
                for rec in fixture['recommendations']:
                    p = rag['passages'][0]
                    rec['source_citations'] = [{'source_id':p['source_id'], 'passage_id':p['passage_id']}]
            return canonical(fixture), dict(mock=True, live_call_succeeded=False,
                provider='mock', model='deterministic-fixture-v1', usage={}, estimated_cost=None)
        if self.adapter is None or self.config.provider == 'unconfigured':
            raise ProviderError(missing_key_message(self.config) or UNCONFIGURED_MESSAGE)
        if self.config.provider in CLIENTS and not self.config.api_key:
            raise ProviderError(missing_key_message(self.config))
        messages = messages_for(package, maximum, rag=rag)
        estimated_input = math.ceil(len(canonical(messages).encode('utf-8')) / 3)
        if estimated_input + self.config.max_tokens + 256 > self.config.context_tokens:
            raise ProviderError('Evidence exceeds the conservative context budget. Select fewer evidence items.')
        for attempt in range(self.config.retries + 1):
            try:
                result = self.adapter.complete(messages=messages, schema=output_schema(), config=self.config)
                break
            except RetryableProviderError:
                LOG.warning('Completion temporarily unavailable; attempt %s', attempt + 1)
                if attempt == self.config.retries:
                    raise ProviderError('Provider unavailable or timed out; retry limit reached.') from None
                self.sleep(.5 * 2**attempt)
            except ProviderError:
                raise
            except Exception:
                raise ProviderError('Provider completion failed; no recommendation saved.') from None
        try:
            if not isinstance(result, dict):
                raise ValueError('Completion must be a JSON object')
            if result.get('finish_reason') != 'stop':
                raise ValueError('Incomplete output')
            content = result['content']
            if not isinstance(content, str) or len(content.encode('utf-8')) > 50_000:
                raise ValueError('Invalid completion content')
            usage = result.get('usage', {})
            if not isinstance(usage, dict):
                raise ValueError('Invalid usage')
            usage = {name: usage.get(name) for name in ('input_tokens', 'output_tokens')}
            if any(v is not None and (type(v) is not int or v < 0) for v in usage.values()):
                raise ValueError('Invalid usage')
            returned_model = result.get('model')   # exact id reported by the provider (provenance)
            if returned_model is not None and (not isinstance(returned_model, str) or len(returned_model) > 200):
                raise ValueError('Invalid model id')
        except (ValueError, TypeError, KeyError):
            raise ProviderError('Adapter returned invalid, oversized or incomplete completion content or usage.') from None
        cost = None
        if all(v is not None for v in usage.values()) and self.config.input_price_per_million is not None and self.config.output_price_per_million is not None:
            cost = (usage['input_tokens'] * self.config.input_price_per_million + usage['output_tokens'] * self.config.output_price_per_million) / 1_000_000
        return content, dict(mock=False, live_call_succeeded=True, provider=self.config.provider,
            model=self.config.model, provider_model_id=returned_model, usage=usage, estimated_cost=cost,
            estimated_input_tokens=estimated_input)
