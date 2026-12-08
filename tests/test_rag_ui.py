"""Streamlit AppTest checks use mocked Groq and isolated review databases."""
from pathlib import Path
from copy import deepcopy
import pytest
from streamlit.testing.v1 import AppTest

from test_recommendations import package
from test_rag_integration import rag_completion
from smartbpm.recommendation_llm import LLMClient, LLMConfig, ProviderError
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.rag_knowledge import load_knowledge
from smartbpm.rag_retrieval import retrieve_context


@pytest.fixture(autouse=True)
def _groq_provider(monkeypatch):
    """This module covers the Groq path, kept selectable to reproduce earlier results (default provider is OpenAI)."""
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')


ROOT=Path(__file__).resolve().parents[1]


def button(app,label):
    return next(b for b in app.button if b.label==label)


def checkbox(app,label):
    return next(c for c in app.checkbox if c.label.startswith(label))


@pytest.fixture
def ui(package,tmp_path,monkeypatch):
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB',str(tmp_path/'ui.sqlite3'))
    # A FAKE key: these tests exercise RAG behaviour with generation available; generation itself is mocked per
    # test and conftest fails any real HTTP request.
    monkeypatch.setenv('GROQ_API_KEY','TEST-ONLY-FAKE-KEY')
    monkeypatch.setattr('smartbpm.ui_recommendations.retrieve',lambda *a,**k:package)
    import requests
    monkeypatch.setattr(requests.sessions.Session,'request',lambda *a,**k:pytest.fail('Unexpected HTTP request'))
    return AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()


def open_rag(ui):
    ui.sidebar.radio[0].set_value('AI Recommendations').run()
    checkbox(ui,'Ground recommendations').check().run()
    return ui


def test_ready_sources_exports_and_scope_state(ui,package):
    app=open_rag(ui)
    assert not app.exception and any('RAG ready' in s.value for s in app.success)
    button(app,'Load verified evidence').click().run()
    assert not app.exception
    assert any('OFF-003' in m.value for m in app.markdown)  # official passage shown in step 2
    assert not button(app,'Generate recommendations').disabled
    assert any(b.label=='Export retrieved source snapshot' for b in app.get('download_button'))
    next(s for s in app.selectbox if s.label=='Process analysis scope').set_value('Cases containing activity').run()
    assert not app.exception and not any(b.label=='Generate recommendations' for b in app.button)
    next(s for s in app.selectbox if s.label=='Process analysis scope').set_value('Full event log').run()
    assert not app.exception and any(b.label=='Generate recommendations' for b in app.button)


def test_generate_review_reuse_and_navigation(ui,package,monkeypatch):
    calls=[]
    def generate(self,package,maximum=1,*,rag=None):
        calls.append(rag)
        return rag_completion(package,rag)['content'],{'usage':{},'estimated_cost':None,'mock':False,'provider':'injected-ui-fixture','model':'fixture'}
    monkeypatch.setattr(LLMClient,'generate',generate)
    app=open_rag(ui)
    button(app,'Load verified evidence').click().run()
    assert not calls
    button(app,'Generate recommendations').click().run()
    assert not app.exception and len(calls)==1
    assert any('Why we think so' in m.value for m in app.markdown)
    assert any('What the official rules say' in m.value for m in app.markdown)
    assert any('This is a candidate, not a decision.' in w.value for w in app.warning)
    button(app,'Generate recommendations').click().run()
    assert not app.exception and len(calls)==1
    assert any('Reused saved result' in i.value for i in app.info)
    assert button(app,'Continue to Simulation & Comparison').disabled
    next(t for t in app.text_input if t.label=='Reviewer name').set_value('Test reviewer')
    next(t for t in app.text_area if t.label=='Review notes').set_value('Test review of evidence and documented context; hypothetical feasibility.')
    next(s for s in app.selectbox if s.label=='Review decision').set_value('approved')
    checkbox(app,'I reviewed').check()
    button(app,'Save review').click().run()
    assert not app.exception and not button(app,'Continue to Simulation & Comparison').disabled
    button(app,'Continue to Simulation & Comparison').click().run()
    assert not app.exception
    assert app.sidebar.radio[0].value=='Simulation & Comparison'
    assert app.sidebar.radio[1].value=='Current vs AI-recommended'
    assert len(calls)==1


