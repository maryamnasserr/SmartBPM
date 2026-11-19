"""Performance & Machine Learning page, main view: can slow declarations be spotted early?

PRESENTATION ONLY. Everything shown comes from the saved, verified model bundle
(``ui_predictive.load_bundle``): the preferred model, its saved validation report
and validation-only rows. Nothing here trains, re-thresholds or reselects a model,
and the locked test partition is never read.

Numbers and cut-offs used (none are new):

* "slow" = observed duration above ``manifest['outcome_threshold_days']``;
* "flagged" = probability at or above the preferred model's saved
  ``recommended_threshold`` (validation-F1 rule); reliability is that row's
  saved ``tuned_metrics`` precision and recall;
* risk bands: Low below the flag threshold, Medium from the flag threshold up to
  the report's common ``initial_probability_threshold`` (0.50), High at or above it.
  Medium + High is therefore exactly the flagged group.

Pure helpers (``reliability``, ``risk_bands``, ``risk_band``, ``band_outcomes``,
``reason_text``, ``top_reasons``) are testable without a running app.
"""
import calendar

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.business_view import FEATURE_LABELS, GLOSSARY, activity_label
from smartbpm.dashboard import C
from smartbpm.ml_features import feature_matrix
from smartbpm.ml_training import TARGET
from smartbpm.ui_predictive import BUNDLE_ERRORS, chart, load_bundle
from smartbpm.ui_xai import cached_local

PAGE_QUESTION = "Which declarations become slow, and can we spot them early?"
RELIABILITY_CAVEAT = "Checked on past data only; the final independent test has not been run yet."
REASONS_INTRO = ("These are the factors the model weighed most for this declaration. "
                 "They are not proven causes of delay.")
BANDS = ("Low", "Medium", "High")
# A band with fewer validation cases than this shows raw counts ("17 of 19"), not a per-100 rate.
SMALL_GROUP_CASES = 30


def preferred_row(report: dict) -> dict:
    family = report["preferred_model"]
    return next(row for row in report["comparison"] if row["family"] == family)


def slow_cutoff_days(manifest: dict) -> int:
    """The saved research cutoff, rounded to whole days for display ("about N days")."""
    return int(round(float(manifest["outcome_threshold_days"])))


def reliability(row: dict) -> dict:
    """Saved validation precision/recall at the saved flag threshold, as 'per 100' counts."""
    metrics = row["tuned_metrics"]
    if not np.isclose(metrics["decision_threshold"], row["recommended_threshold"]):
        raise ValueError("Saved tuned metrics do not belong to the saved flag threshold")
    return {
        "flag_threshold": float(row["recommended_threshold"]),
        "precision": float(metrics["precision"]),
        "recall": float(metrics["recall"]),
        "slow_per_100_flagged": int(round(metrics["precision"] * 100)),
        "caught_per_100_slow": int(round(metrics["recall"] * 100)),
        "slow_per_100_overall": int(round(metrics["class_prevalence"] * 100)),
        "on_time_per_10_flagged": int(round((1 - metrics["precision"]) * 10)),
    }


def reliability_meaning(numbers: dict) -> str:
    return ("Use this as an early warning, not a verdict. About "
            f"{numbers['on_time_per_10_flagged']} in 10 flagged declarations still finish on time.")


def risk_bands(row: dict, report: dict) -> list[tuple[str, float, float]]:
    """(name, lower, upper) probability bands; lower is inclusive, upper exclusive (High includes 1)."""
    flag = float(row["recommended_threshold"])
    high = float(report["initial_probability_threshold"])
    if not 0 < flag < high <= 1:
        raise ValueError(f"Need 0 < flag threshold {flag} < high cut-off {high} <= 1")
    return [("Low", 0.0, flag), ("Medium", flag, high), ("High", high, 1.0)]


def risk_band(probability: float, bands: list[tuple[str, float, float]]) -> str:
    if not 0 <= probability <= 1:
        raise ValueError(f"Probability out of range: {probability}")
    for name, _lower, upper in bands[:-1]:
        if probability < upper:
            return name
    return bands[-1][0]


