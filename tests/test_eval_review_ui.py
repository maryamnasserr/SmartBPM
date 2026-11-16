"""Block 6: reviewing evaluation proposals in the dashboard (temporary databases only, no network).

Valid proposals are pending and reviewable with a reviewer name; invalid answers are listed with their failure
reasons but have no review form and can never be approved; rejected proposals never reach the simulation; legacy
approvals (no reviewer name) are labelled for re-review.
"""
import json
from pathlib import Path
import importlib.util

import pytest
from streamlit.testing.v1 import AppTest

from test_recommendations import FakeAdapter, adapter_config, completion, package  # noqa: F401 (fixture)
from smartbpm.recommendation_llm import LLMClient, PROMPT_VERSION
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.simulation_interventions import approved_specs, executable_specs

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('evaluate_rag_ui', ROOT / 'scripts/evaluate_rag.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
FAILURE = 'validator: RAG recommendation requires retrieved source citations'


@pytest.fixture
def eval_db(package, tmp_path):
    """A valid proposal (stored generation) + an invalid answer recorded only in the eval ledger."""
    db = tmp_path / 'eval.sqlite3'
    repo = RecommendationRepository(db)
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)
    raw = tmp_path / 'live_x' / 'SEL-C__groq_rag__attempt1.json'
    raw.parent.mkdir()
    invalid = {'recommendations': [{'intervention_type': 'repeat_probability_adjustment', 'target_activity': 'Review',
                                    'affected_activities': ['Review'], 'source_citations': [],
                                    'proposed_scenarios': [{'name': 'conservative', 'relative_change': -0.1}]}],
               'abstention_reason': ''}
    raw.write_text(json.dumps({'raw_response': {'content': json.dumps(invalid)}}), encoding='utf-8')
    runner.AttemptLedger(db).add(request_key='k-invalid', selection_id='SEL-C', arm='groq_rag', status='invalid_output',
                                 failure_reasons=[FAILURE], input_tokens=1, output_tokens=1, finish_reason='stop',
                                 latency_seconds=1.0, created_at='2026-11-13T19:36:39+00:00',
                                 raw_response_path=str(raw), prompt_version=PROMPT_VERSION, model='m',
                                 generation_id=None)
    return repo


def open_page(db, monkeypatch, page='AI Recommendations'):
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(db))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    import requests
    monkeypatch.setattr(requests.sessions.Session, 'request', lambda *a, **k: pytest.fail('Unexpected HTTP request'))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    return app


def review(app, decision, reviewer='Test reviewer', notes='Evidence, assumptions and feasibility reviewed in a test.'):
    next(t for t in app.text_input if t.label == 'Reviewer name').set_value(reviewer)
    next(t for t in app.text_area if t.label == 'Review notes').set_value(notes)
    next(s for s in app.selectbox if s.label == 'Review decision').set_value(decision)
    next(c for c in app.checkbox if c.label.startswith('I reviewed')).check()
    next(b for b in app.button if b.label == 'Save review').click().run()
    assert not app.exception


@pytest.mark.integration
def test_eval_db_shows_pending_proposal_and_invalid_list_without_review_form(eval_db, monkeypatch):
    app = open_page(eval_db.path, monkeypatch)
    assert any('Evaluation review database' in i.value for i in app.info)
    labels = [e.label for e in app.expander]
    assert any(l.startswith('MODEL · ') and l.endswith('pending review') for l in labels)
    assert any(c.value.startswith('In simulation terms: reduce repetition of Review') for c in app.caption)
    assert any('Invalid – not reviewable' in m.value for m in app.markdown)
    assert any(l.startswith('INVALID · SEL-C · groq_rag') for l in labels)
    assert any(FAILURE in m.value for m in app.markdown)
    # One review form per VALID proposal only: the invalid answer has none.
    assert sum(b.label == 'Save review' for b in app.button) == len(eval_db.recommendations()) == 1


@pytest.mark.integration
def test_approve_stores_reviewer_timestamp_notes_and_is_runnable(eval_db, monkeypatch):
    app = open_page(eval_db.path, monkeypatch)
    review(app, 'approved', reviewer='')  # no reviewer name: refused
    assert any('requires the reviewer name' in e.value for e in app.error)
    assert eval_db.recommendations()[0]['review_status'] == 'pending'
    review(app, 'approved')
    record = eval_db.recommendations()[0]
    latest = record['review_history'][-1]
    assert (record['review_status'], latest['reviewer'], latest['notes']) == (
        'approved', 'Test reviewer', 'Evidence, assumptions and feasibility reviewed in a test.')
    assert latest['created_at'].endswith('+00:00') and not record['legacy_approval']
    assert [s['recommendation_id'] for s in executable_specs(eval_db)] == [record['recommendation_id']]
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception
    choice = next(s for s in app.selectbox if s.label == 'Approved recommendation')
    assert record['recommendation_id'] in choice.options[0] or record['recommendation_id'] in str(choice.value)


@pytest.mark.integration
def test_reject_keeps_proposal_out_of_the_simulation(eval_db, monkeypatch):
    app = open_page(eval_db.path, monkeypatch)
    review(app, 'rejected')
    record = eval_db.recommendations()[0]
    assert record['review_status'] == 'rejected' and record['review_history'][-1]['reviewer'] == 'Test reviewer'
    assert approved_specs(eval_db) == [] and executable_specs(eval_db) == []
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception and any('No approved supported' in i.value for i in app.info)


