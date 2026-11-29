"""Plain-language presentation layer for non-specialist readers.

PRESENTATION ONLY. Nothing here writes to, or changes, the raw or processed event
log, the ML features or model, evidence hashes, or simulation inputs. Functions
take an event frame, work on an ordered copy, and return new display tables.

Labels and stages are explicit lookups over the 17 activity names recorded in
``data/processed/domestic_declarations_cleaned.parquet``; they are never inferred
from string patterns. An activity without a label raises ``ValueError``.
"""
from collections import Counter
from collections.abc import Iterable, Mapping
import json

import pandas as pd

from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS

SUBMITTED = "Declaration SUBMITTED by EMPLOYEE"
PAYMENT_HANDLED = "Payment Handled"

ACTIVITY_LABELS = {
    "Declaration SUBMITTED by EMPLOYEE": "Submitted by employee",
    "Declaration SAVED by EMPLOYEE": "Saved by employee (not sent)",
    "Declaration APPROVED by ADMINISTRATION": "Approved by administration",
    "Declaration APPROVED by BUDGET OWNER": "Approved by budget owner",
    "Declaration APPROVED by PRE_APPROVER": "Approved by pre-approver",
    "Declaration FOR_APPROVAL by ADMINISTRATION": "Sent for approval (administration)",
    "Declaration FOR_APPROVAL by PRE_APPROVER": "Sent for approval (pre-approver)",
    "Declaration FOR_APPROVAL by SUPERVISOR": "Sent for approval (supervisor)",
    "Declaration FINAL_APPROVED by SUPERVISOR": "Final approval by supervisor",
    "Declaration REJECTED by ADMINISTRATION": "Rejected by administration",
    "Declaration REJECTED by BUDGET OWNER": "Rejected by budget owner",
    "Declaration REJECTED by PRE_APPROVER": "Rejected by pre-approver",
    "Declaration REJECTED by SUPERVISOR": "Rejected by supervisor",
    "Declaration REJECTED by EMPLOYEE": "Returned to employee",
    "Declaration REJECTED by MISSING": "Rejected (role not recorded)",
    "Request Payment": "Payment requested",
    "Payment Handled": "Payment made",
}

STAGES = ("Submitted", "First checks", "Final approval", "Sent back", "Payment")
APPROVAL_STAGES = frozenset({"First checks", "Final approval"})

ACTIVITY_STAGE = {
    "Declaration SUBMITTED by EMPLOYEE": "Submitted",
    "Declaration SAVED by EMPLOYEE": "Submitted",
    "Declaration APPROVED by ADMINISTRATION": "First checks",
    "Declaration APPROVED by BUDGET OWNER": "First checks",
    "Declaration APPROVED by PRE_APPROVER": "First checks",
    "Declaration FOR_APPROVAL by ADMINISTRATION": "First checks",
    "Declaration FOR_APPROVAL by PRE_APPROVER": "First checks",
    "Declaration FOR_APPROVAL by SUPERVISOR": "First checks",
    "Declaration FINAL_APPROVED by SUPERVISOR": "Final approval",
    "Declaration REJECTED by ADMINISTRATION": "Sent back",
    "Declaration REJECTED by BUDGET OWNER": "Sent back",
    "Declaration REJECTED by PRE_APPROVER": "Sent back",
    "Declaration REJECTED by SUPERVISOR": "Sent back",
    "Declaration REJECTED by EMPLOYEE": "Sent back",
    "Declaration REJECTED by MISSING": "Sent back",
    "Request Payment": "Payment",
    "Payment Handled": "Payment",
}

STOPPED = "Stopped without payment"
STANDARD = "Standard path"
RARE = "Rare path (<10 cases)"
SENT_BACK = "Sent back and resubmitted"
EXTRA_APPROVAL = "Standard path with extra approval"
DIFFERENT_ROUTE = "Different approval route"
# Display order (most common business reading first), not rule-priority order.
PATH_GROUPS = (STANDARD, EXTRA_APPROVAL, DIFFERENT_ROUTE, SENT_BACK, STOPPED, RARE)
RARE_PATH_MAX_CASES = 10  # a path is rare when fewer than this many cases follow it