def band_outcomes(probabilities, outcomes, bands) -> pd.DataFrame:
    """Validation declarations per band, how many really became slow, and that share."""
    labels = [risk_band(float(p), bands) for p in probabilities]
    frame = pd.DataFrame({"band": labels, "slow": np.asarray(outcomes, dtype=int)})
    grouped = frame.groupby("band").slow.agg(["size", "sum", "mean"]).reindex([b[0] for b in bands])
    return pd.DataFrame({"band": grouped.index, "declarations": grouped["size"].fillna(0).astype(int).to_numpy(),
                         "slow": grouped["sum"].fillna(0).astype(int).to_numpy(),
                         "slow_share": grouped["mean"].to_numpy()})


def outcome_text(slow: int, declarations: int) -> str:
    """How many in a band became slow, with real counts; small groups show raw counts, not a rate."""
    if declarations == 0:
        return "no cases"
    if declarations < SMALL_GROUP_CASES:
        return f"{slow} of {declarations} (small group)"
    return f"about {round(slow / declarations * 100)} in 100 ({declarations:,} cases)"


def band_cutoff_text(bands) -> dict:
    flag, high = bands[1][1], bands[2][1]
    return {"Low": f"below {flag:.0%}", "Medium": f"{flag:.0%} up to (not including) {high:.0%}",
            "High": f"{high:.0%} or more"}


def band_table(bands, outcomes: pd.DataFrame) -> pd.DataFrame:
    """Visible risk table: cut-off, flagged or not, and what happened in the validation period."""
    cutoffs = band_cutoff_text(bands)
    rows = outcomes.set_index("band")
    return pd.DataFrame([{"Risk": name, "Estimated chance": cutoffs[name],
                          "Flagged": "No" if name == "Low" else "Yes",
                          "Became slow (validation period)": outcome_text(int(rows.loc[name, "slow"]),
                                                                          int(rows.loc[name, "declarations"]))}
                         for name, _lower, _upper in bands])


def bands_help(bands, outcomes: pd.DataFrame | None = None) -> str:
    """Tooltip text stating each cut-off explicitly (and, if given, its past outcome)."""
    flag, high = bands[1][1], bands[2][1]
    text = {
        "Low": f"Low: estimated chance below {flag:.0%}. Not flagged.",
        "Medium": f"Medium: from {flag:.0%} up to (not including) {high:.0%}. Flagged as likely to become slow.",
        "High": f"High: {high:.0%} or more. Flagged; the model rates slow as more likely than not.",
    }
    lines = []
    for name, _lower, _upper in bands:
        line = text[name]
        if outcomes is not None:
            row = outcomes.set_index("band").loc[name]
            line += (" Became slow in the validation period: "
                     f"{outcome_text(int(row.slow), int(row.declarations))}.")
        lines.append(line)
    lines.append(f"The {flag:.0%} cut-off is the model's saved flagging threshold; {high:.0%} is the "
                 "standard 50/50 point. Neither was tuned for this page.")
    return "\n\n".join(lines)


def format_gap(hours: float) -> str:
    minutes = hours * 60
    if minutes < 1:
        return "less than a minute"
    if minutes < 60:
        n = round(minutes)
        return f"{n} minute{'s' if n != 1 else ''}"
    if hours < 48:
        return f"{hours:.1f} hours"
    return f"{hours / 24:.1f} days"


def reason_text(feature: str, value) -> str:
    """One Event-2 input value in plain words."""
    if feature == "first_activity":
        return f"The first step was “{activity_label(value)}”"
    if feature == "second_activity":
        return f"The second step was “{activity_label(value)}”"
    if feature == "prefix_elapsed_hours":
        return f"{format_gap(float(value)).capitalize()} passed between the first and second step"
    if feature == "utc_month":
        return f"The second step happened in {calendar.month_name[int(value)]}"
    if feature == "utc_weekday":
        return f"The second step happened on a {calendar.day_name[int(value)]}"
    if feature == "utc_hour":
        hour = int(value)
        return f"The second step happened between {hour:02d}:00 and {(hour + 1) % 24:02d}:00 (UTC)"
    raise ValueError(f"No plain-language reason for feature {feature!r}; known: {sorted(FEATURE_LABELS)}")


def top_reasons(explanation: dict, features: pd.Series, n: int = 2) -> list[str]:
    """The n inputs that moved this estimate most (by absolute Shapley contribution), in plain words."""
    terms = [t for t in explanation["contributions"] if abs(t["contribution"]) > 1e-10]
    terms.sort(key=lambda t: abs(t["contribution"]), reverse=True)
    reasons = []
    for term in terms[:n]:
        points = abs(term["contribution"]) * 100
        direction = "raises" if term["contribution"] > 0 else "lowers"
        reasons.append(f"{reason_text(term['feature'], features[term['feature']])}. "
                       f"This {direction} the estimate by about {points:.1f} percentage points.")
    return reasons


