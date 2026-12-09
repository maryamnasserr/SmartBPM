"""Overview page: a plain-language summary of how declarations are handled.

Numbers come from the selected cohort only; nothing here is hard-coded. The
definitions reuse ``business_view`` (stage map, payment step, slow threshold) so
the Overview agrees with the rest of the business layer. Pure helpers
(``overview_numbers``, ``stage_reach``, ``overview_message``) are testable
without a running app.
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.business_view import ACTIVITY_LABELS, ACTIVITY_STAGE, PAYMENT_HANDLED, STAGES, check_labels
from smartbpm.dashboard import C
from smartbpm.dashboard_charts import TEAL
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS

PAGE_QUESTION = "How are travel declarations handled?"
DAY_MARKERS = (7, 14, 30)
MARKER_COLOR = "#6b7280"  # neutral gray: reference lines, not data

# (sidebar page name in app.py, the question that page answers)
PAGE_GUIDE = (
    ("Overview", "How are declarations handled overall?"),
    ("Process Discovery", "Which steps and paths do declarations actually follow?"),
    ("Performance & Machine Learning", "Which declarations are slow, and can we spot them early?"),
    ("Two-stage AI recommendations", "What could improve the process, and would it really help?"),
    ("AI Recommendations", "Earlier engine: changes from a fixed list (kept for comparison)."),
    ("Simulation & Comparison", "What might a change achieve before we try it?"),
)


def overview_numbers(events: pd.DataFrame, case_table: pd.DataFrame) -> dict:
    """Headline numbers for one cohort.

    ``case_table`` is ``prepare_dashboard``'s ``case_summary`` (one row per case with
    ``elapsed_days`` and ``repeated_activity_types``). Durations are elapsed days:
    last minus first recorded timestamp. "Slow" is strictly above
    ``LONG_RUNNING_THRESHOLD_DAYS`` (as ``business_view.case_summary.is_slow``).
    "Never paid" means no "Payment Handled" step anywhere in the case.
    """
    n = int(len(case_table))
    if n == 0:
        return {"n": 0, "median_days": None, "slow_share": None, "repeated_share": None,
                "never_paid": 0, "never_paid_share": None, "within": {d: None for d in DAY_MARKERS}}
    days = case_table["elapsed_days"].astype(float)
    paid_cases = events.loc[events[C.activity].eq(PAYMENT_HANDLED), C.case].nunique()
    never_paid = n - int(paid_cases)
    return {
        "n": n,
        "median_days": float(days.median()),
        "slow_share": float(days.gt(LONG_RUNNING_THRESHOLD_DAYS).mean()),
        "repeated_share": float(case_table["repeated_activity_types"].gt(0).mean()),
        "never_paid": never_paid,
        "never_paid_share": never_paid / n,
        "within": {d: float(days.le(d).mean()) for d in DAY_MARKERS},
    }


def stage_reach(events: pd.DataFrame) -> pd.DataFrame:
    """Declarations with at least one recorded step in each stage, in ``STAGES`` order."""
    n = events[C.case].nunique()
    if n:
        check_labels(events[C.activity].unique())
    stages = events[C.activity].map(ACTIVITY_STAGE)
    reached = events.assign(_stage=stages).groupby("_stage")[C.case].nunique()
    counts = [int(reached.get(stage, 0)) for stage in STAGES]
    return pd.DataFrame({"stage": list(STAGES), "declarations": counts,
                         "share": [c / n if n else 0.0 for c in counts]})


def stage_help(stage: str) -> str:
    steps = [ACTIVITY_LABELS[a] for a, s in ACTIVITY_STAGE.items() if s == stage]
    return "Counted when any of these steps is recorded: " + "; ".join(steps) + "."


def share_text(share: float | None) -> str:
    """Readable percentage that never rounds a small non-zero share to 0% or a near-total share to 100%."""
    if share is None:
        return "—"
    if 0 < share < .01:
        return "<1%"
    if .99 < share < 1:
        return ">99%"
    return f"{share:.0%}"


def overview_kpis(numbers: dict) -> list[tuple[str, str, str]]:
    median = numbers["median_days"]
    return [
        ("Declarations", f"{numbers['n']:,}", ui.glossary_help("case")),
        ("Typical duration", "—" if median is None else f"{median:.1f} days",
         "Median: half of the declarations took this long or less. " + ui.glossary_help("elapsed time")),
        (f"Slow (> {LONG_RUNNING_THRESHOLD_DAYS:.1f} days)", share_text(numbers["slow_share"]),
         ui.glossary_help("long-running / slow")),
        ("Repeated a step", share_text(numbers["repeated_share"]), ui.glossary_help("repetition")),
        ("Never paid", f"{numbers['never_paid']:,}",
         "Declarations with no 'Payment made' step recorded. This can mean rejected, withdrawn "
         "or still open when the log ended; the log does not say which."),
    ]


def overview_message(numbers: dict) -> str:
    """Interpretation sentence built only from the computed numbers."""
    n = numbers["n"]
    if not n:
        return "No declarations match the current filters."
    noun = "declaration" if n == 1 else "declarations"
    within = numbers["within"]
    return (
        f"Half of these {n:,} {noun} took {numbers['median_days']:.1f} days or less from first to last "
        f"recorded step, and {share_text(within[14])} were finished within 14 days. "
        f"Still, {share_text(numbers['slow_share'])} took longer than {LONG_RUNNING_THRESHOLD_DAYS:.1f} days "
        f"(slow) and {share_text(1 - within[30])} took more than 30 days. "
        f"{share_text(numbers['repeated_share'])} repeated at least one step, and "
        f"{numbers['never_paid']:,} ({share_text(numbers['never_paid_share'])}) have no recorded payment."
    )


def duration_histogram(days: pd.Series, within: dict) -> go.Figure:
    """One-day bins of elapsed days with dotted reference lines at 7/14/30 days."""
    fig = go.Figure(go.Histogram(
        x=days, xbins=dict(start=0, size=1), marker_color=TEAL,
        hovertemplate="%{x} days<br>%{y:,} declarations<extra></extra>"))
    for day in DAY_MARKERS:
        fig.add_vline(x=day, line_dash="dot", line_width=2, line_color=MARKER_COLOR,
                      annotation_text=f"{day} days · {share_text(within[day])} done",
                      annotation_position="top right", annotation_font_color=MARKER_COLOR)
    upper = max(35.0, float(days.quantile(.99)) + 1) if len(days) else 35.0
    fig.update_layout(bargap=.06, xaxis_title="Days from first to last recorded step",
                      yaxis_title="Declarations", showlegend=False, margin=dict(t=40))
    fig.update_xaxes(range=[0, upper])
    return fig


def how_to_use() -> None:
    st.markdown("#### How to use SmartBPM")
    for column, (number, (page, question)) in zip(st.columns(len(PAGE_GUIDE)), enumerate(PAGE_GUIDE, 1)):
        with column.container(border=True):
            st.markdown(f"**{number}. {page}**")
            st.caption(question)


def render_overview(events: pd.DataFrame, tables: dict, full_total: int) -> bool:
    """Main (non-technical) Overview. Returns False when the cohort is empty."""
    case_table = tables.get("case_summary", pd.DataFrame(columns=["elapsed_days", "repeated_activity_types"]))
    numbers = overview_numbers(events, case_table)
    ui.page_header(PAGE_QUESTION, "Recorded histories of domestic travel declarations, from submission to payment.")
    ui.filter_banner(numbers["n"], full_total)
    ui.evidence_badge("fact")
    ui.kpi_row(overview_kpis(numbers), captions={"Repeated a step": ui.REPEAT_SHORT_NOTE})
    if not numbers["n"]:
        st.info("No cases match these filters. Broaden the selections or use Reset filters.")
        return False

    st.markdown("#### How far do declarations get?")
    reach = stage_reach(events)
    for column, (number, row) in zip(st.columns(len(reach)), enumerate(reach.itertuples(), 1)):
        column.metric(f"{number} · {row.stage}", f"{row.declarations:,}", help=stage_help(row.stage), border=True)
        column.caption(f"{share_text(row.share)} of declarations")
    st.caption("A declaration counts once per stage it reached. \"Sent back\" is a detour, not a step every "
               "declaration should pass, so stage counts need not decrease from left to right.")

    st.markdown("#### How long do declarations take?")
    ui.evidence_badge("fact")
    st.plotly_chart(duration_histogram(case_table["elapsed_days"].astype(float), numbers["within"]),
                    width="stretch", key="overview_duration_histogram",
                    config={"displaylogo": False, "scrollZoom": True, "responsive": True})
    st.caption("Each bar is one day. The view stops near the slowest 1%; double-click the chart to see the full range.")

    ui.what_this_means(overview_message(numbers))
    how_to_use()
    ui.caveat("Durations are calendar time from the first to the last recorded step. They include waiting, "
              "nights and weekends, so they are not time spent actively working on a declaration. "
              f"The {LONG_RUNNING_THRESHOLD_DAYS:.1f}-day 'slow' cutoff is a research threshold, not an official target. "
              + ui.NO_BOTTLENECK_NOTE)
    return True
