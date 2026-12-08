"""Shared pytest configuration.

Tests marked ``locked`` read rows of the reserved final ML test partition. They are
skipped by default so a plain ``pytest`` run never touches the locked test set; they
run only when explicitly selected, e.g. ``pytest -m locked``.
"""
import pytest


@pytest.fixture(autouse=True)
def _no_real_key_and_no_network(monkeypatch):
    """Every test runs without the owner's real keys, without their .env and without HTTP.

    - The key resolver never sees real secrets files: `secret_files()` returns nothing (tests that need a key create
      temporary FAKE secrets files or set a fake environment variable themselves).
    - GROQ_API_KEY, OPENAI_API_KEY and SMARTBPM_LLM_PROVIDER/MODEL from the shell running pytest are removed, so the
      default provider (OpenAI, no key) applies unless a test selects another one.
    - SMARTBPM_NO_DOTENV=1: app.py and the CLI scripts never load a real .env during tests.
    - Any real HTTP request through `requests` fails the test (tests that fake the transport patch it themselves).
    """
    import requests
    import smartbpm.recommendation_llm as llm
    monkeypatch.setattr(llm, 'secret_files', lambda: (), raising=False)
    for name in ('GROQ_API_KEY', 'OPENAI_API_KEY', 'SMARTBPM_LLM_PROVIDER', 'SMARTBPM_LLM_MODEL'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('SMARTBPM_NO_DOTENV', '1')

    def no_http(*args, **kwargs):
        pytest.fail('A test tried to make a real HTTP request')
    monkeypatch.setattr(requests.sessions.Session, 'request', no_http)


def pytest_collection_modifyitems(config, items):
    if 'locked' in (config.getoption('markexpr') or ''):
        return
    skip = pytest.mark.skip(reason='locked final-test data; run explicitly with -m locked')
    for item in items:
        if item.get_closest_marker('locked'):
            item.add_marker(skip)
