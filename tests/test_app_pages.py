"""Smoke test: all 12 sections of the 5 sidebar pages in app.py render without an exception.

Navigation only (sidebar radios); no buttons are clicked, so no model, simulation or
provider request is executed. GROQ_API_KEY is removed for the run.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PAGES = {
    'Overview': ['Overview'],
    'Process Discovery': ['Process Mining', 'Activities & resources', 'Variants & repetition',
                          'Case explorer', 'Case boundaries'],
    'Performance & Machine Learning': ['Performance Investigation', 'Predictive Analytics', 'ML Preparation'],
    'AI Recommendations': ['AI Recommendations'],
    'Simulation & Comparison': ['Process Simulation', 'Scenario Comparison'],
}


@pytest.mark.integration
def test_all_12_sections_render_without_exception(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    assert sum(len(sections) for sections in PAGES.values()) == 12
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=300).run()
    assert not app.exception, [e.value for e in app.exception]
    visited = []
    for page, sections in PAGES.items():
        for section in sections:
            app.radio(key='navigation').set_value(page).run()
            if len(sections) > 1:
                app.radio(key='section_' + page).set_value(section).run()
            assert not app.exception, (page, section, [e.value for e in app.exception])
            assert not app.error, (page, section, [e.value for e in app.error])
            visited.append(section)
    assert len(visited) == 12
