"""No-provider startup, CLI, schema and analytical-isolation regressions."""
import ast
import importlib.util
import json
from pathlib import Path
import pytest
from smartbpm.recommendation_llm import LLMClient,load_config,ProviderError,output_schema
from smartbpm.recommendation_evidence import retrieve,validate_package
ROOT=Path(__file__).resolve().parents[1]


def test_runtime_has_no_retired_transport_or_framework():
    forbidden=['ollama','chatollama','ollamallm','localhost:11434','/api/chat','/api/generate','qwen3','langchain_groq','from langchain']
    for path in (ROOT/'src').rglob('*.py'):
        code=path.read_text(encoding='utf-8-sig').lower()
        assert not any(word in code for word in forbidden),path
    for name in ['dataset','preprocessing','process_mining','performance','ml_features','ml_training','ml_advanced','ml_evaluation']:
        tree=ast.parse((ROOT/f'src/smartbpm/{name}.py').read_text(encoding='utf-8-sig'))
        imported=[node.module or '' for node in ast.walk(tree) if isinstance(node,ast.ImportFrom)]
        assert not any('recommendation' in module for module in imported),name


def test_cli_is_unconfigured_and_never_implicitly_generates(monkeypatch,capsys):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    spec=importlib.util.spec_from_file_location('readiness_cli',ROOT/'scripts/run_recommendations.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(module,'retrieve',lambda *a,**k:pytest.fail('Default CLI must not even retrieve evidence'))
    assert module.main([])==0
    assert 'Set OPENAI_API_KEY in .env' in capsys.readouterr().out
    assert module.main(['--status'])==0
    assert module.main(['--live'])==2
    assert 'Set OPENAI_API_KEY in .env' in capsys.readouterr().out


@pytest.mark.integration
def test_real_evidence_and_output_schemas_remain_valid(monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    from jsonschema import Draft202012Validator
    package=retrieve(ROOT,include_ml=True,local_case=False)
    validate_package(package)
    assert not package['unavailable']
    for name in ['evidence-v1','recommendations-v1','simulation-handoff-v1']:
        schema=json.loads((ROOT/f'src/smartbpm/schemas/{name}.json').read_text())
        Draft202012Validator.check_schema(schema)
    assert output_schema()['type']=='object'
    with pytest.raises(ProviderError,match='Set OPENAI_API_KEY in .env'):
        LLMClient(load_config()).generate(package)


@pytest.mark.integration
def test_all_pages_work_with_network_disabled_and_stale_config(monkeypatch,tmp_path):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    import requests
    import pandas as pd
    from streamlit.testing.v1 import AppTest
    from smartbpm.dashboard import C
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB',str(tmp_path/'empty.sqlite3'))
    # A leftover setting from the retired integration must not trigger a call.
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER','ollama')
    monkeypatch.setattr(requests.sessions.Session,'request',lambda *a,**k:pytest.fail('Unexpected provider HTTP request'))
    events=pd.read_parquet(ROOT/'data/processed/domestic_declarations_cleaned.parquet')
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    assert not app.exception
    assert app.metric[0].value==f'{events[C.case].nunique():,}'
    assert next(m for m in app.metric if m.label=='Recorded events').value==f'{len(events):,}'
    for page in ['Process Discovery','Performance & Machine Learning','Simulation & Comparison','AI Recommendations']:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception,page
    from smartbpm.ui_recommendations import NO_KEY_TEXT
    assert any(item.value == NO_KEY_TEXT for item in app.info)  # no key: generation off, explained
    assert any('Use one of: openai, groq, mock' in item.value for item in app.error)  # unknown provider named
    assert next(m for m in app.metric if m.label=='Saved proposals').value=='0'
    next(b for b in app.button if b.label=='Load verified evidence').click().run()
    assert not app.exception
    assert next(b for b in app.button if b.label=='Generate recommendations').disabled  # visible, disabled
    assert any(c.value.startswith('Generate is disabled: no Groq API key found') for c in app.caption)
    assert not any(b.label=='Check provider connection' for b in app.button)
