"""SmartBPM: interactive process intelligence and observed process mining."""
from pathlib import Path
import math
import sys
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from smartbpm.env_config import load_env
load_env()  # .env -> environment (OPENAI_API_KEY, SMARTBPM_LLM_*); real environment variables win
from smartbpm.dashboard import C, filter_cases, load_dashboard_events, prepare_dashboard
from smartbpm.dashboard_charts import dashboard_charts
from smartbpm.ui_mining import render_mining
from smartbpm.ui_performance import render_performance
from smartbpm.ui_ml import render_ml
from smartbpm.ui_predictive import render_predictive
from smartbpm.ui_recommendations import render_recommendations
from smartbpm.ui_simulation import render_simulation
from smartbpm.ui_scenarios import render_scenarios
from smartbpm.ui_comparative import render_comparative
from smartbpm.ui_case import render_case_details
from smartbpm.ui_discovery import activity_case_event_counts, render_discovery
from smartbpm.ui_components import analyst_section, caveat, filter_banner
from smartbpm.ui_overview import render_overview
from smartbpm.ui_slow_risk import render_slow_risk
from smartbpm.ui_two_stage import render_two_stage

st.set_page_config(page_title="SmartBPM | Process explorer", page_icon="◈", layout="wide")



@st.cache_data(show_spinner="Loading validated event log…", max_entries=2)
def cached_events(path, modified_ns, size):
    return load_dashboard_events(path)


@st.cache_data(show_spinner=False, max_entries=12)
def cached_analysis(events):
    return prepare_dashboard(events)


@st.cache_data(show_spinner=False, max_entries=12)
def cached_cohort(events, cases, activities, resources, first, last, duration):
    return filter_cases(events, cases, activities=activities, resources=None if set(resources) == set(events[C.resource].dropna().unique()) else resources,
                        start_date=first, end_date=last, duration_range=duration)


def plot(fig, key):
    st.plotly_chart(fig, width="stretch", key=key,
                    config={"displaylogo": False, "scrollZoom": True, "responsive": True})


def reset_filters(activities, resources, dates, duration):
    # Explicit values update browser widgets too; popping keys can leave a stale
    # native slider value that is resubmitted on the next navigation event.
    for key, value in (("activities", list(activities)), ("resources", list(resources)),
                       ("dates", dates), ("duration", duration)):
        st.session_state[key] = value


def dataset_header(full, events, title=True):
    if title:
        st.title("SmartBPM")
    st.caption("PROCESS INTELLIGENCE  /  HISTORICAL EVIDENCE")
    st.markdown("Explore process behavior, inspect case histories, and compare observed performance.")
    st.caption(f"FULL DATASET · Domestic Declarations · {full['total_cases']:,} cases · {full['total_events']:,} events · {full['total_activities']} activities")
    st.caption(f"Event date range (UTC): {events[C.timestamp].min():%d %b %Y %H:%M} — {events[C.timestamp].max():%d %b %Y %H:%M}")


def cohort_cards(summary, full, filters_text):
    st.caption(filters_text)
    st.subheader("Matching declarations")
    st.caption(f"{summary['total_cases'] / full['total_cases']:.1%} of all cases · All charts and tables below use the same selected cases.")
    cards = st.columns(4)
    cards[0].metric("Matching declarations", f"{summary['total_cases']:,}", border=True, help="Complete cases matching all cohort filters.")
    cards[1].metric("Recorded events", f"{summary['total_events']:,}", border=True, help="All recorded events of the selected cases, including events beyond the case-start date window.")
    cards[2].metric("Activity types", f"{summary['total_activities']:,}", border=True)
    median = summary["duration_days"]["50%"]
    cards[3].metric("Median elapsed days", "—" if median is None else f"{median:.2f}", border=True, help="Median last-minus-first observed timestamp, including waiting. Not active processing time.")
    return median


