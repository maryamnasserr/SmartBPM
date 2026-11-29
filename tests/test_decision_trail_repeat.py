"""Decision trail for an approved repeat-probability recommendation (the production recommendation type)."""
from pathlib import Path

import pytest

from smartbpm import ui_decision_trail as trail
from smartbpm.simulation.evaluation import profile

ROOT = Path(__file__).resolve().parents[1]
NOTES = 'Repetition scenario reviewed for an isolated decision-trail UI test.'


@pytest.mark.integration
def test_trail_renders_all_six_steps_for_an_approved_repeat_recommendation(repository, model, events, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import smartbpm.scenario_service as service
    record = repository.recommendations()[0]
    assert record['content']['intervention_type'] == 'repeat_probability_adjustment'
    assert not record['generation']['metadata']['mock']
    repository.review(record['recommendation_id'], 'approved', NOTES, 'Test reviewer')
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(repository.path))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setattr(service, 'calibrate', lambda *a: (model, profile(events)))
    monkeypatch.setattr('requests.post', lambda *a, **k: pytest.fail('Scenario must never call Groq'))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()  # earlier engines' section (no longer the landing one)
    assert next(r for r in app.radio if r.label == 'Scenario engine').value == 'Repetition'
    next(i for i in app.number_input if i.label == 'Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label == 'Scenario replications').set_value(2)
    next(b for b in app.button if b.label == 'Run baseline and approved scenario').click().run()
    assert not app.exception and not app.error
    report = app.session_state['scenario_result']['report']
    assert report['research_trace']['simulation']['engine'] == service.ENGINE  # repetition, not observed gap
    markdown = [m.value for m in app.markdown]
    expected = [f'**{n} · {title}**' for n, (_, _, title) in enumerate(trail.STEPS, 1)]
    assert [m for m in markdown if m in expected] == expected
    assert any(m.startswith('Approved by Test reviewer on ') and NOTES in m for m in markdown)
    assert any(m.startswith('The data showed: “Review” happens more than once') for m in markdown)
    assert any(m.startswith('With the “') and 'simulated runs' in m for m in markdown)
    assert not any(m.startswith(':red[') for m in markdown)  # no missing link anywhere
    assert any(c.value.startswith('Trace verified: ID ') for c in app.caption)
    assert [s['status'] for s in trail.trail_steps(report)] == ['ok', 'not used', 'none retrieved', 'ok', 'ok', 'ok']


from test_scenario_workflow import events, model, package, repository  # noqa: E402,F401  (fixtures)
