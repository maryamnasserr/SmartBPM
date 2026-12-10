"""Model clients for the two LLM stages, each with an output budget that fits a reasoning model.

GPT-6 Luna counts its internal reasoning tokens inside `max_output_tokens`. The general `LLMConfig` keeps the
earlier single-call limits (<= 4,096 output tokens), which are too small for LLM-B: with reasoning effort "medium"
the reasoning alone can use most of 2,048 tokens and the plan is cut off ("incomplete"). The stages therefore use
their own small config object with larger budgets; only tokens actually produced are billed. Provider, model and key
come from the normal configuration; nothing here changes the Groq reproduction settings.
"""
from dataclasses import dataclass, field

STAGE_OUTPUT_TOKENS = {'llm_a': 8_000, 'llm_b': 16_000}
STAGE_TIMEOUT_SECONDS = {'llm_a': 120, 'llm_b': 180}


@dataclass(frozen=True)
class StageConfig:
    """The fields `llm_providers.OpenAIClient` reads; the key is never shown in repr."""
    provider: str
    model: str
    api_key: str = field(repr=False)
    timeout: float
    temperature: float | None
    max_tokens: int
    reasoning_effort: str | None


def stage_config(config, stage):
    if stage not in STAGE_OUTPUT_TOKENS:
        raise ValueError(f'Unknown stage {stage!r}')
    return StageConfig(provider=config.provider, model=config.model, api_key=config.api_key,
                       timeout=STAGE_TIMEOUT_SECONDS[stage], temperature=config.temperature,
                       max_tokens=STAGE_OUTPUT_TOKENS[stage], reasoning_effort=config.reasoning_effort)


def stage_client(config, stage):
    """OpenAI client for 'llm_a' or 'llm_b' with that stage's output budget and timeout."""
    from smartbpm.llm_providers import OpenAIClient
    return OpenAIClient(stage_config(config, stage))
