"""AI Recommendations as a four-step guide: pick a problem, see the evidence, get an AI suggestion, decide.

Pure text helpers are unit-tested. Page checks use AppTest with isolated databases; generation is mocked and any
real HTTP request fails the test (no live Groq call).
"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test_recommendations import FakeAdapter, adapter_config, completion, package  # noqa: F401 (fixture)
from smartbpm.recommendation_llm import LLMClient, LLMConfig
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm import ui_recommendations as page


@pytest.fixture(autouse=True)
def _groq_provider(monkeypatch):
    """This module covers the Groq path, kept selectable to reproduce earlier results (default provider is OpenAI)."""
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')


ROOT = Path(__file__).resolve().parents[1]
STEPS = ['Step 1 · Pick a problem', 'Step 2 · See the evidence', 'Step 3 · Get an AI suggestion', 'Step 4 · Decide']
CARD_SECTIONS = ['**Problem**', '**📊 Why we think so**', '**📘 What the official rules say**', '**Suggested change**',
                 '**Expected effect**', '**Assumptions & risks**', '**Can it be tested in the simulation?**']
NOTES = 'Evidence, assumptions and feasibility reviewed in an isolated guide test.'


# --- pure helpers ---------------------------------------------------------------------------------------------------

def test_finding_text_for_problems_and_context():
    repeat = {'kind': 'repetition', 'facts': {'activity': 'Declaration SUBMITTED by EMPLOYEE', 'cases': 25,
                                              'excess_occurrences': 40, 'cohort_cases': 100}}
    title, description, number_label, number = page.finding_text(repeat)
    assert title == '“Submitted by employee” happens more than once'  # business label, not the raw log name
    assert '25 of 100 declarations' in description and '40 extra times' in description
    assert (number_label, number) == ('Share of declarations', '25%')
    gap = {'kind': 'observed_gap', 'facts': {'source': 'Request Payment', 'target': 'Payment Handled',
                                             'case_count': 1200, 'median_hours': 72.0}}
    title, description, number_label, number = page.finding_text(gap)
    assert title.startswith('Waiting between') and 'not work time' in description
    assert (number_label, number) == ('Typical wait (median)', '3.0 days')
    assert page.finding_text({'kind': 'global_xai', 'facts': {}})[2:] == (None, None)
    assert page.finding_text({'kind': 'repetition', 'facts': {'activity': 'Review', 'cases': 3,
                                                              'excess_occurrences': 4, 'cohort_cases': 10}})[0] \
        == '“Review” happens more than once'  # unknown activity: raw name, no error


@pytest.mark.parametrize('hours,text', [(0.5, '30 minutes'), (5, '5.0 hours'), (47.9, '47.9 hours'), (96, '4.0 days')])
def test_format_hours(hours, text):
    assert page.format_hours(hours) == text


def test_simulation_check_and_decision_text(package):
    repo_record = {'content': {'intervention_type': 'repeat_probability_adjustment', 'target_activity': 'Review'},
                   'evidence_provenance': package['evidence'], 'generation': {'metadata': {'mock': False}}}
    testable, reason = page.simulation_check(repo_record)
    assert testable and reason.startswith('after approval, Simulation & Comparison')
    mock = dict(repo_record, generation={'metadata': {'mock': True}})
    assert page.simulation_check(mock)[0] is False and 'MOCK' in page.simulation_check(mock)[1]
    unbound = dict(repo_record, evidence_provenance=[])
    assert page.simulation_check(unbound) == (False, 'it does not point at exactly one supporting finding')
    assert page.simulation_answer(repo_record).startswith('**Yes** — after approval')
    legacy = dict(repo_record, legacy_approval=True)
    assert page.simulation_answer(legacy) == 'Not yet: this approval has no named reviewer. Re-review it in Step 4 first.'
    assert page.simulation_answer(dict(mock, legacy_approval=True)).startswith('**No** — this is an archived MOCK')
    assert page.decision_text({'review_status': 'pending', 'review_history': []}) is None
    approved = {'review_status': 'approved', 'review_history': [
        {'reviewer': 'A. Reviewer', 'created_at': '2026-11-16T10:00:00+00:00', 'notes': 'ok'}]}
    assert page.decision_text(approved) == 'Approved by A. Reviewer on 2026-11-16'


# --- page --------------------------------------------------------------------------------------------------------------

def no_network(monkeypatch):
    import requests
    monkeypatch.setattr(requests.sessions.Session, 'request', lambda *a, **k: pytest.fail('Unexpected HTTP request'))
    monkeypatch.setattr(requests, 'post', lambda *a, **k: pytest.fail('Unexpected HTTP request'))


def open_page(monkeypatch, db, key=None):
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(db))
    if key:
        monkeypatch.setenv('GROQ_API_KEY', key)
    else:
        monkeypatch.delenv('GROQ_API_KEY', raising=False)
    no_network(monkeypatch)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=240).run()
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    assert not app.exception
    return app


def button(app, label):
    return next(b for b in app.button if b.label == label)


def markdown(app):
    return [m.value for m in app.markdown]


def review(app, decision='approved', notes=NOTES, check=True):
    next(t for t in app.text_input if t.label == 'Reviewer name').set_value('Test reviewer')
    next(t for t in app.text_area if t.label == 'Review notes').set_value(notes)
    next(s for s in app.selectbox if s.label == 'Review decision').set_value(decision)
    box = next(c for c in app.checkbox if c.label.startswith('I reviewed'))
    box.check() if check else box.uncheck()
    button(app, 'Save review').click().run()
    assert not app.exception


@pytest.mark.integration
def test_four_steps_badges_candidate_card_and_decision(package, tmp_path, monkeypatch):
    calls = []

    def generate(self, chosen, maximum=1, *, rag=None):
        calls.append(chosen['package_id'])
        return completion(chosen)['content'], {'usage': {}, 'estimated_cost': None, 'mock': False,
                                               'provider': 'injected-ui-fixture', 'model': 'fixture'}
    monkeypatch.setattr(LLMClient, 'generate', generate)
    monkeypatch.setattr('smartbpm.ui_recommendations.retrieve', lambda *a, **k: package)
    db = tmp_path / 'guide.sqlite3'
    app = open_page(monkeypatch, db, key='TEST-ONLY-FAKE-KEY')
    text = markdown(app)
    assert [s for s in STEPS if any(s in m for m in text)] == STEPS
    assert any(e.label == '⚙️ Settings' for e in app.expander)
    assert any(e.label == 'For analysts – technical details' for e in app.expander)

    # Step 1: plain cards with the 📊 badge; picking needs no AI request.
    button(app, 'Load verified evidence').click().run()
    text = markdown(app)
    assert '“Review” happens more than once' in ' '.join(text) and ':blue-badge[📊 Fact from data]' in text
    assert any(s.value == 'Selected problem' for s in app.success)
    # Step 2: the selected finding's numbers next to the 📘 passages (RAG off: shown, but labelled as not sent).
    assert any(m.label == 'Declarations with a repeat' and m.value == '3' for m in app.metric)
    assert ':gray-badge[📘 Official documentation]' in text
    assert '**' + page.PASSAGES_NOT_SENT + '**' in text and any('OFF-003' in m for m in text)
    assert calls == []

    # Step 3: explicit Generate; the validated result as a 🤖 candidate card with every section.
    button(app, 'Generate recommendations').click().run()
    assert not app.exception and len(calls) == 1
    text = markdown(app)
    assert ':orange-badge[🤖 AI suggestion]' in text
    assert all(section in text for section in CARD_SECTIONS), [s for s in CARD_SECTIONS if s not in text]
    assert any(page.CANDIDATE_TEXT in w.value for w in app.warning)
    assert any(m.startswith('**Yes** — after approval') for m in text)
    assert any(c.value == 'Status · ✅ done: new proposal saved' for c in app.caption)
    button(app, 'Generate recommendations').click().run()  # same inputs: cached, no second request
    assert len(calls) == 1 and any('Reused saved result' in i.value for i in app.info)

    # Step 4: approval needs notes and the checkbox; the stored decision gets the ✅ badge, reviewer and date.
    repo = RecommendationRepository(db)
    review(app, notes='   ')
    assert any('requires the review checkbox and review notes' in e.value for e in app.error)
    review(app, check=False)
    assert any('requires the review checkbox and review notes' in e.value for e in app.error)
    assert repo.recommendations()[0]['review_status'] == 'pending'
    assert not any(':green-badge[✅ Human decision]' == m for m in markdown(app))
    review(app)
    record = repo.recommendations()[0]
    assert record['review_status'] == 'approved'
    text = markdown(app)
    assert ':green-badge[✅ Human decision]' in text
    assert f"**Approved by Test reviewer on {record['review_history'][-1]['created_at'][:10]}**" in text
    assert any(m == 'Reviewer notes: ' + NOTES for m in text)
    assert len(calls) == 1

    # Analyst section: hashes, prompt version, raw JSON and exports.
    captions = ' '.join(c.value for c in app.caption)
    assert package['package_id'] in captions and f'prompt v{page.PROMPT_VERSION}' in captions
    assert any(j.value for j in app.json)
    exports = {b.label for b in app.get('download_button')}
    assert {'Export selected verified evidence', 'Export approved intervention specifications',
            'Export approved real-model recommendations'} <= exports


@pytest.mark.integration
@pytest.mark.parametrize('rag_on', [False, True])
def test_step_2_always_shows_passages_and_says_whether_they_are_sent(package, tmp_path, monkeypatch, rag_on):
    """Retrieval is local, so passages always appear; only RAG on sends them to the AI."""
    from test_rag_integration import rag_completion
    sent = []

    def generate(self, chosen, maximum=1, *, rag=None):
        sent.append(rag)
        content = rag_completion(chosen, rag)['content'] if rag else completion(chosen)['content']
        return content, {'usage': {}, 'estimated_cost': None, 'mock': False, 'provider': 'injected-ui-fixture',
                         'model': 'fixture'}
    monkeypatch.setattr(LLMClient, 'generate', generate)
    monkeypatch.setattr('smartbpm.ui_recommendations.retrieve', lambda *a, **k: package)
    app = open_page(monkeypatch, tmp_path / 'rag_state.sqlite3', key='TEST-ONLY-FAKE-KEY')
    if rag_on:
        next(c for c in app.checkbox if c.label.startswith('Ground recommendations')).check().run()
    button(app, 'Load verified evidence').click().run()
    assert not app.exception and sent == []  # showing passages makes no request
    text = markdown(app)
    shown = [m for m in text if m.startswith('**') and '· OFF-' in m]
    assert shown and any('OFF-003' in m for m in shown)
    assert ('**' + page.PASSAGES_SENT + '**' in text) == rag_on
    assert ('**' + page.PASSAGES_NOT_SENT + '**' in text) == (not rag_on)
    assert any(c.value.startswith('Source: IEEE Task Force BPI Challenge 2020') for c in app.caption)
    status = next(c.value for c in app.caption if c.value.startswith('Status · ') and 'Official documents' in c.value)
    assert ('not sent to the AI' in status) == (not rag_on)
    button(app, 'Generate recommendations').click().run()
    assert not app.exception and len(sent) == 1
    if rag_on:  # exactly the passages shown in step 2 went to the AI
        assert [p['passage_id'] for p in sent[0]['passages']] == [m.split('· ')[-1] for m in shown]
    else:
        assert sent[0] is None


@pytest.mark.integration
def test_mock_fixtures_stay_hidden_by_default(package, tmp_path, monkeypatch):
    db = tmp_path / 'mock.sqlite3'
    generate_recommendations(package, LLMClient(LLMConfig(provider='mock')), RecommendationRepository(db))
    app = open_page(monkeypatch, db)
    assert not any(e.label.startswith('MOCK · ') for e in app.expander)
    assert next(m for m in app.metric if m.label == 'Saved proposals').value == '0'
    assert any(c.value == 'Status · ⛔ blocked: no Groq API key found' for c in app.caption)
    next(c for c in app.checkbox if c.label == 'Show archived MOCK test fixtures').check().run()
    assert any(e.label.startswith('MOCK · ') for e in app.expander)
    assert any(m.startswith('**No** — this is an archived MOCK test fixture') for m in markdown(app))


@pytest.mark.integration
def test_picking_another_problem_changes_what_the_ai_sees(tmp_path, monkeypatch):
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    app = open_page(monkeypatch, tmp_path / 'pick.sqlite3')
    button(app, 'Load verified evidence').click().run()
    assert not app.exception
    evidence = app.session_state['rec_package'][1]['evidence']
    problems = [e for e in evidence if e['kind'] in page.PROBLEM_KINDS]
    summary = [e['evidence_id'] for e in evidence if e['kind'] == 'historical_summary']
    sent = next(m for m in app.multiselect if m.label == 'Evidence supplied to the analyst')
    assert sent.value == [problems[0]['evidence_id']] + summary
    assert sum(b.label == 'Pick this problem' for b in app.button) == len(problems) - 1
    gap = next(e for e in problems if e['kind'] == 'observed_gap')
    next(b for b in app.button if b.key == 'rec_pick_' + gap['evidence_id']).click().run()
    assert not app.exception
    sent = next(m for m in app.multiselect if m.label == 'Evidence supplied to the analyst')
    assert sent.value == [gap['evidence_id']] + summary
    assert any(m.label == 'Typical wait (median)' for m in app.metric)
    assert any(m.value == '**' + page.finding_text(gap)[0] + '**' for m in app.markdown)
