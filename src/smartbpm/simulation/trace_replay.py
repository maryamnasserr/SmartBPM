"""Counterfactual trace replay (docs/simulation/SIMULATION_PROTOCOL.md §4–§5).

The baseline arm replays every cohort case exactly as recorded. A scenario arm applies a pure change
operator (Phase 3: `change_operators`) to the same cases. Cases do not interact, so no discrete-event
engine is used: replay is a deterministic transformation of recorded traces.
"""
import pandas as pd

from smartbpm.simulation.replay_cohort import TRACE_COLUMNS

REPLAY_VERSION = 'trace-replay-1.0'


def _recompute_derived(traces):
    """Positions and elapsed gaps follow from (case_id, ts) after an operator changed a trace."""
    traces = traces.sort_values(['case_id', 'ts', 'pos'], kind='stable').reset_index(drop=True)
    grouped = traces.groupby('case_id', sort=False)
    traces['pos'] = (grouped.cumcount() + 1).astype('int64')
    traces['gap_hours'] = (traces.ts - grouped.ts.shift()).dt.total_seconds() / 3600
    return traces


def replay(cohort, operator=None):
    """Return the replayed trace table of one arm.

    `operator=None` is the baseline: a copy of the recorded traces, unchanged. Otherwise `operator` is a pure
    function traces -> traces; it must keep every case and its start time.
    """
    traces = cohort.traces[TRACE_COLUMNS].copy()
    if operator is None:
        traces.attrs['arm'] = 'baseline'
        return traces
    changed = operator(traces.copy())
    if set(changed.case_id) != set(traces.case_id):
        raise ValueError('A change operator must keep every cohort case')
    starts = traces.groupby('case_id').ts.first()
    if not changed.groupby('case_id').ts.min().reindex(starts.index).equals(starts):
        raise ValueError('A change operator must keep each case start time')
    changed = _recompute_derived(changed[TRACE_COLUMNS].copy())
    changed.attrs['arm'] = 'scenario'
    return changed


def traces_equal(left, right):
    """Exact equality of two trace tables on every column (used by fidelity checks)."""
    return pd.DataFrame.equals(left[TRACE_COLUMNS].reset_index(drop=True), right[TRACE_COLUMNS].reset_index(drop=True))
