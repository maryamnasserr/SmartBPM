"""Overview page: helper known answers and an AppTest of the rendered page."""
import json
from pathlib import Path

import pandas as pd
import pytest

from smartbpm import ui_components as ui
from smartbpm import ui_overview as ov
from smartbpm.business_view import STAGES
from smartbpm.dashboard import C, prepare_dashboard
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS as THR

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/domestic_declarations_cleaned.parquet"

S, AA, F = "Declaration SUBMITTED by EMPLOYEE", "Declaration APPROVED by ADMINISTRATION", "Declaration FINAL_APPROVED by SUPERVISOR"
RA, RP, PH = "Declaration REJECTED by ADMINISTRATION", "Request Payment", "Payment Handled"


def log(cases):
    """cases: id -> (activities, span_days)."""
    rows, order = [], 0
    for case, (acts, span) in cases.items():
        start = pd.Timestamp("2020-03-01", tz="UTC")
        step = pd.Timedelta(days=span / max(1, len(acts) - 1))
        for i, activity in enumerate(acts):
            rows.append({C.case: case, C.activity: activity, C.resource: "STAFF MEMBER",
                         C.timestamp: start + i * step, "_source_order": order})
            order += 1
    return pd.DataFrame(rows)


SMALL = log({
    "a": ([S, AA, F, RP, PH], 2.0),
    "b": ([S, AA, F, RP, PH], 10.0),
    "c": ([S, RA, S, AA, F, RP, PH], 20.0),  # repeated step, slow
    "d": ([S, RA], 40.0),                    # never paid, slow
})


def test_overview_numbers_known_answer():
    _, tables = prepare_dashboard(SMALL)
    n = ov.overview_numbers(SMALL, tables["case_summary"])
    assert n["n"] == 4
    assert n["median_days"] == pytest.approx(15.0)
    assert n["slow_share"] == pytest.approx(.5)
    assert n["repeated_share"] == pytest.approx(.25)
    assert (n["never_paid"], n["never_paid_share"]) == (1, .25)
    assert n["within"] == pytest.approx({7: .25, 14: .5, 30: .75})


def test_overview_numbers_empty():
    n = ov.overview_numbers(SMALL.iloc[:0], pd.DataFrame(columns=["elapsed_days", "repeated_activity_types"]))
    assert n["n"] == 0 and n["median_days"] is None
    assert [v for _, v, _ in ov.overview_kpis(n)] == ["0", "—", "—", "—", "0"]
    assert ov.overview_message(n) == "No declarations match the current filters."


def test_stage_reach_counts_each_case_once_per_stage():
    reach = ov.stage_reach(SMALL)
    assert reach.stage.tolist() == list(STAGES)
    assert dict(zip(reach.stage, reach.declarations)) == {
        "Submitted": 4, "First checks": 3, "Final approval": 3, "Sent back": 2, "Payment": 3}
    assert reach.share.tolist() == [1, .75, .75, .5, .75]
    with pytest.raises(ValueError, match="DIRECTOR"):
        ov.stage_reach(log({"x": ([S, "Declaration APPROVED by DIRECTOR"], 1.0)}))


def test_message_uses_only_computed_numbers():
    _, tables = prepare_dashboard(SMALL)
    msg = ov.overview_message(ov.overview_numbers(SMALL, tables["case_summary"]))
    assert msg == (f"Half of these 4 declarations took 15.0 days or less from first to last recorded step, "
                   f"and 50% were finished within 14 days. Still, 50% took longer than {THR:.1f} days (slow) "
                   f"and 25% took more than 30 days. 25% repeated at least one step, and 1 (25%) have no recorded payment.")


def test_share_text_never_rounds_to_misleading_extremes():
    assert [ov.share_text(x) for x in (None, 0, .004, .294, .996, 1)] == ["—", "0%", "<1%", "29%", ">99%", "100%"]


def test_histogram_has_day_markers():
    fig = ov.duration_histogram(pd.Series([1., 8., 20.]), {7: 1 / 3, 14: 2 / 3, 30: 1.})
    assert [shape.x0 for shape in fig.layout.shapes] == [7, 14, 30]
    assert [a.text for a in fig.layout.annotations] == ["7 days · 33% done", "14 days · 67% done", "30 days · 100% done"]


