import pytest
from streamlit.testing.v1 import AppTest

from smartbpm import ui_components as ui
from smartbpm.business_view import GLOSSARY


@pytest.mark.parametrize("kind, label", [
    ("fact", "📊 Fact from data"),
    ("prediction", "🔮 Prediction"),
    ("documentation", "📘 Official documentation"),
    ("ai", "🤖 AI suggestion"),
    ("decision", "✅ Human decision"),
    ("whatif", "🧪 What-if estimate"),
])
def test_evidence_label(kind, label):
    assert ui.evidence_label(kind) == label


def test_evidence_label_rejects_unknown_kind():
    with pytest.raises(ValueError):
        ui.evidence_label("rumour")


def test_filter_banner_text():
    assert ui.filter_banner_text(10_500, 10_500) == "Showing all 10,500 declarations"
    assert ui.filter_banner_text(1_234, 10_500) == "Filtered: 1,234 of 10,500 declarations"
    assert ui.filter_banner_text(0, 10_500) == "Filtered: 0 of 10,500 declarations"
    for bad in [(-1, 10), (11, 10)]:
        with pytest.raises(ValueError):
            ui.filter_banner_text(*bad)


def test_glossary_help():
    assert ui.glossary_help("p95") == GLOSSARY["p95"]
    assert ui.glossary_help("  Elapsed Time ") == GLOSSARY["elapsed time"]
    with pytest.raises(KeyError):
        ui.glossary_help("not a term")


def _demo_page():
    from smartbpm import ui_components as ui

    ui.page_header("Why are some declarations slow?", "Based on recorded steps only.")
    ui.filter_banner(1234, 10500)
    ui.kpi_row([("Declarations", "10,500", ui.glossary_help("case")),
                ("Typical time", "11 days", None)])
    for kind in ui.EVIDENCE_KINDS:
        ui.evidence_badge(kind)
    ui.what_this_means("Most declarations finish within two weeks.")
    ui.caveat("Times include nights and weekends.")
    with ui.analyst_section():
        import streamlit as st
        st.write("technical detail")


def test_components_render_in_app():
    at = AppTest.from_function(_demo_page).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.title[0].value == "Why are some declarations slow?"
    assert at.caption[0].value == "Based on recorded steps only."
    assert at.caption[1].value == "Filtered: 1,234 of 10,500 declarations"
    assert [m.label for m in at.metric] == ["Declarations", "Typical time"]
    assert at.metric[0].help == GLOSSARY["case"]
    markdown = " ".join(m.value for m in at.markdown)
    for label, _ in ui.EVIDENCE_KINDS.values():
        assert label in markdown
    assert "What this means:** Most declarations" in markdown
    assert at.info[0].value == "Times include nights and weekends."
    assert at.expander[0].label == ui.ANALYST_EXPANDER_LABEL
    assert at.expander[0].markdown[0].value == "technical detail"
