"""Decision trail on Simulation & Comparison: six linked steps read from research_trace; gaps shown in red."""
from copy import deepcopy
from pathlib import Path

import pytest

from smartbpm import ui_decision_trail as trail
from smartbpm.simulation import gap_scenario
from smartbpm.simulation.evaluation import profile

ROOT = Path(__file__).resolve().parents[1]
TITLES = [title for _, _, title in trail.STEPS]


@pytest.fixture
def report(gap_repository, model, events, monkeypatch):
    from smartbpm.scenario_service import run_approved_scenario
    monkeypatch.setattr(gap_scenario, 'calibrate', lambda *a: (model, profile(events)))
    record = gap_repository.recommendations()[0]
    scenario = record['content']['proposed_scenarios'][0]['name']
    return run_approved_scenario(ROOT, gap_repository, record['recommendation_id'], scenario, 100, (1, 2))[0]


def by_key(report):
    return {step['key']: step for step in trail.trail_steps(report)}


def test_approved_trace_links_all_six_steps(report):
    steps = trail.trail_steps(report)
    assert [s['key'] for s in steps] == ['finding', 'prediction', 'rule', 'suggestion', 'decision', 'whatif']
    status = {s['key']: s['status'] for s in steps}
    assert status == {'finding': 'ok', 'prediction': 'not used', 'rule': 'none retrieved',
                      'suggestion': 'ok', 'decision': 'ok', 'whatif': 'ok'}
    decision = by_key(report)['decision']
    assert 'Test reviewer' in decision['sentence'] and 'Synthetic gap scenario reviewed' in decision['sentence']
    assert decision['details']['date'] and len(decision['details']['date']) == 10
    assert by_key(report)['finding']['details']['evidence_package_id'] == report['research_trace']['analysis']['evidence_package_id']
    assert trail.trace_integrity(report)[0]


@pytest.mark.parametrize('damage,key', [
    (lambda t: t['approval'].update(notes=''), 'decision'),
    (lambda t: t['approval']['history'][-1].update(created_at=''), 'decision'),
    (lambda t: t['analysis'].update(cited_findings=[]), 'finding'),
    (lambda t: t['recommendation'].update(generation_content_hash=None), 'suggestion'),
    (lambda t: t.pop('ML_relationship'), 'prediction'),
    (lambda t: t['recommendation']['content'].update(source_citations=[{'source_id': 'S1', 'passage_id': 'X-001'}]), 'rule'),
    (lambda t: t['simulation'].update(comparison_sha256='0' * 64), 'whatif'),
])
def test_missing_links_are_shown_not_hidden(report, damage, key):
    damaged = deepcopy(report)
    damage(damaged['research_trace'])
    steps = trail.trail_steps(damaged)
    assert len(steps) == 6  # a gap never removes a step
    assert by_key(damaged)[key]['status'] == 'missing'
    assert not trail.trace_integrity(damaged)[0]  # and the trace ID no longer verifies


def test_no_trace_marks_every_step_missing():
    assert [s['status'] for s in trail.trail_steps({})] == ['missing'] * 6


@pytest.mark.integration
def test_trail_renders_all_six_steps_for_the_approved_recommendation(gap_repository, model, events, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(gap_repository.path))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setattr(gap_scenario, 'calibrate', lambda *a: (model, profile(events)))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()  # earlier engines' section (no longer the landing one)
    assert any(m.value == '### ' + trail.TRAIL_TITLE for m in app.markdown)
    assert any('Run the what-if above to see its decision trail' in i.value for i in app.info)
    next(i for i in app.number_input if i.label == 'Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label == 'Scenario replications').set_value(2)
    next(b for b in app.button if b.label == 'Run baseline and approved scenario').click().run()
    assert not app.exception and not app.error
    markdown = [m.value for m in app.markdown]
    headings = [m for m in markdown if any(m == f'**{n} · {t}**' for n, t in enumerate(TITLES, 1))]
    assert headings == [f'**{n} · {t}**' for n, t in enumerate(TITLES, 1)]
    assert any(m.startswith('Approved by Test reviewer on ') and 'Synthetic gap scenario reviewed' in m for m in markdown)
    assert any(m.startswith('None retrieved') for m in markdown)
    assert not any(m.startswith(':red[') for m in markdown)  # approved and fully linked: nothing missing
    assert any(c.value.startswith('Trace verified: ID ') for c in app.caption)
    assert sum(e.label == 'IDs and hashes (analysts)' for e in app.expander) == 6


from test_gap_engine import gap_repository, model, events  # noqa: E402,F401  (fixtures)
