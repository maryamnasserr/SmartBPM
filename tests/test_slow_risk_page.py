"""Performance & Machine Learning main view: plain-language reliability, risk bands and reasons.

Everything is checked against the saved validation report and predictions; nothing is
trained or re-thresholded, and the locked test partition is never read.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartbpm import ui_slow_risk as sr
from smartbpm.business_view import FEATURE_LABELS
from smartbpm.ml_features import FEATURES

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "outputs/models/day11_12"


@pytest.fixture(scope="module")
def saved():
    report = json.loads((MODELS / "validation_report.json").read_text(encoding="utf-8"))
    manifest = json.loads((MODELS / "manifest.json").read_text(encoding="utf-8"))
    return report, manifest, sr.preferred_row(report)


ROW = {"recommended_threshold": .22, "tuned_metrics": {"decision_threshold": .22, "precision": .3815,
                                                       "recall": .7177, "class_prevalence": .2831}}
REPORT = {"initial_probability_threshold": .5}


def test_reliability_translates_saved_precision_and_recall():
    numbers = sr.reliability(ROW)
    assert numbers["slow_per_100_flagged"] == 38 and numbers["caught_per_100_slow"] == 72
    assert numbers["slow_per_100_overall"] == 28 and numbers["flag_threshold"] == .22
    assert numbers["on_time_per_10_flagged"] == 6  # 1 - .3815 = .6185
    assert sr.reliability_meaning(numbers) == ("Use this as an early warning, not a verdict. "
                                               "About 6 in 10 flagged declarations still finish on time.")
    assert sr.reliability_meaning(sr.reliability({**ROW, "tuned_metrics": {**ROW["tuned_metrics"], "precision": .81}}))        .endswith("About 2 in 10 flagged declarations still finish on time.")
    with pytest.raises(ValueError, match="flag threshold"):
        sr.reliability({**ROW, "recommended_threshold": .3})


def test_risk_band_cutoffs_are_explicit_and_half_open():
    bands = sr.risk_bands(ROW, REPORT)
    assert bands == [("Low", 0.0, .22), ("Medium", .22, .5), ("High", .5, 1.0)]
    cases = {0.0: "Low", .2199: "Low", .22: "Medium", .4999: "Medium", .5: "High", 1.0: "High"}
    assert {p: sr.risk_band(p, bands) for p in cases} == cases
    for bad in (-.01, 1.01):
        with pytest.raises(ValueError):
            sr.risk_band(bad, bands)
    with pytest.raises(ValueError):
        sr.risk_bands({"recommended_threshold": .6}, REPORT)
    text = sr.bands_help(bands)
    assert "below 22%" in text and "from 22% up to (not including) 50%" in text and "50% or more" in text


def test_band_outcomes_counts_and_tooltip():
    bands = sr.risk_bands(ROW, REPORT)
    outcomes = sr.band_outcomes([.1, .2, .3, .4, .9], [0, 1, 1, 0, 1], bands)
    assert outcomes.declarations.tolist() == [2, 2, 1] and outcomes.slow.tolist() == [1, 1, 1]
    assert outcomes.slow_share.tolist() == [.5, .5, 1.0]
    empty = sr.band_outcomes([.1], [0], bands)
    assert empty.declarations.tolist() == [1, 0, 0] and empty.slow.tolist() == [0, 0, 0]
    text = sr.bands_help(bands, outcomes)
    assert "Became slow in the validation period: 1 of 2 (small group)." in text
    assert ".0 " not in text and "in 100" not in text
    assert sr.band_table(bands, empty)["Became slow (validation period)"].tolist() == [
        "0 of 1 (small group)", "no cases", "no cases"]


def test_outcome_text_shows_real_counts_and_flags_small_groups():
    assert sr.outcome_text(17, 19) == "17 of 19 (small group)"
    assert sr.outcome_text(339, 914) == "about 37 in 100 (914 cases)"
    assert sr.outcome_text(140, 1819) == "about 8 in 100 (1,819 cases)"
    assert sr.outcome_text(0, 0) == "no cases"
    assert sr.outcome_text(29, 29) == "29 of 29 (small group)"
    assert sr.outcome_text(15, 30) == "about 50 in 100 (30 cases)"  # SMALL_GROUP_CASES is the first per-100 size


def test_plain_reasons_for_every_feature():
    assert set(FEATURE_LABELS) == set(FEATURES)
    values = {"first_activity": "Declaration SUBMITTED by EMPLOYEE",
              "second_activity": "Declaration APPROVED by ADMINISTRATION",
              "prefix_elapsed_hours": 0.0008, "utc_month": 7.0, "utc_weekday": 0.0, "utc_hour": 23.0}
    texts = {f: sr.reason_text(f, v) for f, v in values.items()}
    assert texts["first_activity"] == "The first step was “Submitted by employee”"
    assert texts["second_activity"] == "The second step was “Approved by administration”"
    assert texts["prefix_elapsed_hours"] == "Less than a minute passed between the first and second step"
    assert texts["utc_month"] == "The second step happened in July"
    assert texts["utc_weekday"] == "The second step happened on a Monday"
    assert texts["utc_hour"] == "The second step happened between 23:00 and 00:00 (UTC)"
    assert [sr.format_gap(h) for h in (1 / 60, .5, 5, 72)] == ["1 minute", "30 minutes", "5.0 hours", "3.0 days"]
    with pytest.raises(ValueError):
        sr.reason_text("case_id", 1)


def test_top_reasons_rank_by_absolute_contribution():
    explanation = {"contributions": [
        {"feature": "utc_month", "contribution": .01}, {"feature": "utc_weekday", "contribution": -.05},
        {"feature": "utc_hour", "contribution": .03}, {"feature": "first_activity", "contribution": 0.0}]}
    features = pd.Series({"utc_month": 7.0, "utc_weekday": 2.0, "utc_hour": 9.0,
                          "first_activity": "Declaration SUBMITTED by EMPLOYEE"})
    reasons = sr.top_reasons(explanation, features)
    assert reasons == ["The second step happened on a Wednesday. This lowers the estimate by about 5.0 percentage points.",
                       "The second step happened between 09:00 and 10:00 (UTC). This raises the estimate by about 3.0 percentage points."]
    assert sr.top_reasons({"contributions": [{"feature": "utc_hour", "contribution": 0.0}]}, features) == []


@pytest.mark.integration
def test_bands_agree_with_saved_validation_metrics(saved):
    report, manifest, row = saved
    assert sr.slow_cutoff_days(manifest) == round(manifest["outcome_threshold_days"]) == 11
    predictions = pd.read_parquet(MODELS / "validation_predictions.parquet")
    bands = sr.risk_bands(row, report)
    outcomes = sr.band_outcomes(predictions[row["family"] + "_probability"], predictions["target_long_observed"], bands)
    flagged = outcomes.set_index("band").loc[["Medium", "High"]]
    matrix = np.array(row["tuned_metrics"]["confusion_matrix"])
    # Medium + High is exactly the saved flagged group, so the badge numbers and bands agree.
    assert flagged.declarations.sum() == matrix[:, 1].sum() and outcomes.declarations.sum() == 1752
    assert flagged.slow.sum() == matrix[1, 1]
    assert np.isclose(flagged.slow.sum() / flagged.declarations.sum(), row["tuned_metrics"]["precision"])
    table = sr.band_table(bands, outcomes)
    assert table.to_dict("records") == [
        {"Risk": "Low", "Estimated chance": "below 22%", "Flagged": "No",
         "Became slow (validation period)": "about 17 in 100 (819 cases)"},
        {"Risk": "Medium", "Estimated chance": "22% up to (not including) 50%", "Flagged": "Yes",
         "Became slow (validation period)": "about 37 in 100 (914 cases)"},
        {"Risk": "High", "Estimated chance": "50% or more", "Flagged": "Yes",
         "Became slow (validation period)": "17 of 19 (small group)"}]
    assert sr.reliability(row)["on_time_per_10_flagged"] == round((1 - row["tuned_metrics"]["precision"]) * 10) == 6


@pytest.mark.integration
def test_main_view_renders_from_saved_validation_only(monkeypatch, saved):
    from streamlit.testing.v1 import AppTest
    report, manifest, row = saved
    original = pd.read_parquet

    def guard(path, *args, **kwargs):
        if str(path).endswith("domestic_declarations_ml_ready.parquet"):
            assert kwargs.get("filters") == [("split", "==", "validation")], "locked test partition must not be read"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(pd, "read_parquet", guard)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=300).run()
    app.sidebar.radio[0].set_value("Performance & Machine Learning").run()
    assert not app.exception and not app.error
    assert len(app.sidebar.radio) == 1  # one page, no section selector
    assert app.title[0].value == sr.PAGE_QUESTION
    precision, recall = (round(row["tuned_metrics"][k] * 100) for k in ("precision", "recall"))
    markdown = [m.value for m in app.markdown]
    assert markdown[0] == ("After the second step, SmartBPM estimates whether a declaration is likely to "
                           "become slow (over about 11 days).")
    assert f"Of 100 declarations it flags, about {precision} really became slow." in markdown
    assert f"It catches about {recall} of every 100 slow declarations." in markdown
    assert markdown.count(":violet-badge[🔮 Prediction]") >= 3
    assert [s.value for s in app.subheader][:3] == ["How reliable is it?", "What drives the estimate", "Check a declaration"]
    assert app.info[0].value == sr.RELIABILITY_CAVEAT
    on_time = round((1 - row["tuned_metrics"]["precision"]) * 10)
    assert (f"💡 **What this means:** Use this as an early warning, not a verdict. About {on_time} in 10 "
            "flagged declarations still finish on time.") in markdown
    assert sr.REASONS_INTRO in markdown
    assert app.dataframe[0].value["Became slow (validation period)"].iloc[-1] == "17 of 19 (small group)"
    # Analyst views are not computed until the toggle is switched on.
    toggle = app.toggle(key="perf_ml_technical")
    assert toggle.label == "Show technical details" and toggle.value is False
    assert not app.tabs and not app.main.expander and len(app.get("plotly_chart")) == 1
    assert not any(s.key == "predictive_model" for s in app.selectbox)
    toggle.set_value(True).run()
    assert not app.exception and not app.error
    assert {"Model evaluation & explanations", "Model data & partitions", "Historical performance (filtered)"} <= {t.label for t in app.tabs}
    assert len(app.selectbox(key="predictive_model").options) == 6 and app.slider(key="predictive_threshold_forest")
    assert any(m.label == "Unresolved eligible cases" for m in app.metric)
    assert any(c.value == "Showing all 10,500 declarations" for c in app.caption)

    case = app.selectbox(key="risk_case")
    assert case.options == manifest["validation_case_ids"]
    risk = app.metric[0]
    assert risk.label == "Risk of becoming slow" and risk.value in sr.BANDS
    assert "below 22%" in risk.help and "50% or more" in risk.help
    reasons = next(m.value for m in app.markdown if m.value.startswith("1. "))
    assert reasons.count("percentage points") == 2
    for option in (case.options[-1], case.options[100]):
        app.selectbox(key="risk_case").set_value(option).run()
        assert not app.exception and app.metric[0].value in sr.BANDS
