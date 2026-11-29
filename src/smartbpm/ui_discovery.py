"""Process Discovery page: how declarations actually flow, in plain language.

The main view summarises the 17 recorded activities into the five business stages
of ``business_view`` (Submitted, First checks, Final approval, Sent back, Payment),
groups declarations into the plain-language path groups, and tells the story of one
declaration day by day. Technical content (17-activity map, variants, endpoints,
resources, activity frequencies) is rendered by ``app.py`` inside ``analyst_section()``.

Pure helpers (``stage_transitions``, ``stage_gap_table``, ``path_group_overview``,
``activity_case_event_counts``, ``case_story``, ``duration_text``, ``stage_map_option``)
are testable without a running app.
"""
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from smartbpm import ui_components as ui
from smartbpm.business_view import (ACTIVITY_LABELS, ACTIVITY_STAGE, PATH_GROUPS, RARE, STAGES,
                                    case_summary, check_labels)
from smartbpm.dashboard import C
from smartbpm.dashboard_charts import TEAL
from smartbpm.process_mining import ordered_events
from smartbpm.process_mining_charts import process_map
from smartbpm.ui_case import case_history, case_picker, render_case_story
from smartbpm.ui_mining import cached_discovery
from smartbpm.ui_overview import share_text, stage_reach

PAGE_QUESTION = "How does the process actually flow?"
SENT_BACK = "Sent back"
FORWARD_COLOR = "#718496"     # neutral slate for ordinary routes
SENT_BACK_COLOR = "#c2410c"   # orange for routes into or out of "Sent back"
STAGE_GAP_CAVEAT = ("Includes waiting. The data cannot tell who was waiting or why. "
                    "This is not a proof of a bottleneck.")
RESUBMISSION_CAVEAT = ("Repeated submissions can be legitimate: the official process allows "
                       "rejected declarations to be resubmitted.")
MAIN_PATH_GROUPS = tuple(group for group in PATH_GROUPS if group != RARE)
# Fixed layout: the forward stages on one row, the "Sent back" detour below the middle.
STAGE_POSITIONS = {"Submitted": (0, 0), "First checks": (260, 0), "Final approval": (520, 0),
                   "Payment": (780, 0), SENT_BACK: (390, 190)}
STAGE_TRANSITION_COLUMNS = ["source", "target", "declarations", "occurrences",
                            "median_hours", "p95_hours", "sent_back"]


def stage_transitions(events: pd.DataFrame) -> pd.DataFrame:
    """Moves between consecutive stages within each declaration.

    Events are put in canonical order (case / UTC time / source row) and mapped to
    their stage. Consecutive events in the same stage form one stage visit, so a
    move is counted only when the stage changes. The gap of a move is the time from
    the last step of one stage to the first step of the next one (an elapsed gap,
    including waiting). ``declarations`` counts distinct cases with the move at
    least once; ``occurrences`` counts every move.
    """
    frame = ordered_events(events)
    if frame.empty:
        return pd.DataFrame(columns=STAGE_TRANSITION_COLUMNS)
    check_labels(frame[C.activity].unique())
    stage = frame[C.activity].map(ACTIVITY_STAGE)
    case = frame[C.case]
    next_stage = stage.groupby(case).shift(-1)
    next_stamp = frame[C.timestamp].groupby(case).shift(-1)
    mask = next_stage.notna() & next_stage.ne(stage)
    moves = pd.DataFrame({"source": stage[mask], "target": next_stage[mask], "case": case[mask],
                          "hours": (next_stamp[mask] - frame.loc[mask, C.timestamp]).dt.total_seconds() / 3600})
    if moves.empty:
        return pd.DataFrame(columns=STAGE_TRANSITION_COLUMNS)
    grouped = moves.groupby(["source", "target"], sort=False)
    table = grouped.agg(declarations=("case", "nunique"), occurrences=("hours", "size"),
                        median_hours=("hours", "median")).reset_index()
    table["p95_hours"] = grouped.hours.quantile(.95).to_numpy()
    table["sent_back"] = table.source.eq(SENT_BACK) | table.target.eq(SENT_BACK)
    order = {name: i for i, name in enumerate(STAGES)}
    table = table.assign(_s=table.source.map(order), _t=table.target.map(order))
    table = table.sort_values(["declarations", "_s", "_t"], ascending=[False, True, True])
    return table[STAGE_TRANSITION_COLUMNS].reset_index(drop=True)


