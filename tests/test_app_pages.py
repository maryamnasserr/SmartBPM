"""Smoke test: all 8 sections of the 6 sidebar pages in app.py render without an exception.

Process Discovery and Performance & Machine Learning are one page each since the
plain-language rework; their former sections live in the analyst section and are
rendered on every run.

Navigation only (sidebar radios); no buttons are clicked, so no model, simulation or
provider request is executed. GROQ_API_KEY is removed for the run.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PAGES = {
    'Overview': ['Overview'],
    'Process Discovery': ['Process Discovery'],
    'Performance & Machine Learning': ['Performance & Machine Learning'],
    'Two-stage AI recommendations': ['Two-stage AI recommendations'],
    'AI Recommendations': ['AI Recommendations'],
    'Simulation & Comparison': ['Current vs AI-recommended', 'Scenario Comparison', 'Process Simulation'],
}


@pytest.mark.integration
def test_all_8_sections_render_without_exception(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    assert sum(len(sections) for sections in PAGES.values()) == 8
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=300).run()
    assert not app.exception, [e.value for e in app.exception]
    visited = []
    for page, sections in PAGES.items():
        for section in sections:
            app.radio(key='navigation').set_value(page).run()
            if len(sections) > 1:
                app.radio(key='section_' + page).set_value(section).run()
            if page == 'Performance & Machine Learning':  # analyst views load only when switched on
                app.toggle(key='perf_ml_technical').set_value(True).run()
            assert not app.exception, (page, section, [e.value for e in app.exception])
            assert not app.error, (page, section, [e.value for e in app.error])
            visited.append(section)
    assert len(visited) == 8


@pytest.mark.integration
def test_high_delay_transitions_section_renders_and_responds(monkeypatch):
    from datetime import date
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=300).run()
    app.radio(key='navigation').set_value('Process Discovery').run()
    assert not app.exception and not app.error
    assert 'High-delay transitions' in [tab.label for tab in app.tabs]
    assert any(m.value == '#### High-delay transitions' for m in app.markdown)
    assert any(i.value.startswith('Scope: full dataset (10,500 declarations)') for i in app.info)
    assert any('not active work time' in c.value and 'not why' in c.value for c in app.caption)
    assert not any('bottleneck detection' in m.value.lower() for m in app.markdown)
    table = next(d.value for d in app.dataframe if 'Total delay (hours)' in d.value.columns)
    assert len(table) == 10 and table['Rank'].tolist() == list(range(1, 11))
    assert {'Median gap (hours)', 'P95 gap (hours)', 'Share of all waiting (%)'} <= set(table.columns)
    assert table['Total delay (hours)'].is_monotonic_decreasing
    # 22 of the 39 full-log transitions have at least 30 occurrences.
    assert any(c.value.startswith('17 of 39 transitions hidden (fewer than 30 occurrences).') and 'rejection loops' in c.value
               for c in app.caption)
    assert any(b.label == 'Export high-delay transitions (CSV)' for b in app.get('download_button'))
    app.number_input(key='delay_min_frequency').set_value(1).run()
    assert any(c.value.startswith('0 of 39 transitions hidden (fewer than 1 occurrences).') for c in app.caption)
    app.number_input(key='delay_min_frequency').set_value(30).run()
    app.number_input(key='delay_top_n').set_value(5).run()
    app.radio(key='delay_rank_by').set_value('P95 gap').run()
    assert not app.exception
    table = next(d.value for d in app.dataframe if 'Total delay (hours)' in d.value.columns)
    assert len(table) == 5 and table['P95 gap (hours)'].is_monotonic_decreasing
    # Case start dates span 2017-01-09..2018-12-29 (the input rejects dates outside that range).
    app.sidebar.date_input[0].set_value((date(2018, 1, 1), date(2018, 6, 30))).run()
    assert not app.exception and next(m.value for m in app.metric if m.label == 'Matching declarations') != '10,500'
    assert any(i.value.startswith('Scope: current filter (') for i in app.info)
