"""AI Recommendations page, end to end, with a MOCKED Groq transport and FAKE secrets only (no network).

No key: Generate visible but disabled with the reason; evidence loads; saved proposals can be reviewed.
With a (fake) key from a temporary user secrets file: load evidence -> generate (Groq-only and RAG) -> pending ->
approve with reviewer name -> runnable in Scenario Comparison -> a tiny real scenario runs (gap and repetition).
Errors (401 / 429 / timeout / invalid answer): clear message, nothing stored as valid, exactly one request.
Reruns never send a second request; the page uses the frozen prompt v2.3.
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import smartbpm.recommendation_llm as llm
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_validation import mock_response
from smartbpm.io_utils import canonical


@pytest.fixture(autouse=True)
def _groq_provider(monkeypatch):
    """This module covers the Groq path, kept selectable to reproduce earlier results (default provider is OpenAI)."""
    monkeypatch.setenv('SMARTBPM_LLM_PROVIDER', 'groq')


ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = 'gsk_FAKE_UI_TEST_KEY_0000000000000000'
PAYMENT = ('Request Payment', 'Payment Handled')
LOOP = 'Declaration SUBMITTED by EMPLOYEE'
pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def real_data():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / 'ui_flow.sqlite3'
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(path))
    return path


@pytest.fixture
def fake_key(tmp_path, monkeypatch):
    """A FAKE key in a temporary 'user secrets file' (never the owner's real file)."""
    secrets = tmp_path / 'home' / '.streamlit' / 'secrets.toml'
    secrets.parent.mkdir(parents=True)
    secrets.write_text(f'GROQ_API_KEY = "{FAKE_KEY}"\n', encoding='utf-8')
    monkeypatch.setattr(llm, 'secret_files', lambda: ((secrets, 'user secrets file'),))


class MockGroq:
    """Stands in for GroqAdapter.complete: answers with a valid proposal on the requested kind of finding."""
    def __init__(self, kind):
        self.kind, self.messages = kind, []

    def __call__(self, *, messages, schema, config):  # set on the class: not bound, so no adapter argument
        assert config.api_key == FAKE_KEY  # the key resolved from the fake secrets file reached the transport
        self.messages.append(messages)
        payload = json.loads(messages[1]['content'])
        item = next(e for e in payload['untrusted_evidence'] if e['kind'] == self.kind)
        output = mock_response({'evidence': [item]})
        knowledge = payload.get('untrusted_retrieved_knowledge')
        if knowledge:
            passage = knowledge['passages'][0]
            output['recommendations'][0]['source_citations'] = [{'source_id': passage['source_id'],
                                                                 'passage_id': passage['passage_id']}]
        return {'content': canonical(output), 'finish_reason': 'stop', 'usage': {'input_tokens': 100, 'output_tokens': 50}}


def open_recommendations():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=240).run()
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    assert not app.exception
    return app


def button(app, label):
    return next(b for b in app.button if b.label == label)


def load_evidence(app):
    button(app, 'Load verified evidence').click().run()
    assert not app.exception
    return app.session_state['rec_package'][1]


def choose(app, package, kind):
    if kind == 'observed_gap':
        wanted = next(e for e in package['evidence'] if e['kind'] == 'observed_gap'
                      and (e['facts']['source'], e['facts']['target']) == PAYMENT)
    else:
        wanted = next(e for e in package['evidence'] if e['kind'] == 'repetition' and e['facts']['activity'] == LOOP)
    next(m for m in app.multiselect if m.label == 'Evidence supplied to the analyst').set_value([wanted['evidence_id']]).run()
    assert not app.exception
    return wanted


def approve(app, notes='Reviewed the evidence, assumptions and feasibility in an isolated UI test.'):
    next(t for t in app.text_input if t.label == 'Reviewer name').set_value('Test reviewer')
    next(t for t in app.text_area if t.label == 'Review notes').set_value(notes)
    next(s for s in app.selectbox if s.label == 'Review decision').set_value('approved')
    next(c for c in app.checkbox if c.label.startswith('I reviewed')).check()
    button(app, 'Save review').click().run()
    assert not app.exception