def test_invalid_answer_cannot_be_approved(eval_db):
    """Invalid answers are never stored as proposals, so there is nothing an approval could point at."""
    assert all(r['generation']['generation_id'] for r in eval_db.recommendations())
    with pytest.raises(ValueError, match='Unknown recommendation'):
        eval_db.review('k-invalid', 'approved', 'Trying to approve an invalid answer', 'Test reviewer')
    with pytest.raises(ValueError, match='Unknown recommendation'):
        eval_db.review('SEL-C__groq_rag__attempt1', 'approved', 'Trying again', 'Test reviewer')


@pytest.mark.integration
def test_legacy_approval_is_labelled_until_re_reviewed(package, tmp_path, monkeypatch):
    repo = RecommendationRepository(tmp_path / 'production.sqlite3')
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)
    rid = repo.recommendations()[0]['recommendation_id']
    repo.review(rid, 'approved', 'Human approval received in chat: approve for hypothetical simulation.')  # no reviewer
    assert repo.recommendations()[0]['legacy_approval']
    app = open_page(repo.path, monkeypatch)
    assert any(e.label.startswith('Legacy approval – re-review required · ') for e in app.expander)
    assert any('Legacy approval – re-review required' in w.value for w in app.warning)
    # The card does not claim the legacy approval can run in the simulation.
    assert any(m.value == 'Not yet: this approval has no named reviewer. Re-review it in Step 4 first.'
               for m in app.markdown)
    assert not any(m.value.startswith('**Yes** — ') for m in app.markdown)
    assert not any('Evaluation review database' in i.value for i in app.info)  # production database: no eval banner
    review(app, 'approved', notes='Re-reviewed in the form: evidence, assumptions and feasibility checked.')
    assert not repo.recommendations()[0]['legacy_approval']
    assert len(repo.recommendations()[0]['review_history']) == 2  # the legacy record is kept, not overwritten
    assert not any(e.label.startswith('Legacy approval') for e in app.expander)
    assert not any(m.value.startswith('Not yet: this approval has no named reviewer') for m in app.markdown)
    assert any(m.value.startswith('**Yes** — after approval') for m in app.markdown)


@pytest.mark.integration
def test_legacy_approval_is_blocked_from_the_simulation_until_re_reviewed(package, tmp_path, monkeypatch):
    from smartbpm.scenario_service import run_approved_scenario
    from smartbpm.simulation.repeat_scenario import ENGINE
    from smartbpm.simulation_interventions import LEGACY_BLOCKED, intervention_for_simulation
    repo = RecommendationRepository(tmp_path / 'production.sqlite3')
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)
    rid = repo.recommendations()[0]['recommendation_id']
    repo.review(rid, 'approved', 'Human approval received in chat: approve for hypothetical simulation.')  # no reviewer
    spec = approved_specs(repo, engine=ENGINE)[0]
    assert (spec['support_status'], spec['simulation_ready'], spec['support_reason']) == ('legacy_blocked', False, LEGACY_BLOCKED)
    assert executable_specs(repo) == []
    with pytest.raises(ValueError, match='legacy approval without a reviewer name'):
        intervention_for_simulation(repo, rid, engine=ENGINE, dataset_sha256=package['dataset_sha256'], model={})
    with pytest.raises(ValueError, match='currently approved'):
        run_approved_scenario(ROOT, repo, rid, 'conservative', 100, (1, 2))
    app = open_page(repo.path, monkeypatch, 'Simulation & Comparison')
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception
    assert any(rid in w.value and 'legacy approval without a reviewer name' in w.value for w in app.warning)
    assert any('No approved supported' in i.value for i in app.info)
    repo.review(rid, 'approved', 'Re-reviewed with evidence, assumptions and feasibility checked.', 'Test reviewer')
    assert [s['recommendation_id'] for s in executable_specs(repo)] == [rid]
    app.run()
    assert not any('legacy approval without a reviewer name' in w.value for w in app.warning)


def test_reviewer_column_migration_keeps_old_reviews(tmp_path, package):
    import sqlite3
    db = tmp_path / 'old.sqlite3'
    repo = RecommendationRepository(db)
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([completion(package)])), repo)
    rid = repo.recommendations()[0]['recommendation_id']
    with sqlite3.connect(db) as con:  # simulate a database created before reviewer names existed
        con.execute('CREATE TABLE reviews_old AS SELECT sequence, recommendation_id, status, notes, created_at FROM reviews')
        con.execute('DROP TABLE reviews')
        con.execute('ALTER TABLE reviews_old RENAME TO reviews')
        con.execute("INSERT INTO reviews(recommendation_id,status,notes,created_at) VALUES(?,?,?,?)",
                    (rid, 'approved', 'approved in chat', '2026-10-27T22:31:07+00:00'))
    reopened = RecommendationRepository(db)
    record = reopened.recommendations()[0]
    assert record['review_status'] == 'approved' and record['legacy_approval'] and record['reviewer'] == ''