OVERVIEW_LIMITATIONS = "Case span is the last minus first recorded UTC timestamp in days, including waiting. Percentiles use one value per matching declaration. Events before or after the log may be unobserved; spans are not active processing times."
SOURCE_NOTE = "Source: BPI Challenge 2020 · Domestic Declarations · validated local analytical dataset. Charts are computed from underlying records, never from PNG exports."


def overview_analyst(full, events, summary, tables, filters_text):
    """Technical Overview content (the pre-redesign page), shown inside analyst_section()."""
    dataset_header(full, events, title=False)
    median = cohort_cards(summary, full, filters_text)
    if summary["total_cases"]:
        charts = dashboard_charts(tables, keys=("duration", "trace_length"))
        st.divider()
        st.subheader("What is this data?")
        st.write("**What does this show?** The distributions count declarations by recorded span and event count.")
        st.write(f"**What does it mean?** The median span is {median:.2f} days across {summary['total_cases']:,} matching declarations. Compare the mean and upper percentiles in the table before using the median as a typical value.")
        st.write("**What should I investigate?** Explore individual histories in Process Discovery; long spans alone do not explain their causes.")
        st.write("SmartBPM studies recorded domestic declaration histories to help you explore what happened, investigate delays, evaluate predictions and test explicit assumptions.")
        st.write("A case is one declaration. An event is one recorded activity, such as submission, approval or payment. The log records histories; it does not establish every real-world step or the time spent actively working.")
        st.markdown("**Your journey:** Overview > Process Discovery > Performance & Machine Learning > AI Recommendations > Simulation & Comparison")
        st.write(f"In the matching declarations, {summary['cases_with_repeated_activities']:,} contain a repeated activity and {summary['variant_count']:,} different recorded paths occur. Repetition alone does not establish avoidable work.")
        st.subheader("Time across the observed process")
        st.caption("Elapsed duration includes waiting and unobserved intervals; it is not active processing time. Drag to zoom; double-click to reset.")
        left, right = st.columns(2)
        with left:
            st.markdown("#### Case elapsed duration")
            plot(charts["duration"], "duration_chart")
        with right:
            st.markdown("#### Events per case")
            plot(charts["trace_length"], "length_chart")
        st.dataframe(tables["duration_distribution"], hide_index=True, width="stretch")
    st.markdown("**Calculation definitions & limitations**")
    st.write(OVERVIEW_LIMITATIONS)
    st.caption(SOURCE_NOTE)


LIMITATIONS = {
    "Activities & resources": "Activity bars count all occurrences, including repeated events. Resource bars count recorded broad categories, including missing values when present, not individual workers. Frequency cannot establish capacity or causal bottlenecks.",
    "Variants & repetition": "Paths use timestamp order, with original source order for ties. Tied timestamps do not establish causal order. Repetition counts activity occurrences within cases; it does not establish mistakes or avoidable work. Variant ranks are recalculated after filtering.",
    "Case boundaries": "First and last recorded activities describe the observation boundaries. Neither a payment endpoint nor its absence verifies real-world completeness. Uncommon endpoints and singleton traces are retained, not automatically classified as defects.",
    "Case explorer": "The timeline preserves every selected event. Equal timestamps retain source order, not proven causal order. Gaps include waiting and unobserved activity. The duration percentile includes ties and this case within the matching historical population. A last activity is not a verified business outcome.",
    "Process Mining": "Arrows summarize consecutively recorded events, not established causal dependencies. Equal timestamps retain source order. Filtering selects complete case histories; map display limits can hide relationships without changing the analytical population.",
    "Stage map": "The five-stage map merges consecutive steps of the same stage within a declaration; a route is counted when the stage changes. Line thickness is the number of distinct declarations taking that route at least once. Stage gaps run from the last step of one stage to the first step of the next and include waiting. Path groups follow the business_view rules (first matching rule wins).",
    "Performance Investigation": "Duration comparisons are descriptive associations, not causal effects. Historical filters do not change the full-data frozen ML design. No SLA, service time or worker capacity is inferred from completion-only timestamps.",
}
DISCOVERY_EXPLANATIONS = {
    "Activities & resources": ("Activities & recorded resources", "Bars count event occurrences, including repetitions; they do not count unique declarations or employees.", "{total_events:,} recorded events contain {total_activities} activity labels in the current selection.", "Inspect case histories to understand repeated events. Resource categories cannot establish employee capacity."),
    "Variants & repetition": ("Different process paths", "A path (variant) is an exact activity sequence in timestamp order, with source order used for ties.", "There are {variant_count:,} distinct paths; {cases_with_repeated_activities:,} declarations repeat at least one activity. The chart shows the ten most common paths; the table includes all paths.", "Compare a common and an uncommon path in the process map. Repeated activity is not proof of avoidable rework."),
    "Case boundaries": ("Case completeness & data quality", "Each bar counts declarations by their first or last recorded activity.", "Both endpoint distributions describe the same {total_cases:,} matching declarations.", "Inspect declarations with unfamiliar endpoints. Missing payment does not prove incompleteness, and an endpoint does not establish a real-world outcome."),
}