def _expected_real():
    raw = pd.read_parquet(DATA)
    g = raw.groupby(C.case)
    days = (g[C.timestamp].max() - g[C.timestamp].min()).dt.total_seconds() / 86400
    repeated = g[C.activity].agg(lambda s: s.duplicated().any())
    paid = g[C.activity].agg(lambda s: PH in set(s))
    return days, repeated, paid


@pytest.mark.integration
def test_overview_page_renders_main_view_and_analyst_section(monkeypatch):
    from streamlit.testing.v1 import AppTest
    if not DATA.exists():
        pytest.skip("Processed local dataset unavailable")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not app.exception, [e.value for e in app.exception]
    assert not app.error
    days, repeated, paid = _expected_real()

    # 1. Header + filter banner: the business question is the only page title.
    assert [t.value for t in app.title] == [ov.PAGE_QUESTION]
    assert any(c.value == "Showing all 10,500 declarations" for c in app.caption)

    # 2. KPI row first, every value recomputed here from the raw parquet.
    kpis = app.metric[:5]
    assert [m.label for m in kpis] == ["Declarations", "Typical duration", f"Slow (> {THR:.1f} days)",
                                       "Repeated a step", "Never paid"]
    assert [m.value for m in kpis] == [
        f"{len(days):,}", f"{days.median():.1f} days", f"{days.gt(THR).mean():.0%}",
        f"{repeated.mean():.0%}", f"{(~paid).sum():,}"]
    markdown = " ".join(m.value for m in app.markdown)
    assert ui.evidence_label("fact") in markdown

    # 3. Stage strip: five stages in order.
    stages = app.metric[5:10]
    assert [m.label for m in stages] == [f"{i} · {s}" for i, s in enumerate(STAGES, 1)]
    assert stages[0].value == "10,500"

    # 4. Histogram with 7/14/30-day markers (plus the two analyst charts).
    charts = app.get("plotly_chart")
    assert len(charts) == 3
    spec = json.loads(charts[0].proto.spec)
    assert [s["x0"] for s in spec["layout"]["shapes"]] == [7, 14, 30]

    # 5. What this means: generated from the same numbers.
    assert f"Half of these 10,500 declarations took {days.median():.1f} days or less" in markdown
    assert f"{(~paid).sum():,} ({(~paid).mean():.0%}) have no recorded payment" in markdown

    # 6. How to use: the five sidebar pages as numbered steps.
    assert [p for p, _ in ov.PAGE_GUIDE] == app.sidebar.radio[0].options
    for i, (page, _) in enumerate(ov.PAGE_GUIDE, 1):
        assert f"**{i}. {page}**" in markdown

    # 7. Visible caveat about waiting time.
    assert any("include waiting" in i.value for i in app.info)

    # Analyst section holds the previous page content.
    analyst = next(e for e in app.expander if e.label == ui.ANALYST_EXPANDER_LABEL)
    inner = " ".join(x.value for x in [*analyst.markdown, *analyst.caption, *analyst.subheader])
    for text in ("PROCESS INTELLIGENCE", "FULL DATASET", "ACTIVE FILTERS", "Matching declarations",
                 "What is this data?", "Your journey", "Time across the observed process",
                 "Calculation definitions & limitations", "Source: BPI Challenge 2020"):
        assert text in inner, text
    assert [m.label for m in analyst.metric] == ["Matching declarations", "Recorded events", "Activity types", "Median elapsed days"]
    assert len(analyst.dataframe) == 1


@pytest.mark.integration
def test_overview_follows_filters_and_handles_empty_cohort(monkeypatch):
    from streamlit.testing.v1 import AppTest
    if not DATA.exists():
        pytest.skip("Processed local dataset unavailable")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    app.sidebar.multiselect[1].set_value(["SYSTEM"]).run()
    assert not app.exception
    n = int(app.metric[0].value.replace(",", ""))
    assert 0 < n < 10_500
    assert any(c.value == f"Filtered: {n:,} of 10,500 declarations" for c in app.caption)
    assert any(f"Half of these {n:,} declaration" in m.value for m in app.markdown)
    app.sidebar.multiselect[1].set_value([]).run()
    assert not app.exception
    assert app.metric[0].value == "0"
    assert any(c.value == "Filtered: 0 of 10,500 declarations" for c in app.caption)
    assert any("No cases match" in i.value for i in app.info)
    assert not app.get("plotly_chart")