def test_missing_knowledge_blocks_rag_without_provider(ui,monkeypatch):
    from smartbpm.rag_knowledge import KnowledgeError
    def absent(*a): raise KnowledgeError('Knowledge files are missing')
    monkeypatch.setattr('smartbpm.ui_recommendations.load_knowledge',absent)
    app=open_rag(ui)
    button(app,'Load verified evidence').click().run()
    assert not app.exception and button(app,'Generate recommendations').disabled
    assert any('RAG unavailable' in w.value for w in app.warning)
    checkbox(app,'Ground recommendations').uncheck().run()
    assert not app.exception and not button(app,'Generate recommendations').disabled


def test_empty_retrieval_and_empty_selection(ui,monkeypatch):
    knowledge=load_knowledge(ROOT/'data/rag_knowledge')
    knowledge=deepcopy(knowledge);knowledge['records']=[]
    monkeypatch.setattr('smartbpm.ui_recommendations.load_knowledge',lambda *a:knowledge)
    app=open_rag(ui)
    button(app,'Load verified evidence').click().run()
    assert not app.exception and button(app,'Generate recommendations').disabled
    assert any('No relevant approved passages' in w.value for w in app.warning)
    next(s for s in app.multiselect if s.label=='Evidence supplied to the analyst').set_value([]).run()
    assert button(app,'Generate recommendations').disabled


def test_provider_error_clear_and_no_auto_retry(ui,monkeypatch):
    calls=[]
    def fail(*a,**k):
        calls.append(True)
        raise ProviderError('Groq request timed out. No automatic retry was made; try again explicitly.')
    monkeypatch.setattr(LLMClient,'generate',fail)
    app=open_rag(ui)
    button(app,'Load verified evidence').click().run()
    button(app,'Generate recommendations').click().run()
    assert not app.exception and len(calls)==1 and any('timed out' in e.value for e in app.error)
    checkbox(app,'Include verified global ML').uncheck().run()
    assert len(calls)==1


def test_saved_proposal_shows_retrieved_and_cited_sources(ui,package,monkeypatch):
    from smartbpm.rag_validation import retrieval_citation_summary
    seen={}
    def generate(self,package,maximum=1,*,rag=None):
        seen['rag']=rag
        return rag_completion(package,rag)['content'],{'usage':{},'estimated_cost':None,'mock':False,'provider':'injected-ui-fixture','model':'fixture'}
    monkeypatch.setattr(LLMClient,'generate',generate)
    app=open_rag(ui)
    button(app,'Load verified evidence').click().run()
    button(app,'Generate recommendations').click().run()
    assert not app.exception
    retrieved=[f"{p['source_id']}/{p['passage_id']}" for p in seen['rag']['passages']]
    caption=next(c.value for c in app.caption if c.value.startswith('Retrieved '))
    assert caption.startswith(f'Retrieved {len(retrieved)}: ' + ', '.join(retrieved))
    assert ' · Cited 1: ' in caption
    summary=retrieval_citation_summary(seen['rag'],[{'source_id':seen['rag']['passages'][0]['source_id'],'passage_id':seen['rag']['passages'][0]['passage_id']}])
    assert summary['cited_subset_of_retrieved'] and summary['cited']==retrieved[:1] and summary['uncited']==retrieved[1:]
    assert retrieval_citation_summary(None,[])=={'retrieved':[],'cited':[],'uncited':[],'cited_subset_of_retrieved':True}
    assert not retrieval_citation_summary(seen['rag'],[{'source_id':'X','passage_id':'Y'}])['cited_subset_of_retrieved']


def test_reruns_and_widget_changes_never_generate(ui,monkeypatch):
    """Generation is button-triggered only: loading, toggling RAG and other reruns make no call."""
    calls=[]
    monkeypatch.setattr(LLMClient,'generate',lambda *a,**k:calls.append(1) or pytest.fail('generate called without a click'))
    app=ui
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    button(app,'Load verified evidence').click().run()
    checkbox(app,'Ground recommendations').check().run()
    checkbox(app,'Ground recommendations').uncheck().run()
    app.run();app.run()
    assert not app.exception and calls==[]