def explain(section, summary):
    title, show, meaning, investigate = DISCOVERY_EXPLANATIONS[section]
    st.subheader(title)
    st.write("**What does this show?** " + show)
    st.write("**What does it mean?** " + meaning.format(**summary))
    with st.expander("What should I investigate?"):
        st.write(investigate)


def discovery_analyst(full, events, cohort, summary, tables, filters_text, selection):
    """Technical Process Discovery content (the pre-redesign sections), shown inside analyst_section()."""
    dataset_header(full, events, title=False)
    cohort_cards(summary, full, filters_text)
    if cohort.empty:
        st.markdown("**Calculation definitions & limitations**")
        st.write(LIMITATIONS["Stage map"])
        st.caption(SOURCE_NOTE)
        return
    charts = dashboard_charts(tables, keys=("activity_frequency", "resource_frequency", "variants", "repetition",
                                            "starting_activities", "ending_activities"))
    st.divider()
    st.markdown("### Detailed process map (17 activities)")
    render_mining(cohort, summary, tables, full_cases=full['total_cases'])

    st.divider()
    explain("Variants & repetition", summary)
    st.subheader("Paths and repeated work")
    st.caption("Repeated activities are possible rework signals, not confirmed waste or errors. Variant IDs are ranked within the selected cohort and may change with filters.")
    a, b = st.columns(2)
    a.metric("Observed variants", f"{summary['variant_count']:,}")
    b.metric("Cases with repeated activities", f"{summary['cases_with_repeated_activities']:,}")
    st.markdown("#### Most common variants")
    plot(charts["variants"], "variant_chart")
    st.caption("Hover to see the full sequence and case share. The table contains every variant.")
    st.dataframe(tables["process_variants"], hide_index=True, width="stretch")
    st.markdown("#### Activities repeated within a case")
    if tables["repeated_activity_summary"].empty:
        st.info("No repeated activities in the selected cases.")
    else:
        plot(charts["repetition"], "repeat_chart")
        st.dataframe(tables["repeated_activities_by_case"], hide_index=True, width="stretch")

    st.divider()
    explain("Case boundaries", summary)
    st.subheader("First and last observed activities")
    st.caption("Endpoints describe the log. A non-payment endpoint does not prove a case is incomplete; rejection or observation boundaries can also explain it.")
    for key, title in (("starting_activities", "Starting activities"), ("ending_activities", "Ending activities")):
        with st.container(border=True):
            st.markdown(f"#### {title}")
            plot(charts[key], key + "_chart")
            st.dataframe(tables[key], hide_index=True, width="stretch")

    st.divider()
    explain("Activities & resources", summary)
    st.subheader("What happens, and who is recorded?")
    st.caption("Frequency describes observed workload; it does not identify causal bottlenecks. Resource labels represent broad categories, not individual workers.")
    with st.container(border=True):
        st.markdown("#### Resource frequency")
        plot(charts["resource_frequency"], "resource_chart")
        with st.expander("Inspect resource counts"):
            st.dataframe(tables["resource_frequency"], hide_index=True, width="stretch")
    with st.container(border=True):
        st.markdown("#### Activity frequency")
        plot(charts["activity_frequency"], "activity_chart")
        st.markdown("##### Declarations vs recorded events per activity")
        st.caption("Events count every occurrence, including repeats; declarations count each declaration once. "
                   "Events per declaration above 1 means the step is repeated within some declarations.")
        st.dataframe(activity_case_event_counts(cohort), hide_index=True, width="stretch")
        with st.expander("Inspect activity counts"):
            st.dataframe(tables["activity_frequency"], hide_index=True, width="stretch")

    st.divider()
    case_id, matches = selection if selection else (None, tables["case_summary"].iloc[:0])
    render_case_details(cohort, tables["case_summary"], case_id, matches)

    st.divider()
    st.markdown("**Calculation definitions & limitations**")
    for name in ("Stage map", "Process Mining", "Variants & repetition", "Case boundaries", "Activities & resources", "Case explorer"):
        st.write(f"*{name}.* {LIMITATIONS[name]}")
    st.caption(SOURCE_NOTE)


