"""Stage clients: large enough output budgets for a reasoning model, key never shown."""
import pytest

from smartbpm.llm_providers import OpenAIClient
from smartbpm.pathway.clients import STAGE_OUTPUT_TOKENS, stage_client, stage_config
from smartbpm.recommendation_llm import openai_config

FAKE = 'sk-TEST-not-a-real-key-000000000000'


@pytest.mark.parametrize('stage, tokens, timeout', [('llm_a', 8_000, 120), ('llm_b', 16_000, 180)])
def test_each_stage_gets_its_own_budget(stage, tokens, timeout):
    base = openai_config(FAKE)
    client = stage_client(base, stage)
    assert isinstance(client, OpenAIClient)
    body = client.request_body([{'role': 'user', 'content': 'x'}], {'type': 'object', 'properties': {}},
                               None, 'medium', client.config)
    assert body['max_output_tokens'] == tokens and client.config.timeout == timeout
    assert body['model'] == base.model and body['reasoning'] == {'effort': 'medium'}
    assert base.max_tokens == 2048                                   # the general setting is unchanged


def test_budget_is_larger_than_the_old_limit_and_key_is_hidden():
    assert min(STAGE_OUTPUT_TOKENS.values()) > 4096
    config = stage_config(openai_config(FAKE), 'llm_b')
    assert FAKE not in repr(config) and config.api_key == FAKE
    with pytest.raises(ValueError):
        stage_config(openai_config(FAKE), 'llm_c')