def duration_text(hours: float | None) -> str:
    """Readable elapsed time: minutes, hours or days."""
    if hours is None or pd.isna(hours):
        return "—"
    if hours * 60 < 1:
        return "< 1 min"
    if hours < 1:
        return f"{hours * 60:.0f} min"
    if hours < 48:
        return f"{hours:.1f} hours"
    return f"{hours / 24:.1f} days"


def stage_gap_table(moves: pd.DataFrame) -> pd.DataFrame:
    """'Where time passes': one row per stage move, most common move first.

    Sorted by declarations so moves seen in a handful of declarations (whose
    percentiles are unstable) do not top the table.
    """
    columns = ["From", "To", "Declarations", "Typical time", "Slowest 5% take longer than"]
    if moves.empty:
        return pd.DataFrame(columns=columns)
    table = moves.sort_values("declarations", ascending=False, kind="stable")
    return pd.DataFrame({"From": table.source, "To": table.target, "Declarations": table.declarations,
                         "Typical time": table.median_hours.map(duration_text),
                         "Slowest 5% take longer than": table.p95_hours.map(duration_text)}).reset_index(drop=True)


def path_group_overview(events: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Declarations and median elapsed days per path group.

    Returns (the five main groups in ``MAIN_PATH_GROUPS`` order, the rare-path row).
    Groups come from ``business_view.case_summary``; a group without declarations
    keeps a row with 0 declarations and no median.
    """
    summary = case_summary(events)
    grouped = summary.groupby("path_group").total_days.agg(["size", "median"])

    def rows(groups):
        return pd.DataFrame({"path_group": list(groups),
                             "declarations": [int(grouped["size"].get(g, 0)) for g in groups],
                             "median_days": [float(grouped["median"][g]) if g in grouped.index else None
                                             for g in groups]})
    return rows(MAIN_PATH_GROUPS), rows([RARE])


def activity_case_event_counts(events: pd.DataFrame) -> pd.DataFrame:
    """Per activity: recorded events vs declarations containing it at least once."""
    columns = ["activity", "label", "stage", "events", "declarations", "events_per_declaration"]
    if events.empty:
        return pd.DataFrame(columns=columns)
    check_labels(events[C.activity].unique())
    grouped = events.groupby(C.activity)
    table = pd.DataFrame({"events": grouped.size(), "declarations": grouped[C.case].nunique()})
    table = table.rename_axis("activity").reset_index()
    table["label"] = table.activity.map(ACTIVITY_LABELS)
    table["stage"] = table.activity.map(ACTIVITY_STAGE)
    table["events_per_declaration"] = table.events / table.declarations
    return table.sort_values(["events", "activity"], ascending=[False, True])[columns].reset_index(drop=True)


def case_story(history: pd.DataFrame) -> list[dict]:
    """Group one declaration's ordered steps by UTC calendar day.

    ``history`` is ``ui_case.case_history`` output. Each item has ``day`` (1 = the
    day of the first step), ``date``, ``quiet_days_before`` (calendar days with no
    recorded step since the previous active day) and ``steps`` (time, plain label,
    recorded resource).
    """
    if history.empty:
        return []
    check_labels(history[C.activity].unique())
    dates = history[C.timestamp].dt.tz_convert("UTC").dt.date
    first = dates.iloc[0]
    story, previous = [], None
    for date, block in history.groupby(dates, sort=True):
        steps = [{"time": f"{stamp:%H:%M}", "label": ACTIVITY_LABELS[activity],
                  "resource": "not recorded" if pd.isna(resource) else str(resource).title()}
                 for stamp, activity, resource in zip(block[C.timestamp], block[C.activity],
                                                      block[C.resource] if C.resource in block else [None] * len(block))]
        story.append({"day": (date - first).days + 1, "date": date,
                      "quiet_days_before": 0 if previous is None else (date - previous).days - 1,
                      "steps": steps})
        previous = date
    return story


def stage_map_option(moves: pd.DataFrame, reach: pd.DataFrame) -> dict:
    """ECharts option for the five-stage map. Line width ~ declarations taking the route."""
    reached = dict(zip(reach.stage, reach.declarations))
    nodes = []
    for name in STAGES:
        x, y = STAGE_POSITIONS[name]
        detour = name == SENT_BACK
        nodes.append({"id": name, "name": f"{name}\n{reached.get(name, 0):,} declarations", "x": x, "y": y,
                      "value": int(reached.get(name, 0)),
                      "itemStyle": {"color": "#fdecdf" if detour else "#eaf4f4",
                                    "borderColor": SENT_BACK_COLOR if detour else TEAL, "borderWidth": 1.5},
                      "tooltip": {"formatter": f"{escape(name)}<br>{reached.get(name, 0):,} declarations reached this stage"}})
    largest = max([1] + moves.declarations.tolist())
    pairs = set(zip(moves.source, moves.target))
    links = []
    for row in moves.itertuples():
        color = SENT_BACK_COLOR if row.sent_back else FORWARD_COLOR
        backwards = STAGE_POSITIONS[row.target][0] < STAGE_POSITIONS[row.source][0]
        skips = abs(STAGE_POSITIONS[row.target][0] - STAGE_POSITIONS[row.source][0]) > 300 and STAGE_POSITIONS[row.source][1] == STAGE_POSITIONS[row.target][1]
        curve = .35 if skips else .2 if (row.target, row.source) in pairs or backwards else 0
        links.append({"source": row.source, "target": row.target, "value": int(row.declarations),
                      "lineStyle": {"color": color, "width": 1 + 11 * row.declarations / largest, "curveness": curve,
                                    "type": "dashed" if row.sent_back else "solid", "opacity": .85},
                      "tooltip": {"formatter": f"{escape(row.source)} → {escape(row.target)}<br>"
                                               f"{row.declarations:,} declarations ({row.occurrences:,} times)<br>"
                                               f"Typical time: {duration_text(row.median_hours)}"}})
    return {"animation": False, "tooltip": {"trigger": "item", "confine": True},
            "series": [{"id": "stage-process", "type": "graph", "layout": "none", "roam": True,
                        "symbol": "roundRect", "symbolSize": [150, 60], "left": "8%", "right": "8%", "top": 40, "bottom": 40,
                        "data": nodes, "links": links,
                        "label": {"show": True, "position": "inside", "color": "#173744", "fontSize": 12, "lineHeight": 17},
                        "edgeSymbol": ["none", "arrow"], "edgeSymbolSize": [0, 12],
                        "edgeLabel": {"show": True, "formatter": "{c}", "fontSize": 11, "color": "#25334a",
                                      "backgroundColor": "#ffffff"},
                        "emphasis": {"focus": "adjacency"}}]}


def path_group_chart(groups: pd.DataFrame) -> go.Figure:
    """Two side-by-side bar panels (no dual axis): declarations and typical days per group."""
    data = groups.iloc[::-1]
    fig = make_subplots(rows=1, cols=2, shared_yaxes=True, horizontal_spacing=.06,
                        subplot_titles=("Number of declarations", "Typical duration (median days)"))
    fig.add_trace(go.Bar(x=data.declarations, y=data.path_group, orientation="h", marker_color=TEAL,
                         text=[f"{v:,}" for v in data.declarations], textposition="outside", cliponaxis=False,
                         hovertemplate="%{y}<br>%{x:,} declarations<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Bar(x=data.median_days, y=data.path_group, orientation="h", marker_color=TEAL,
                         text=["—" if pd.isna(v) else f"{v:.1f} d" for v in data.median_days],
                         textposition="outside", cliponaxis=False,
                         hovertemplate="%{y}<br>Typical: %{x:.1f} days<extra></extra>"), row=1, col=2)
    fig.update_layout(template="plotly_white", showlegend=False, height=340, bargap=.35,
                      margin=dict(l=10, r=40, t=40, b=20), font=dict(color="#25334a"))
    fig.update_xaxes(showgrid=False, showticklabels=False, zeroline=False)
    return fig


@st.cache_data(show_spinner=False, max_entries=8)
def cached_stage_transitions(events):
    return stage_transitions(events)


@st.cache_data(show_spinner=False, max_entries=8)
def cached_path_groups(events):
    return path_group_overview(events)


def render_flow_map(events: pd.DataFrame, summary: dict) -> None:
    st.markdown("#### The process at a glance")
    ui.evidence_badge("fact")
    detailed = st.toggle("Show all 17 steps", value=False, key="discovery_all_steps",
                         help="Switch from the five stages to every recorded step and every observed connection.")
    if detailed:
        transitions, discovered = cached_discovery(events)
        option, _ = process_map(transitions, transitions, summary["activity_frequency"], False, direction="LR",
                                starts=discovered["starts"], ends=discovered["ends"])
        st.echarts_chart(option, width="stretch", height=460, renderer="svg", key="discovery_detail_map",
                         alt="All 17 recorded steps and every observed connection between consecutive steps.")
        st.caption("Every recorded step and every observed connection. Hover an arrow for how often it occurs. "
                   "Drag to pan; scroll to zoom.")
        return
    moves = cached_stage_transitions(events)
    st.echarts_chart(stage_map_option(moves, stage_reach(events)), width="stretch", height=420, renderer="svg",
                     key="discovery_stage_map",
                     alt="Five process stages. Thicker arrows mean more declarations; dashed orange arrows are 'Sent back' routes.")
    st.caption("Each box is a stage; the number on an arrow is how many declarations moved that way. "
               "Thicker arrows = more declarations. **Dashed orange arrows** go into or out of \"Sent back\"; "
               "grey arrows are the other routes. Steps inside the same stage are merged.")


def render_path_groups(events: pd.DataFrame) -> None:
    st.markdown("#### Which paths do declarations take?")
    ui.evidence_badge("fact")
    main, rare = cached_path_groups(events)
    st.plotly_chart(path_group_chart(main), width="stretch", key="discovery_path_groups",
                    config={"displaylogo": False, "responsive": True})
    rare_row = rare.iloc[0]
    if rare_row.declarations:
        st.caption(f"Not shown: {rare_row.declarations:,} declarations on rare paths (each followed by fewer than 10 "
                   f"declarations), typically {rare_row.median_days:.1f} days. Typical = median: half took this long or less.")
    else:
        st.caption("Typical = median: half of the declarations in a group took this long or less.")


def render_stage_gaps(events: pd.DataFrame) -> None:
    st.markdown("#### Where time passes")
    ui.evidence_badge("fact")
    st.dataframe(stage_gap_table(cached_stage_transitions(events)), hide_index=True, width="stretch")
    st.caption("Time from the last step of one stage to the first step of the next. "
               "Typical = median; the slowest 5% of moves take longer than the last column. "
               "Most common moves first; times for moves made by only a few declarations are unreliable.")
    ui.caveat(STAGE_GAP_CAVEAT)


def render_story(events: pd.DataFrame, cases: pd.DataFrame):
    """'The story of one declaration'. Returns (case_id, matches) for the analyst details."""
    st.markdown("#### The story of one declaration")
    ui.evidence_badge("fact")
    case_id, matches = case_picker(cases)
    if case_id is None:
        return None, matches
    history = case_history(events, case_id)
    render_case_story(cases, case_id, history)
    for entry in case_story(history):
        if entry["quiet_days_before"] > 0:
            days = entry["quiet_days_before"]
            st.caption(f"⋯ {days} day{'s' if days != 1 else ''} with nothing recorded")
        steps = "\n".join(f"- {s['time']} · {s['label']} *({s['resource']})*" for s in entry["steps"])
        st.markdown(f"**Day {entry['day']} · {entry['date']:%a %d %b %Y}**\n{steps}")
    st.caption("Times are UTC. Steps recorded at the same minute keep the order of the log.")
    return case_id, matches


def render_discovery(events: pd.DataFrame, tables: dict, summary: dict, full_total: int):
    """Main (non-technical) Process Discovery view.

    Returns (case_id, matches) of the declaration shown in the story, or None when
    the cohort is empty.
    """
    ui.page_header(PAGE_QUESTION, "How recorded declarations move between stages, which paths they take and where time passes.")
    n = int(events[C.case].nunique()) if len(events) else 0
    ui.filter_banner(n, full_total)
    if not n:
        st.info("No cases match these filters. Broaden the selections or use Reset filters.")
        return None
    render_flow_map(events, summary)
    render_path_groups(events)
    render_stage_gaps(events)
    selection = render_story(events, tables["case_summary"])
    ui.evidence_badge("documentation")
    ui.caveat(RESUBMISSION_CAVEAT)
    st.caption(f"{share_text(summary['cases_with_repeated_activities'] / n)} of these declarations repeat at least one step.")
    return selection