GLOSSARY = {
    "case": "One expense declaration, followed from its first to its last recorded step.",
    "elapsed time": "Calendar time from a declaration's first recorded step to its last, "
                    "including waiting, nights and weekends. It is not time spent actively working on it.",
    "long-running / slow": f"A declaration whose elapsed time is more than {LONG_RUNNING_THRESHOLD_DAYS:.1f} days. "
                           "This cutoff was fixed during model research (the slowest quarter of the training "
                           "declarations); it is not an official service-level target.",
    "p95": "The 95th percentile: 95 out of 100 declarations are at or below this value; the slowest 5 are above it.",
    "variant / path": "The exact order of steps a declaration went through. Declarations with identical "
                      "step sequences follow the same path.",
    "transition gap": "The waiting time between one recorded step and the next step in the same declaration.",
    "repetition": "The same step recorded more than once in one declaration, for example submitting again "
                  "after being sent back. It can signal rework but does not prove an error.",
    "permutation importance": "How much the model's accuracy drops when one input is shuffled at random. "
                              "A large drop means the model relies heavily on that input.",
    "Shapley value": "How much one input pushed a single prediction up or down, compared with an average "
                     "declaration. The pushes of all inputs add up to the prediction.",
    "validation": "Checking a model or simulation on historical declarations it did not learn from, "
                  "to see how well it would have done.",
    "Monte Carlo interval": "The range of results from running a random simulation many times. A narrow "
                            "range means the result is stable across runs; it does not mean the scenario is certain.",
    "RAG": "Retrieval-augmented generation: before the AI writes a suggestion, relevant passages from a "
           "curated document library are looked up and given to it, so it can cite its sources.",
}

# Keys are the exact names in smartbpm.ml_features.FEATURES.
FEATURE_LABELS = {
    "first_activity": "First step",
    "second_activity": "Second step",
    "prefix_elapsed_hours": "Hours between first and second step",
    "utc_month": "Month of second step",
    "utc_weekday": "Weekday of second step",
    "utc_hour": "Hour of day of second step",
}


def check_labels(activities: Iterable[str]) -> None:
    """Raise ValueError naming every activity without a label or stage."""
    missing = sorted({a for a in activities if a not in ACTIVITY_LABELS or a not in ACTIVITY_STAGE})
    if missing:
        raise ValueError(f"No business label/stage for activities: {missing}")


def activity_label(activity: str) -> str:
    check_labels([activity])
    return ACTIVITY_LABELS[activity]


def activity_tooltip(activity: str) -> str:
    """Hover text for a business label: the raw activity name exactly as recorded in the log."""
    check_labels([activity])
    return f"Recorded in the log as: {activity}"


def activity_reference() -> pd.DataFrame:
    """Analyst view: every business label with its stage and the raw activity name behind it."""
    return pd.DataFrame(
        [(ACTIVITY_LABELS[a], ACTIVITY_STAGE[a], a) for a in ACTIVITY_LABELS],
        columns=["label", "stage", "raw_activity"],
    )


def standard_path(variant_counts: Mapping[tuple, int]) -> tuple:
    """Most frequent variant; ties go to the first sequence in JSON order (as in exploration.py)."""
    if not variant_counts:
        raise ValueError("No variants supplied")
    return min(variant_counts, key=lambda seq: (-variant_counts[seq], json.dumps(seq, ensure_ascii=False)))


def approval_steps(case_activities: Iterable[str]) -> int:
    """Number of recorded steps in the First checks or Final approval stages."""
    return sum(ACTIVITY_STAGE[a] in APPROVAL_STAGES for a in case_activities)


