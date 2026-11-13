"""Evaluation tooling prepares requests without contacting any model provider."""
import importlib.util
from pathlib import Path
import json
from test_recommendations import package
from smartbpm.rag_knowledge import load_knowledge

ROOT=Path(__file__).resolve().parents[1]


def test_offline_evaluation_and_comparable_pairs(package,monkeypatch,tmp_path):
    import requests
    monkeypatch.setattr(requests.sessions.Session,'request',lambda *a,**k:(_ for _ in ()).throw(AssertionError('No HTTP allowed')))
    spec=importlib.util.spec_from_file_location('offline_rag_evaluation',ROOT/'scripts/evaluate_rag.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    knowledge=load_knowledge(ROOT/'data/rag_knowledge')
    result=module.evaluate(knowledge)
    assert result['macro_recall_nonempty']==1 and result['top_one_accuracy_nonempty']==1
    assert result['correct_empty_cases']==3
    pair=module.prepare_pair(knowledge,package)
    assert not pair['executed'] and pair['conclusion'] is None
    a=json.loads(pair['arms']['A_without_RAG'][1]['content'])
    b=json.loads(pair['arms']['B_with_RAG'][1]['content'])
    assert a['untrusted_evidence']==b['untrusted_evidence']
    assert a['required_schema']==b['required_schema']
    assert 'untrusted_retrieved_knowledge' not in a and b['untrusted_retrieved_knowledge']
    source=tmp_path/'evidence.json';source.write_text(json.dumps(package))
    output=tmp_path/'comparison.json'
    assert module.main(['--evidence',str(source),'--output',str(output)])==0
    assert json.loads(output.read_text())['paired_study']['ratings']['A']['citation_validity'] is None