def render_drivers(importance: pd.DataFrame) -> None:
    st.subheader("What drives the estimate")
    ui.evidence_badge("prediction")
    table = importance.assign(label=importance.feature.map(FEATURE_LABELS)).sort_values("mean_ap_drop")
    fig = px.bar(table, x="mean_ap_drop", y="label", orientation="h", color_discrete_sequence=["#087f8c"],
                 labels={"mean_ap_drop": "How much the estimate relies on it", "label": ""},
                 hover_data={"mean_ap_drop": ":.3f"})
    fig.update_layout(height=320, showlegend=False)
    chart(fig, "risk_drivers")
    st.caption("A longer bar means the estimate gets noticeably worse when that information is scrambled. "
               "It shows what the model relies on, not what causes delays.",
               help=GLOSSARY["permutation importance"])


def render_check(models, report, manifest, validation, background, bands, outcomes) -> None:
    st.subheader("Check a declaration")
    ui.evidence_badge("prediction")
    family = report["preferred_model"]
    case_id = st.selectbox("Choose a past declaration", validation[C.case].tolist(), key="risk_case",
                           help="Declarations from the validation period: the model did not learn from them.")
    selected = validation.loc[validation[C.case].eq(case_id)]
    features = feature_matrix(selected)
    explanation = cached_local(manifest["file_sha256"]["selected_model.joblib"], family, case_id,
                               models[family], features, background)
    probability = explanation["probability"]
    band = risk_band(probability, bands)
    left, right = st.columns([1, 2])
    left.metric("Risk of becoming slow", band, help=bands_help(bands, outcomes), border=True)
    left.caption(f"Estimated chance: {probability:.0%}")
    with right:
        st.markdown("**Main reasons**")
        st.write(REASONS_INTRO)
        reasons = top_reasons(explanation, features.iloc[0])
        if reasons:
            st.markdown("\n".join(f"{i}. {reason}" for i, reason in enumerate(reasons, 1)))
        else:
            st.write("No single piece of information stands out for this declaration.")
    actual = "became slow" if int(selected[TARGET].iloc[0]) else "did not become slow"
    st.caption(f"What actually happened: this declaration {actual}.")
    st.markdown("**Risk levels**")
    st.dataframe(band_table(bands, outcomes), hide_index=True, width="stretch")


def render_slow_risk(root) -> None:
    ui.page_header(PAGE_QUESTION)
    ui.scope_note("the saved early-warning model and its fixed validation period of past declarations, "
                  "so the numbers stay comparable")
    st.caption(ui.WAITING_NOTE + " A 'slow' declaration is slow in calendar time, not in working time.")
    try:
        models, predictions, report, manifest, validation, importance, background = load_bundle(root)
    except BUNDLE_ERRORS as exc:
        st.error(f"The saved early-warning model is unavailable or inconsistent: {exc}")
        st.code("python scripts/run_day11_12.py")
        return
    row = preferred_row(report)
    st.write("After the second step, SmartBPM estimates whether a declaration is likely to become slow "
             f"(over about {slow_cutoff_days(manifest)} days).")

    numbers = reliability(row)
    st.subheader("How reliable is it?")
    ui.evidence_badge("prediction")
    left, right = st.columns(2)
    with left.container(border=True):
        st.markdown(f"### {numbers['slow_per_100_flagged']} of 100")
        st.write(f"Of 100 declarations it flags, about {numbers['slow_per_100_flagged']} really became slow.")
    with right.container(border=True):
        st.markdown(f"### {numbers['caught_per_100_slow']} of 100")
        st.write(f"It catches about {numbers['caught_per_100_slow']} of every 100 slow declarations.")
    st.caption(f"For comparison, about {numbers['slow_per_100_overall']} of every 100 declarations in the same "
               "period became slow.")
    ui.what_this_means(reliability_meaning(numbers))
    ui.caveat(RELIABILITY_CAVEAT)

    render_drivers(importance)

    bands = risk_bands(row, report)
    outcomes = band_outcomes(predictions[row["family"] + "_probability"], predictions[TARGET], bands)
    render_check(models, report, manifest, validation, background, bands, outcomes)