def path_group(case_activities, variant_counts: Mapping[tuple, int], rare_below: int = RARE_PATH_MAX_CASES) -> str:
    """Assign one declaration to exactly one plain-language path group.

    ``case_activities`` is the declaration's ordered activity sequence.
    ``variant_counts`` maps every sequence in the population to its case count;
    it fixes the standard path (the most frequent one) and which paths are rare.

    Rules are applied in this order and the first match wins, so each case gets
    exactly one group:

    1. "Stopped without payment": no "Payment Handled" step anywhere in the case.
    2. "Standard path": the sequence is exactly the most frequent variant.
    3. "Rare path (<10 cases)": fewer than ``rare_below`` (10) cases share the sequence.
    4. "Sent back and resubmitted": at least one step in the Sent back stage
       (any REJECTED). On the real log, every common paid path of this kind
       includes a later resubmission.
    5. "Standard path with extra approval": more approval steps (First checks +
       Final approval stages) than the standard path has.
    6. "Different approval route": everything else, i.e. paid, never sent back,
       common, and with the same or fewer approval steps than the standard path
       (for example skipping the administration check).
    """
    sequence = tuple(case_activities)
    if not sequence:
        raise ValueError("A case must contain at least one activity")
    check_labels(sequence)
    if sequence not in variant_counts:
        raise ValueError("Case sequence is missing from variant_counts")
    if PAYMENT_HANDLED not in sequence:
        return STOPPED
    standard = standard_path(variant_counts)
    if sequence == standard:
        return STANDARD
    if variant_counts[sequence] < rare_below:
        return RARE
    if any(ACTIVITY_STAGE[a] == "Sent back" for a in sequence):
        return SENT_BACK
    if approval_steps(sequence) > approval_steps(standard):
        return EXTRA_APPROVAL
    return DIFFERENT_ROUTE


def times_resubmitted(case_activities) -> int:
    """Submissions recorded after the first Sent back step (0 if never sent back)."""
    count, sent_back = 0, False
    for activity in case_activities:
        if ACTIVITY_STAGE[activity] == "Sent back":
            sent_back = True
        elif sent_back and activity == SUBMITTED:
            count += 1
    return count


SUMMARY_COLUMNS = ["case_id", "start_date", "total_days", "n_steps", "path_group",
                   "was_sent_back", "times_resubmitted", "paid", "is_slow"]


def case_summary(df: pd.DataFrame, rare_below: int = RARE_PATH_MAX_CASES) -> pd.DataFrame:
    """One row per declaration, in plain terms. The input frame is not modified.

    Steps use the canonical case / UTC time / source-row order (``ordered_events``).
    ``total_days`` = (last − first recorded timestamp) / 86,400 s, the same elapsed-days
    definition as ``exploration.describe_process``. ``start_date`` is the UTC date of
    the first step. ``paid`` = a "Payment Handled" step is recorded anywhere in the case.
    ``is_slow`` = ``total_days`` strictly greater than ``LONG_RUNNING_THRESHOLD_DAYS``.
    """
    events = ordered_events(df)
    if events.empty:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    check_labels(events[C.activity].unique())
    grouped = events.groupby(C.case, sort=True)
    sequences = grouped[C.activity].agg(tuple)
    start = grouped[C.timestamp].min()
    end = grouped[C.timestamp].max()
    counts = Counter(sequences)
    out = pd.DataFrame({
        "case_id": sequences.index.astype(str),
        "start_date": start.dt.date.to_numpy(),
        "total_days": ((end - start).dt.total_seconds() / 86400).to_numpy(),
        "n_steps": sequences.map(len).astype("int64").to_numpy(),
        "path_group": sequences.map(lambda s: path_group(s, counts, rare_below)).to_numpy(),
        "was_sent_back": sequences.map(lambda s: any(ACTIVITY_STAGE[a] == "Sent back" for a in s)).astype(bool).to_numpy(),
        "times_resubmitted": sequences.map(times_resubmitted).astype("int64").to_numpy(),
        "paid": sequences.map(lambda s: PAYMENT_HANDLED in s).astype(bool).to_numpy(),
    })
    out["is_slow"] = out.total_days.gt(LONG_RUNNING_THRESHOLD_DAYS)
    return out[SUMMARY_COLUMNS]