TECHNICAL_TOGGLE = "Show technical details"
HISTORY_FILTER_CAVEAT = ("This tab is the only part of this page that follows the sidebar filters. "
                         "Everything else uses the frozen model data.")


def performance_ml_analyst(full, events, cohort, summary, tables, filters_text):
    """Technical Performance & ML content (the former three sections), shown when the toggle is on."""
    dataset_header(full, events, title=False)
    model_tab, data_tab, history_tab = st.tabs(["Model evaluation & explanations", "Model data & partitions",
                                                "Historical performance (filtered)"])
    with model_tab:
        st.caption("Model comparison, ROC / precision-recall / reliability curves, decision threshold explorer, "
                   "case-level Shapley details and raw validation metrics. Frozen: sidebar filters do not apply.")
        render_predictive(ROOT)
    with data_tab:
        render_ml(ROOT)
    with history_tab:
        filter_banner(summary["total_cases"], full["total_cases"])
        caveat(HISTORY_FILTER_CAVEAT)
        cohort_cards(summary, full, filters_text)
        if cohort.empty:
            st.info("No cases match these filters. Broaden the selections or use Reset filters.")
        else:
            st.divider()
            render_performance(cohort, events, tables)
        st.markdown("**Calculation definitions & limitations**")
        st.write(LIMITATIONS["Performance Investigation"])
    st.caption(SOURCE_NOTE)


