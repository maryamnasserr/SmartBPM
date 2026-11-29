"""Plain-language caveats and restored traceability details on every page's main view.

Unit tests for the shared texts and helpers, plus one AppTest pass over the real app (integration):
navigation and view switches only, no AI provider request, no review saved.
"""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from smartbpm import ui_components as ui
from smartbpm.ui_recommendations import executable_text

ROOT = Path(__file__).resolve().parents[1]
RULE_PREFIX = '📘 Official process rule “Rejection and resubmission”'


def test_resubmission_rule_is_the_official_passage_verbatim():
    records = [json.loads(line) for line in
               (ROOT / 'data/rag_knowledge/knowledge_records.jsonl').read_text(encoding='utf-8').splitlines() if line]
    passage = next(r for r in records if r['passage_id'] == ui.RESUBMISSION_RULE_ID)
    assert passage['text'] == ui.RESUBMISSION_RULE_TEXT
    assert passage['title'] == ui.RESUBMISSION_RULE_TITLE


def _helpers_page():
    from smartbpm import ui_components as ui
    ui.kpi_row([('Declarations', '10,500', None), ('Repeated a step', '10%', None)],
               captions={'Repeated a step': ui.REPEAT_SHORT_NOTE})
    ui.scope_note('the saved model.')
    ui.resubmission_rule()


def test_card_caption_scope_note_and_rule_render():
    at = AppTest.from_function(_helpers_page).run()
    assert not at.exception
    captions = [c.value for c in at.caption]
    assert ui.REPEAT_SHORT_NOTE in captions
    assert "Sidebar filters don't apply to this page. It uses the saved model." in captions
    assert any(c.startswith(RULE_PREFIX) and ui.RESUBMISSION_RULE_TEXT in c for c in captions)


def test_executable_text_always_states_no_causal_benefit():
    assert executable_text({'intervention_type': 'repeat_probability_adjustment'}).endswith(
        '**No causal duration benefit is estimated.**')
    unknown = executable_text({'intervention_type': 'not-a-type'})
    assert 'cannot be run' in unknown and 'No causal duration benefit is estimated' in unknown


def _main_and_analyst(app):
    """Texts outside / inside the 'For analysts – technical details' expander."""
    main, analyst = [], []

    def walk(node, inside):
        if type(node).__name__ == 'Expander' and getattr(node, 'label', '') == ui.ANALYST_EXPANDER_LABEL:
            inside = True
        values = []
        for attr in ('value', 'body', 'label'):  # markdown exposes the same text as value and body
            try:
                value = getattr(node, attr)
            except Exception:
                continue
            if isinstance(value, str) and value not in values:
                values.append(value)
        (analyst if inside else main).extend(values)
        children = getattr(node, 'children', None)
        if isinstance(children, dict):
            for child in children.values():
                walk(child, inside)
    walk(app.main, False)
    return main, analyst


def contains(texts, needle):
    return any(needle in t for t in texts)


@pytest.mark.integration
def test_caveats_and_traceability_in_main_views(monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=300).run()
    assert not app.exception
    main, _ = _main_and_analyst(app)  # Overview
    assert contains(main, ui.REPEAT_SHORT_NOTE) and contains(main, ui.NO_BOTTLENECK_NOTE)

    app.radio(key='navigation').set_value('Performance & Machine Learning').run()
    main, _ = _main_and_analyst(app)
    assert contains(main, "Sidebar filters don't apply to this page.") and contains(main, ui.WAITING_NOTE)

    app.radio(key='navigation').set_value('AI Recommendations').run()
    assert not app.exception
    main, analyst = _main_and_analyst(app)
    assert contains(main, "Sidebar filters don't apply to this page.")
    from smartbpm.ui_recommendations import repository_for
    records = [r for r in repository_for(ROOT).recommendations() if not r['generation']['metadata']['mock']]
    if records:
        details = [e for e in app.expander if e.label == 'Evidence and simulation details']
        assert len(details) == len(records)
        executable = [t for t in main if t.startswith('**Executable as:**')]
        assert len(executable) == len(records) and all('No causal duration benefit is estimated' in t
                                                       for t in executable)
        for record in records:  # every cited evidence ID is shown again
            for evidence in record['evidence_provenance']:
                assert contains(main, evidence['evidence_id'] + ' · ' + evidence['kind'])
        assert contains(main, 'Abstention review flag: not applicable')
        assert contains(main, 'Proposed simulation input — not an evaluated benefit')
        repetition_without_rule = [r for r in records if any(e['kind'] == 'repetition' for e in r['evidence_provenance'])
                                   and r['generation']['metadata'].get('rag') is None]
        if repetition_without_rule:  # e.g. the legacy suggestion generated without official documents
            assert contains(main, RULE_PREFIX)

    app.radio(key='navigation').set_value('Simulation & Comparison').run()
    main, _ = _main_and_analyst(app)  # landing section: current vs AI-recommended process
    assert contains(main, "Sidebar filters don't apply to this page.") and contains(main, 'not a random simulation')
    app.radio(key='section_Simulation & Comparison').set_value('Scenario Comparison').run()
    main, _ = _main_and_analyst(app)
    assert contains(main, "Sidebar filters don't apply to this page.")
    app.radio(key='scenario_view').set_value('What-if analysis (analyst runs)').run()
    main, _ = _main_and_analyst(app)
    assert contains(main, ui.evidence_label('whatif')) and contains(main, 'not a forecast or proven saving')

    app.radio(key='section_Simulation & Comparison').set_value('Process Simulation').run()
    assert not app.exception
    main, _ = _main_and_analyst(app)
    assert contains(main, ui.evidence_label('whatif')) and contains(main, ui.WHAT_IF_NOTE)
    assert contains(main, "Sidebar filters don't apply to this page.")
    assert contains(main, 'Partly passed: 9 of 15 / 8 of 15')
