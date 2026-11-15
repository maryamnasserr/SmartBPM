"""B6: the What-if analysis section of Scenario Comparison (saved results by default; small re-run; exports)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartbpm import whatif

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.integration


@pytest.fixture
def app(monkeypatch, tmp_path):
    if not (ROOT / 'outputs/reports/final/whatif_sweep.json').exists():
        pytest.skip('Saved what-if results unavailable')
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(tmp_path / 'empty.sqlite3'))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setattr('requests.post', lambda *a, **k: pytest.fail('The what-if section must never call Groq'))
    page = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=180).run()
    page.sidebar.radio[0].set_value('Simulation & Comparison').run()
    page.sidebar.radio[1].set_value('Scenario Comparison').run()
    next(r for r in page.radio if r.label == 'Scenario Comparison view').set_value('What-if analysis (analyst runs)').run()
    assert not page.exception
    return page


def test_section_shows_saved_results_with_disclaimer_and_separation(app):
    assert any(whatif.DISCLAIMER in i.value for i in app.info)
    assert any('separate from AI recommendations' in c.value for c in app.caption)
    assert any(whatif.UPPER_BOUND_NOTE in c.value for c in app.caption)
    assert len(app.get('plotly_chart')) == 2  # median and P90 sweep charts, one line per transition
    assert len(app.dataframe) == 3  # baseline, top-3 comparison, rework
    top3 = app.dataframe[1].value
    assert set(top3['reduction']) == {'25%', '50%'} and len(top3) == 6
    labels = {b.label for b in app.get('download_button')}
    assert {'Export baseline (CSV)', 'Export sweep (CSV)', 'Export top-3 comparison (CSV)', 'Export rework (CSV)'} <= labels
    assert not any('No approved supported' in i.value for i in app.info)  # independent of AI approvals


def test_quick_rerun_of_one_point_with_small_n(app):
    next(s for s in app.selectbox if s.label == 'Transition').set_value('Request Payment → Payment Handled')
    next(s for s in app.slider if s.label == 'Reduction (%)').set_value(50)
    next(n for n in app.number_input if n.label == 'Replications').set_value(2)
    next(n for n in app.number_input if n.label == 'Histories per replication').set_value(200)
    next(b for b in app.button if b.label == 'Re-run this point').click().run()
    assert not app.exception
    result = app.session_state['whatif_rerun_result']
    assert (result['reduction'], result['reps'], result['cases']) == (50, 2, 200)
    assert result['point']['difference']['median_days']['mean'] < 0
    assert len(app.dataframe) == 4
    assert any('Quick re-run: Request Payment → Payment Handled at 50%' in c.value for c in app.caption)


def test_default_view_is_unchanged_for_approved_scenarios(monkeypatch, tmp_path):
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(tmp_path / 'empty.sqlite3'))
    page = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=180).run()
    page.sidebar.radio[0].set_value('Simulation & Comparison').run()
    page.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not page.exception
    assert next(r for r in page.radio if r.label == 'Scenario Comparison view').value == 'Approved AI recommendation scenarios'
    assert any('No approved supported' in i.value for i in page.info) and not page.get('plotly_chart')
