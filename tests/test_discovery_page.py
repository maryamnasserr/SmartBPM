"""Process Discovery page: helper known answers and an AppTest of the rendered page."""
import json
from pathlib import Path

import pandas as pd
import pytest

from smartbpm import ui_components as ui
from smartbpm import ui_discovery as dv
from smartbpm.business_view import STAGES
from smartbpm.dashboard import C
from smartbpm.ui_case import case_history

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/domestic_declarations_cleaned.parquet"

S, AA, AB, F = ("Declaration SUBMITTED by EMPLOYEE", "Declaration APPROVED by ADMINISTRATION",
                "Declaration APPROVED by BUDGET OWNER", "Declaration FINAL_APPROVED by SUPERVISOR")
RA, RP, PH = "Declaration REJECTED by ADMINISTRATION", "Request Payment", "Payment Handled"


def log(cases):
    """cases: id -> (activities, span_days); steps are evenly spaced."""
    rows, order = [], 0
    for case, (acts, span) in cases.items():
        start = pd.Timestamp("2020-03-01 08:00", tz="UTC")
        step = pd.Timedelta(days=span / max(1, len(acts) - 1))
        for i, activity in enumerate(acts):
            rows.append({C.case: case, C.activity: activity, C.resource: "STAFF MEMBER",
                         C.timestamp: start + i * step, "_source_order": order})
            order += 1
    return pd.DataFrame(rows)


SMALL = log({
    "a": ([S, AA, F, RP, PH], 2.0),          # 12 h between steps
    "b": ([S, AA, F, RP, PH], 10.0),         # 60 h
    "c": ([S, RA, S, AA, F, RP, PH], 20.0),  # 80 h; sent back and resubmitted
    "d": ([S, RA], 40.0),                    # 960 h; never paid
})


def test_stage_transitions_known_answer():
    moves = dv.stage_transitions(SMALL)
    assert list(zip(moves.source, moves.target, moves.declarations, moves.occurrences)) == [
        ("Submitted", "First checks", 3, 3), ("First checks", "Final approval", 3, 3),
        ("Final approval", "Payment", 3, 3), ("Submitted", "Sent back", 2, 2), ("Sent back", "Submitted", 1, 1)]
    by_route = moves.set_index(["source", "target"])
    assert by_route.loc[("Submitted", "First checks"), "median_hours"] == pytest.approx(60)
    assert by_route.loc[("Submitted", "Sent back"), "median_hours"] == pytest.approx(520)
    assert by_route.loc[("Submitted", "Sent back"), "p95_hours"] == pytest.approx(80 + .95 * 880)
    assert moves.sent_back.tolist() == [False, False, False, True, True]


def test_stage_transitions_merge_steps_within_a_stage():
    moves = dv.stage_transitions(log({"x": ([S, AA, AB, F], 3.0)}))
    assert list(zip(moves.source, moves.target)) == [("Submitted", "First checks"), ("First checks", "Final approval")]
    # Gap runs from the LAST First-checks step to the first Final-approval step: one 24 h step.
    assert moves.median_hours.tolist() == pytest.approx([24, 24])
    assert dv.stage_transitions(SMALL.iloc[:0]).empty


def test_duration_text_and_gap_table():
    assert [dv.duration_text(h) for h in (None, .001, .5, 5, 72)] == ["—", "< 1 min", "30 min", "5.0 hours", "3.0 days"]
    table = dv.stage_gap_table(dv.stage_transitions(SMALL))
    assert table.columns.tolist() == ["From", "To", "Declarations", "Typical time", "Slowest 5% take longer than"]
    assert table.Declarations.is_monotonic_decreasing
    # Gaps 12, 60, 80 h: median 60 h; p95 = 60 + .9 * 20 = 78 h = 3.25 days, shown as "3.2 days".
    assert table.iloc[0].tolist() == ["Submitted", "First checks", 3, "2.5 days", "3.2 days"]


def test_path_group_overview_known_answer():
    main, rare = dv.path_group_overview(SMALL)
    assert main.path_group.tolist() == list(dv.MAIN_PATH_GROUPS) and len(main) == 5
    counts = dict(zip(main.path_group, main.declarations))
    assert counts == {"Standard path": 2, "Standard path with extra approval": 0, "Different approval route": 0,
                      "Sent back and resubmitted": 0, "Stopped without payment": 1}
    medians = dict(zip(main.path_group, main.median_days))
    assert medians["Standard path"] == pytest.approx(6) and medians["Stopped without payment"] == pytest.approx(40)
    assert pd.isna(medians["Different approval route"])
    assert rare.iloc[0].tolist() == ["Rare path (<10 cases)", 1, pytest.approx(20)]
    fig = dv.path_group_chart(main)
    # Two side-by-side panels, each with its own x scale (no dual axis on one plot).
    assert [(t.xaxis, t.yaxis) for t in fig.data] == [("x", "y"), ("x2", "y2")]


def test_activity_case_vs_event_counts():
    table = dv.activity_case_event_counts(SMALL).set_index("activity")
    assert (table.loc[S, "events"], table.loc[S, "declarations"]) == (5, 4)
    assert table.loc[S, "events_per_declaration"] == pytest.approx(1.25)
    assert table.loc[RA, "label"] == "Rejected by administration" and table.loc[RA, "stage"] == "Sent back"


def test_case_story_groups_by_day_and_counts_quiet_days():
    story = dv.case_story(case_history(SMALL, "d"))  # submitted day 1, rejected 40 days later
    assert [(e["day"], e["quiet_days_before"]) for e in story] == [(1, 0), (41, 39)]
    assert story[0]["steps"] == [{"time": "08:00", "label": "Submitted by employee", "resource": "Staff Member"}]
    same_day = dv.case_story(case_history(SMALL, "a"))  # 12 h steps over 2 days
    assert [len(e["steps"]) for e in same_day] == [2, 2, 1]
    assert dv.case_story(case_history(SMALL, "missing")) == []


