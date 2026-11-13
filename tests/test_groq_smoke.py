"""scripts/manual/groq_smoke.py must refuse to send anything without --live AND a key."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def smoke(monkeypatch):
    import requests

    def forbidden(*args, **kwargs):
        raise AssertionError('No network request may be attempted in tests')
    monkeypatch.setattr(requests, 'post', forbidden)
    spec = importlib.util.spec_from_file_location('groq_smoke', ROOT / 'scripts/manual/groq_smoke.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_refuses_without_live_flag_even_with_key(smoke, monkeypatch, capsys):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    assert smoke.main([]) == 2
    assert 'pass --live' in capsys.readouterr().out


def test_refuses_with_live_flag_but_no_key(smoke, monkeypatch, capsys):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    assert smoke.main(['--live']) == 2
    assert 'GROQ_API_KEY is not set' in capsys.readouterr().out


def test_uses_app_adapter_when_live_and_key(smoke, monkeypatch, capsys):
    from smartbpm import recommendation_llm
    calls = []

    def fake_complete(self, *, messages, schema, config):
        calls.append((messages, config.model, config.retries))
        return {'content': '{"status": "ok"}', 'finish_reason': 'stop', 'usage': {'input_tokens': 1, 'output_tokens': 1}}
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    monkeypatch.setattr(recommendation_llm.GroqAdapter, 'complete', fake_complete)
    assert smoke.main(['--live']) == 0
    assert calls and calls[0][1] == 'openai/gpt-oss-20b' and calls[0][2] == 0
    out = capsys.readouterr().out
    assert 'TEST-ONLY' not in out and '"status": "ok"' in out