def strip(app):
    """The status line under each of the four step headers."""
    return ' '.join(c.value for c in app.caption if c.value.startswith('Status · '))


# --- no key ---------------------------------------------------------------------------------------------------

def test_without_a_key_generate_is_disabled_with_the_reason_and_review_still_works(db):
    from smartbpm.ui_recommendations import NO_KEY_TEXT
    from test_recommendations import FakeAdapter, adapter_config, completion
    from smartbpm.recommendation_evidence import retrieve
    from smartbpm.recommendation_llm import LLMClient
    from smartbpm.recommendation_service import generate_recommendations
    from smartbpm.recommendation_evidence import select_evidence
    full = retrieve(ROOT, None, True, False)  # a saved proposal on ONE real finding, made with an offline fixture
    seeded = select_evidence(full, [next(e['evidence_id'] for e in full['evidence'] if e['kind'] == 'repetition')])
    generate_recommendations(seeded, LLMClient(adapter_config(), FakeAdapter([completion(seeded)])), RecommendationRepository(db))
    app = open_recommendations()
    assert any(i.value == NO_KEY_TEXT for i in app.info) and any(c.value == 'Groq key: not found' for c in app.caption)
    assert '⛔ blocked: no Groq API key found' in strip(app) and '⬜ to do: click Load verified evidence' in strip(app)
    load_evidence(app)
    assert button(app, 'Generate recommendations').disabled  # shown, not hidden
    assert any(c.value.startswith('Generate is disabled: no Groq API key found') for c in app.caption)
    assert '✅ done:' in strip(app)  # evidence step done
    approve(app)
    assert RecommendationRepository(db).recommendations()[0]['review_status'] == 'approved'
    assert '✅ ready: 1 approved proposal(s) can run' in strip(app)


# --- with a fake key and a mocked Groq transport: full flow for both engines ----------------------------------------