def main():
    path = ROOT / "data/processed/domestic_declarations_cleaned.parquet"
    try:
        info = path.stat()
        events = cached_events(str(path), info.st_mtime_ns, info.st_size)
        full, full_tables = cached_analysis(events)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        st.error(f"Cannot load the analytical dataset: {exc}")
        st.code("python scripts/run_day2.py")
        st.stop()
    cases = full_tables["case_summary"]
    activity_options = sorted(events[C.activity].unique())
    resource_options = sorted(events[C.resource].dropna().unique())
    first, last = cases.start_timestamp.min().date(), cases.start_timestamp.max().date()
    maximum = max(1., float(math.ceil(cases.elapsed_days.max())))
    # One source of initial widget values. Reset callbacks update these same keys;
    # supplying widget defaults as well causes Streamlit's duplicate-state warning.
    for key, value in (("activities", activity_options), ("resources", resource_options),
                       ("dates", (first, last)), ("duration", (0., maximum))):
        if key not in st.session_state:
            st.session_state[key] = value
    with st.sidebar:
        st.markdown("### ◈ SmartBPM")
        page = st.radio("Explore", ["Overview", "Process Discovery", "Performance & Machine Learning", "Two-stage AI recommendations", "AI Recommendations", "Simulation & Comparison"], key="navigation")
        sections = {
            "Overview": ["Overview"],
            "Process Discovery": ["Process Discovery"],
            "Performance & Machine Learning": ["Performance & Machine Learning"],
            "Two-stage AI recommendations": ["Two-stage AI recommendations"],
            "AI Recommendations": ["AI Recommendations"],
            "Simulation & Comparison": ["Current vs AI-recommended", "Scenario Comparison", "Process Simulation"],
        }
        labels = {"Process Mining": "Process map", "Variants & repetition": "Different process paths", "Case boundaries": "Case completeness & data quality", "Performance Investigation": "Process performance", "ML Preparation": "Model data & methodology", "Current vs AI-recommended": "Current vs AI-recommended process", "Scenario Comparison": "Earlier what-if engines (analysts)", "Process Simulation": "Baseline model checks (analysts)"}
        section = st.radio("Section", sections[page], format_func=lambda x: labels.get(x, x), key="section_" + page) if len(sections[page]) > 1 else sections[page][0]
        st.divider()
        st.markdown("### Filter declarations")
        st.caption("Filters affect historical views only. Model, recommendation and simulation populations remain frozen and are described in their sections.")
        with st.expander("Advanced filters", expanded=False):
            st.caption("Matches retain complete case histories. OR within each selection; AND between filters. Activity and resource can match different events in a case.")
            with st.expander("Activity selection", expanded=False):
                activities = st.multiselect("Cases containing any activity", activity_options, key="activities")
            resources = st.multiselect("Cases involving any resource", resource_options, key="resources")
            dates = st.date_input("Case start date (UTC)", min_value=first, max_value=last, key="dates",
                                  help="Select cases by their first recorded UTC date. Their later events remain included.")
            duration = st.slider("Observed case elapsed days", 0., maximum, step=.1, key="duration",
                                 help="Last minus first recorded timestamp, including waiting; not active work time.")
            st.button("Reset filters", on_click=reset_filters, args=(activity_options, resource_options, (first, last), (0., maximum)), width="stretch")
            st.caption("Clear an activity or resource selection to show an empty cohort.")
    if section not in ("Overview", "Process Discovery", "Performance & Machine Learning"):
        dataset_header(full, events)
    if section == 'Current vs AI-recommended':
        st.divider()
        render_comparative(ROOT)
        return
    if section == 'Scenario Comparison':
        st.divider()
        render_scenarios(ROOT)
        return
    if section == 'Process Simulation':
        st.divider()
        render_simulation(ROOT)
        return
    if section == 'AI Recommendations':
        st.divider()
        render_recommendations(ROOT, activity_options)
        return
    if section == 'Two-stage AI recommendations':
        st.divider()
        render_two_stage(ROOT)
        return
    if len(dates) != 2:
        st.info("Choose both a start and end date to apply the date range.")
        st.stop()
    cohort = cached_cohort(events, cases, tuple(activities), tuple(resources), dates[0], dates[1], duration)
    summary, tables = cached_analysis(cohort)
    filters_text = f"ACTIVE FILTERS · {len(activities)}/{len(activity_options)} activity matches · {len(resources)}/{len(resource_options)} resource matches · starts {dates[0]} to {dates[1]} UTC · elapsed {duration[0]:g}–{duration[1]:g} days"
    if section == "Overview":
        render_overview(cohort, tables, full["total_cases"])
        with analyst_section():
            overview_analyst(full, events, summary, tables, filters_text)
        return
    if section == "Process Discovery":
        selection = render_discovery(cohort, tables, summary, full["total_cases"])
        with analyst_section():
            discovery_analyst(full, events, cohort, summary, tables, filters_text, selection)
        return
    render_slow_risk(ROOT)
    st.divider()
    # A toggle, not an expander: the analyst views (all six models, curves, Shapley,
    # partitions, filtered history) are only computed while it is switched on.
    if st.toggle(TECHNICAL_TOGGLE, key="perf_ml_technical",
                 help="Model comparison, curves, threshold explorer, partitions, raw metrics, Shapley details "
                      "and filtered historical performance."):
        performance_ml_analyst(full, events, cohort, summary, tables, filters_text)


if __name__ == "__main__":
    main()