def test_stage_map_option_widths_and_sent_back_colour():
    from smartbpm.ui_overview import stage_reach
    option = dv.stage_map_option(dv.stage_transitions(SMALL), stage_reach(SMALL))
    series = option["series"][0]
    assert [n["id"] for n in series["data"]] == list(STAGES)
    links = {(l["source"], l["target"]): l for l in series["links"]}
    assert links[("Submitted", "First checks")]["lineStyle"]["width"] == pytest.approx(12)
    assert links[("Sent back", "Submitted")]["lineStyle"]["width"] == pytest.approx(1 + 11 / 3)
    assert {l["lineStyle"]["color"] for k, l in links.items() if "Sent back" in k} == {dv.SENT_BACK_COLOR}
    assert {l["lineStyle"]["color"] for k, l in links.items() if "Sent back" not in k} == {dv.FORWARD_COLOR}
    assert all(l["lineStyle"]["type"] == "dashed" for k, l in links.items() if "Sent back" in k)


@pytest.mark.integration
def test_discovery_page_main_view_toggle_and_analyst_section(monkeypatch):
    from streamlit.testing.v1 import AppTest
    if not DATA.exists():
        pytest.skip("Processed local dataset unavailable")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=300).run()
    app.radio(key="navigation").set_value("Process Discovery").run()
    assert not app.exception, [e.value for e in app.exception]
    assert not app.error

    # 1. Header + filter banner.
    assert [t.value for t in app.title] == [dv.PAGE_QUESTION]
    assert any(c.value == "Showing all 10,500 declarations" for c in app.caption)
    markdown = [m.value for m in app.markdown]
    headings = ["#### The process at a glance", "#### Which paths do declarations take?",
                "#### Where time passes", "#### The story of one declaration"]
    assert [markdown.index(h) for h in headings] == sorted(markdown.index(h) for h in headings)
    text = " ".join(markdown)
    assert ui.evidence_label("fact") in text and ui.evidence_label("documentation") in text

    # 2. Five-stage map by default; the toggle shows the 17-step map.
    stage_map = json.loads(app.get("echarts_chart")[0].proto.spec)["series"][0]
    assert stage_map["id"] == "stage-process" and [n["id"] for n in stage_map["data"]] == list(STAGES)
    assert any(l["lineStyle"]["color"] == dv.SENT_BACK_COLOR for l in stage_map["links"])
    assert app.toggle(key="discovery_all_steps").label == "Show all 17 steps"

    # 3. Path groups chart.
    assert "discovery_path_groups" in {c.key for c in app.get("plotly_chart")}

    # 4. Where time passes + caveat.
    gaps = next(d.value for d in app.dataframe if "Typical time" in d.value.columns)
    assert gaps.iloc[0].tolist()[:3] == ["Final approval", "Payment", 10045]
    assert any(i.value == dv.STAGE_GAP_CAVEAT for i in app.info)

    # 5. Story of one declaration, day by day.
    app.text_input(key="case_search").set_value("declaration 108210").run()
    assert next(m.value for m in app.metric if m.label == "Steps recorded") == "18"
    assert any(m.value.startswith("**Day 1 · ") for m in app.markdown)
    assert any("with nothing recorded" in c.value for c in app.caption)

    # 6. Resubmission caveat.
    assert any(i.value == dv.RESUBMISSION_CAVEAT for i in app.info)

    # Analyst section: DFG, variants, endpoints, resources, activity case-vs-event counts, case details.
    analyst = next(e for e in app.expander if e.label == ui.ANALYST_EXPANDER_LABEL)
    inner = " ".join(x.value for x in [*analyst.markdown, *analyst.caption, *analyst.subheader])
    for item in ("Detailed process map (17 activities)", "Process Intelligence Workspace", "Most common variants",
                 "Starting activities", "Ending activities", "Resource frequency",
                 "Declarations vs recorded events per activity", "What happened to this declaration?",
                 "Calculation definitions & limitations"):
        assert item in inner, item
    frames = [d.value for d in analyst.dataframe]
    assert any({"events", "declarations", "events_per_declaration"} <= set(f.columns) for f in frames)
    assert any("sequence" in f.columns and len(f) == 99 for f in frames)

    app.toggle(key="discovery_all_steps").set_value(True).run()
    assert not app.exception
    detail = json.loads(app.get("echarts_chart")[0].proto.spec)["series"][0]
    assert len(detail["data"]) == 17 and len(detail["links"]) == 39


@pytest.mark.integration
def test_discovery_page_follows_filters_and_handles_empty_cohort(monkeypatch):
    from streamlit.testing.v1 import AppTest
    if not DATA.exists():
        pytest.skip("Processed local dataset unavailable")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=300).run()
    app.radio(key="navigation").set_value("Process Discovery").run()
    app.sidebar.multiselect[1].set_value(["SYSTEM"]).run()
    assert not app.exception
    n = int(next(m.value for m in app.metric if m.label == "Matching declarations").replace(",", ""))
    assert 0 < n < 10_500
    assert any(c.value == f"Filtered: {n:,} of 10,500 declarations" for c in app.caption)
    app.sidebar.multiselect[1].set_value([]).run()
    assert not app.exception
    assert any(c.value == "Filtered: 0 of 10,500 declarations" for c in app.caption)
    assert any("No cases match" in i.value for i in app.info)
    assert not app.get("plotly_chart") and not app.get("echarts_chart")