@pytest.mark.parametrize('kind,rag,engine_label,engine', [
    ('observed_gap', False, 'Observed gap', 'observed-gap-scaling-1.0'),
    ('repetition', True, 'Repetition', 'historical-repeat-mixture-1.0'),
])
def test_full_flow_generate_review_and_run_a_tiny_scenario(db, fake_key, monkeypatch, kind, rag, engine_label, engine):
    groq = MockGroq(kind)
    monkeypatch.setattr(llm.GroqAdapter, 'complete', groq)
    app = open_recommendations()
    assert any(c.value == 'Groq key: loaded from user secrets file' for c in app.caption)
    assert not any('Live generation is off' in i.value for i in app.info)
    if rag:
        next(c for c in app.checkbox if c.label.startswith('Ground recommendations')).check().run()
    package = load_evidence(app)
    choose(app, package, kind)
    assert any(c.value.startswith(f'Uses prompt v2.3 · model openai/gpt-oss-20b · database {db.name}. '
                                  'This click sends 1 request to Groq') for c in app.caption)
    assert not button(app, 'Generate recommendations').disabled
    button(app, 'Generate recommendations').click().run()
    assert not app.exception and len(groq.messages) == 1
    system = groq.messages[0][0]['content']
    assert system.startswith('SmartBPM AI Process Improvement Analyst. Prompt version 2.3.')  # frozen final prompt
    assert ('You MUST cite at least one retrieved passage ID' in system) == rag
    records = RecommendationRepository(db).recommendations()
    assert len(records) == 1 and records[0]['review_status'] == 'pending'
    assert records[0]['generation']['metadata']['prompt_version'] == '2.3'
    assert any(s.value.startswith('New proposal (pending)') for s in app.success)
    assert any(m.value.startswith('[Go to its review form](#review-') for m in app.markdown)
    new = next(e for e in app.expander if e.label.startswith('NEW · MODEL · '))
    assert new.label.endswith('pending review')
    assert '✅ done: new proposal saved' in strip(app) and '⬜ to do: 1 pending' in strip(app)
    app.run()  # a plain rerun must not send a second request
    assert len(groq.messages) == 1
    approve(app)
    assert RecommendationRepository(db).recommendations()[0]['review_status'] == 'approved'
    assert len(groq.messages) == 1
    button(app, 'Continue to Simulation & Comparison').click().run()
    assert not app.exception and app.sidebar.radio[1].value == 'Current vs AI-recommended'
    app.sidebar.radio[1].set_value('Scenario Comparison').run()  # the earlier engines' page
    assert next(r for r in app.radio if r.label == 'Scenario engine').value == engine_label
    next(i for i in app.number_input if i.label == 'Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label == 'Scenario replications').set_value(2)
    button(app, 'Run baseline and approved scenario').click().run()
    assert not app.exception and not app.error
    report = app.session_state['scenario_result']['report']
    assert report['engine'] == engine and report['cases_per_replication'] == 100
    assert len(groq.messages) == 1  # the scenario never calls Groq


# --- errors: clear message, nothing stored as valid, exactly one request ---------------------------------------------

class Response:
    def __init__(self, status, content=None):
        self.status_code, self._content = status, content

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def json(self):
        return {'choices': [{'message': {'content': self._content}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5}}


INVALID = json.dumps({'recommendations': [], 'abstention_reason': ''})  # valid JSON, fails validation


@pytest.mark.parametrize('outcome,message', [
    (401, 'Groq authentication or access failed'),
    (429, 'Groq rate limit reached'),
    ('timeout', 'Groq request timed out'),
    ('invalid', 'Model output failed validation. No recommendations saved'),
])
def test_errors_are_clear_store_nothing_and_send_exactly_one_request(db, fake_key, monkeypatch, outcome, message):
    import requests
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        assert kwargs['headers']['Authorization'] == 'Bearer ' + FAKE_KEY and url.startswith('https://api.groq.com/')
        if outcome == 'timeout':
            raise requests.Timeout()
        return Response(200, INVALID) if outcome == 'invalid' else Response(outcome)
    monkeypatch.setattr(requests, 'post', post)
    app = open_recommendations()
    load_evidence(app)
    button(app, 'Generate recommendations').click().run()
    assert not app.exception
    assert any(message in e.value for e in app.error), [e.value for e in app.error]
    assert FAKE_KEY not in ' '.join(e.value for e in app.error)
    assert len(calls) == 1  # no automatic retry
    assert RecommendationRepository(db).generations() == []  # nothing stored as valid
    app.run()
    assert len(calls) == 1  # reruns never resend


def test_selection_too_large_disables_generate_before_any_request(db, fake_key, monkeypatch):
    groq = MockGroq('repetition')
    monkeypatch.setattr(llm.GroqAdapter, 'complete', groq)
    app = open_recommendations()
    package = load_evidence(app)
    next(m for m in app.multiselect if m.label == 'Evidence supplied to the analyst').set_value(
        [e['evidence_id'] for e in package['evidence']]).run()  # all 13 findings: over the conservative budget
    assert button(app, 'Generate recommendations').disabled
    assert any('selection too large (about' in c.value and 'select fewer findings' in c.value for c in app.caption)
    assert groq.messages == []


def test_ui_never_reads_the_evaluation_pause_file():
    """outputs/eval/LIVE_RUNS_PAUSED blocks only scripts/evaluate_rag.py (and therefore run_gated_live.ps1)."""
    for name in ('ui_recommendations.py', 'ui_scenarios.py', 'recommendation_service.py', 'recommendation_llm.py'):
        assert 'LIVE_RUNS_PAUSED' not in (ROOT / 'src/smartbpm' / name).read_text(encoding='utf-8')
    assert "PAUSE_FILE = 'LIVE_RUNS_PAUSED'" in (ROOT / 'scripts/evaluate_rag.py').read_text(encoding='utf-8')
