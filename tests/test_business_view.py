"""Known-answer tests for the presentation-only business view layer."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import smartbpm.business_view as bv
from smartbpm.dashboard import C, load_dashboard_events, prepare_dashboard
from smartbpm.ml_features import FEATURES
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/domestic_declarations_cleaned.parquet"

S, SV = "Declaration SUBMITTED by EMPLOYEE", "Declaration SAVED by EMPLOYEE"
AA, BO = "Declaration APPROVED by ADMINISTRATION", "Declaration APPROVED by BUDGET OWNER"
PA, F = "Declaration APPROVED by PRE_APPROVER", "Declaration FINAL_APPROVED by SUPERVISOR"
RA, RE = "Declaration REJECTED by ADMINISTRATION", "Declaration REJECTED by EMPLOYEE"
RP, PH = "Request Payment", "Payment Handled"

STANDARD_SEQ = [S, AA, F, RP, PH]
# case id -> (activities, expected group with rare_below=2)
CASES = {
    "std1": (STANDARD_SEQ, bv.STANDARD),
    "std2": (STANDARD_SEQ, bv.STANDARD),
    "std3": (STANDARD_SEQ, bv.STANDARD),
    "extra1": ([S, AA, BO, F, RP, PH], bv.EXTRA_APPROVAL),
    "extra2": ([S, AA, BO, F, RP, PH], bv.EXTRA_APPROVAL),
    "diff1": ([S, F, RP, PH], bv.DIFFERENT_ROUTE),
    "diff2": ([S, F, RP, PH], bv.DIFFERENT_ROUTE),
    "back1": ([S, RA, RE, S, AA, F, RP, PH], bv.SENT_BACK),
    "back2": ([S, RA, RE, S, AA, F, RP, PH], bv.SENT_BACK),
    "stop1": ([S, RA, RE], bv.STOPPED),
    "stop2": ([S, RA, RE], bv.STOPPED),
    "saved": ([SV], bv.STOPPED),                     # rare too, but rule 1 wins
    "rare1": ([S, PA, F, RP, PH], bv.RARE),
    "odd": ([S, RA, RP, PH, RE], bv.RARE),            # paid, then a rejection after payment
}


def make_log(cases=CASES, days=None):
    """One event per activity; consecutive events 1 hour apart unless `days` gives a case span."""
    rows, order = [], 0
    for case, (acts, _) in cases.items():
        span = (days or {}).get(case)
        step = pd.Timedelta(days=span / (len(acts) - 1)) if span is not None and len(acts) > 1 else pd.Timedelta(hours=1)
        start = pd.Timestamp("2020-03-01 08:00", tz="UTC") + pd.Timedelta(days=order % 5)
        for i, activity in enumerate(acts):
            rows.append({C.case: case, C.activity: activity, C.resource: "STAFF MEMBER",
                         C.timestamp: start + i * step, "_source_order": order})
            order += 1
    return pd.DataFrame(rows)


def test_every_activity_has_label_and_valid_stage():
    assert set(bv.ACTIVITY_LABELS) == set(bv.ACTIVITY_STAGE)
    assert len(bv.ACTIVITY_LABELS) == 17
    assert all(isinstance(v, str) and v.strip() for v in bv.ACTIVITY_LABELS.values())
    assert len(set(bv.ACTIVITY_LABELS.values())) == 17
    assert set(bv.ACTIVITY_STAGE.values()) == set(bv.STAGES)
    assert bv.ACTIVITY_LABELS[S] == "Submitted by employee"
    assert [bv.ACTIVITY_STAGE[a] for a in (S, SV, AA, F, RE, RP, PH)] == [
        "Submitted", "Submitted", "First checks", "Final approval", "Sent back", "Payment", "Payment"]


def test_raw_activity_name_available_for_every_label():
    assert bv.ACTIVITY_LABELS[RE] == "Returned to employee"
    ref = bv.activity_reference()
    assert list(ref.columns) == ["label", "stage", "raw_activity"]
    assert len(ref) == 17 and set(ref.raw_activity) == set(bv.ACTIVITY_LABELS)
    assert dict(zip(ref.raw_activity, ref.label)) == bv.ACTIVITY_LABELS
    assert dict(zip(ref.raw_activity, ref.stage)) == bv.ACTIVITY_STAGE
    for raw in bv.ACTIVITY_LABELS:
        assert raw in bv.activity_tooltip(raw)
    with pytest.raises(ValueError, match="DIRECTOR"):
        bv.activity_tooltip("Declaration APPROVED by DIRECTOR")


def test_unknown_activity_fails_loudly():
    log = make_log({"x": ([S, "Declaration APPROVED by DIRECTOR"], None)})
    with pytest.raises(ValueError, match="DIRECTOR"):
        bv.case_summary(log)
    with pytest.raises(ValueError, match="DIRECTOR"):
        bv.activity_label("Declaration APPROVED by DIRECTOR")
    with pytest.raises(ValueError):
        bv.path_group(("Mystery",), {("Mystery",): 1})


def test_known_answer_path_groups_exactly_one_each():
    out = bv.case_summary(make_log(), rare_below=2)
    assert dict(zip(out.case_id, out.path_group)) == {k: g for k, (_, g) in CASES.items()}
    assert out.path_group.isin(bv.PATH_GROUPS).all()
    counts = out.path_group.value_counts()
    assert counts.sum() == len(out) == len(CASES)
    assert counts.to_dict() == {bv.STANDARD: 3, bv.STOPPED: 3, bv.EXTRA_APPROVAL: 2, bv.DIFFERENT_ROUTE: 2,
                                bv.SENT_BACK: 2, bv.RARE: 2}


def test_default_rare_threshold_is_fewer_than_ten_cases():
    out = bv.case_summary(make_log())  # every path here has < 10 cases
    expected = {k: (bv.STOPPED if PH not in acts else bv.STANDARD if acts == STANDARD_SEQ else bv.RARE)
                for k, (acts, _) in CASES.items()}
    assert dict(zip(out.case_id, out.path_group)) == expected
    nine = {f"c{i}": ([S, F, RP, PH], None) for i in range(9)} | {f"d{i}": (STANDARD_SEQ, None) for i in range(12)}
    assert set(bv.case_summary(make_log(nine)).query("case_id.str.startswith('c')").path_group) == {bv.RARE}
    ten = {f"c{i}": ([S, F, RP, PH], None) for i in range(10)} | {f"d{i}": (STANDARD_SEQ, None) for i in range(12)}
    assert set(bv.case_summary(make_log(ten)).query("case_id.str.startswith('c')").path_group) == {bv.DIFFERENT_ROUTE}


def test_path_group_rules_and_errors():
    tie = {tuple(STANDARD_SEQ): 5, (S, AA, BO, F, RP, PH): 5}
    # Ties go to the first sequence in JSON text order ("...APPROVED by BUDGET" < "...FINAL_APPROVED").
    assert bv.standard_path(tie) == (S, AA, BO, F, RP, PH)
    assert bv.standard_path(dict(reversed(tie.items()))) == (S, AA, BO, F, RP, PH)
    counts = {tuple(STANDARD_SEQ): 6, (S, AA, BO, F, RP, PH): 5}
    assert bv.path_group(STANDARD_SEQ, counts) == bv.STANDARD
    assert bv.path_group([S, AA, BO, F, RP, PH], counts, rare_below=5) == bv.EXTRA_APPROVAL
    with pytest.raises(ValueError):
        bv.path_group([], counts)
    with pytest.raises(ValueError):
        bv.path_group([S, F, RP, PH], counts)  # not in the population counts


def test_case_summary_one_row_per_case_with_known_values():
    log = make_log(days={"std1": 1.0, "back1": 30.0})
    out = bv.case_summary(log, rare_below=2).set_index("case_id")
    assert list(bv.case_summary(log).columns) == bv.SUMMARY_COLUMNS
    assert len(out) == log[C.case].nunique() and out.index.is_unique
    assert out.loc["std1", "total_days"] == pytest.approx(1.0)
    assert out.loc["back1", "total_days"] == pytest.approx(30.0)
    assert out.loc["std2", "total_days"] == pytest.approx(4 / 24)
    assert out.loc["saved", "total_days"] == 0
    assert out.loc["std1", "start_date"] == date(2020, 3, 1)
    assert out.n_steps.to_dict() == {k: len(acts) for k, (acts, _) in CASES.items()}
    assert out.loc["back1", ["was_sent_back", "times_resubmitted", "paid"]].tolist() == [True, 1, True]
    assert out.loc["stop1", ["was_sent_back", "times_resubmitted", "paid"]].tolist() == [True, 0, False]
    assert out.loc["std1", ["was_sent_back", "times_resubmitted", "paid"]].tolist() == [False, 0, True]
    assert out.loc["odd", ["was_sent_back", "times_resubmitted", "paid"]].tolist() == [True, 0, True]
    assert not out.loc["saved", "paid"]
    assert bv.times_resubmitted([S, RA, RE, S, RA, RE, S]) == 2


def test_is_slow_uses_existing_long_running_threshold():
    assert bv.LONG_RUNNING_THRESHOLD_DAYS is LONG_RUNNING_THRESHOLD_DAYS
    thr = LONG_RUNNING_THRESHOLD_DAYS
    out = bv.case_summary(make_log(days={"std1": 1.0, "std2": thr - 0.01, "std3": thr + 0.01, "back1": 30.0}),
                          rare_below=2).set_index("case_id")
    assert out.is_slow.equals(out.total_days.gt(thr))
    assert out.loc[["std1", "std2", "std3", "back1"], "is_slow"].tolist() == [False, False, True, True]


def test_input_frame_is_not_modified():
    log = make_log()
    before = log.copy(deep=True)
    bv.case_summary(log)
    pd.testing.assert_frame_equal(log, before)


def test_glossary_and_feature_labels():
    terms = {"case", "elapsed time", "long-running / slow", "p95", "variant / path", "transition gap",
             "repetition", "permutation importance", "Shapley value", "validation", "Monte Carlo interval", "RAG"}
    assert set(bv.GLOSSARY) == terms and all(v.strip() for v in bv.GLOSSARY.values())
    assert list(bv.FEATURE_LABELS) == FEATURES


@pytest.mark.skipif(not DATA.is_file(), reason="processed dataset not present")
def test_real_data_case_summary():
    events = load_dashboard_events(DATA)
    before = events.copy(deep=True)
    out = bv.case_summary(events)
    pd.testing.assert_frame_equal(events, before)
    # Labels cover exactly the activities recorded in the processed data.
    assert set(events[C.activity].unique()) == set(bv.ACTIVITY_LABELS)
    assert len(out) == 10_500 and out.case_id.is_unique
    # 456 declarations never record "Payment Handled". The often-quoted 457 counts cases
    # whose LAST step is not "Payment Handled"; the extra case was paid and then had a
    # later "REJECTED by EMPLOYEE" step recorded after payment.
    assert int((~out.paid).sum()) == 456
    sequences = ordered_events(events).groupby(C.case)[C.activity].agg(tuple)
    not_ending_paid = set(sequences[sequences.map(lambda s: s[-1] != PH)].index)
    assert len(not_ending_paid) == 457
    extra = not_ending_paid - set(out.loc[~out.paid, "case_id"])
    assert len(extra) == 1 and sequences[extra.pop()] == (S, "Declaration REJECTED by SUPERVISOR", RP, PH, RE)
    assert out.path_group.value_counts().to_dict() == {
        bv.STANDARD: 4618, bv.EXTRA_APPROVAL: 2473, bv.DIFFERENT_ROUTE: 1967,
        bv.SENT_BACK: 887, bv.STOPPED: 456, bv.RARE: 99}
    assert bv.standard_path(sequences.value_counts().to_dict()) == tuple(STANDARD_SEQ)
    # total_days matches the dashboard's existing elapsed_days definition.
    _, tables = prepare_dashboard(events)
    cases = tables["case_summary"]
    elapsed = (cases.set_index(C.case) if C.case in cases else cases).elapsed_days
    assert out.total_days.to_numpy() == pytest.approx(elapsed.reindex(out.case_id).to_numpy())
    assert out.is_slow.equals(out.total_days.gt(LONG_RUNNING_THRESHOLD_DAYS))
