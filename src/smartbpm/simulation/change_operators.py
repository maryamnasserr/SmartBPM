"""Change operators for counterfactual trace replay (docs/simulation/SIMULATION_PROTOCOL.md §5).

Every operator is a pure function on the Phase 2 trace table (columns `replay_cohort.TRACE_COLUMNS`, one row per
event, canonical order by `case_id`, `pos`). The input is never mutated. Operators keep case ids, start times t_1,
activity labels and resources of kept events, and compute times in integer nanoseconds.

O1 `scale_gap`     every elapsed gap on relation a→b is multiplied by (1 + r), later timestamps of the case shift.
O2 `remove_rework` in a keyed share s of eligible cases, the loop e_{i+1}..e_j between the first (i) and last (j)
                   occurrence of X is removed and later timestamps shift by −(t_j − t_i).
O3 `skip_activity` stub only: returns `not_executable('no_operator')`.

O1 and O2 return `(new_traces, affected_case_ids)`. Rows of unaffected cases are returned bit-identical. For
affected cases `pos`, `gap_hours`, `variant_id`, `variant_pooled` and `is_complete` are recomputed from the new
trace: the new activity sequence is looked up in the variant table of the INPUT traces, and a sequence that does
not occur there gets `NEW_VARIANT_ID` (protocol §3, migration matrix). `path_group`, `start_ts` and
`design_weight` describe the case in the baseline and are carried unchanged (t_1 never changes).
"""
from dataclasses import asdict, dataclass
import functools
import hashlib
import math

import numpy as np
import pandas as pd

from smartbpm.simulation.replay_cohort import COMPLETION_ACTIVITY, TRACE_COLUMNS
from smartbpm.simulation.replay_parameters import O2_ROBUSTNESS_SEEDS, O2_SELECTION_SEED

OPERATORS_VERSION = 'change-operators-1.0'
O1_ID, O2_ID, O3_ID = 'O1_scale_gap', 'O2_remove_rework', 'O3_skip_activity'
O1_MIN_CHANGE = -0.5          # protocol §5: r ∈ [−0.5, 0); r = 0 is accepted as the identity (sweep point)
SELECTION_SEED = O2_SELECTION_SEED      # protocol §5: seed for verdicts (single source: replay_parameters)
ROBUSTNESS_SEEDS = O2_ROBUSTNESS_SEEDS
NEW_VARIANT_ID = 'NEW'
REASON_CODES = ('no_operator', 'target_absent', 'magnitude_out_of_range', 'pool_too_small')   # protocol §6 order
O2_ASSUMPTION = ('The handling after the final successful occurrence of the target is kept unchanged; '
                 'the loop between the first and last occurrence is removed.')


@dataclass(frozen=True)
class NotExecutable:
    """A unit that cannot be replayed; `reason_code` is one of `REASON_CODES` (protocol §6)."""
    reason_code: str
    operator_id: str | None = None
    detail: str = ''
    executable: bool = False

    def to_dict(self):
        return asdict(self)


def not_executable(reason_code, operator_id=None, detail=''):
    if reason_code not in REASON_CODES:
        raise ValueError(f'Unknown reason code {reason_code!r}; use one of {REASON_CODES}')
    return NotExecutable(reason_code, operator_id, detail)


# --- validation --------------------------------------------------------------------------------------------------
def _real(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float, np.floating, np.integer)) \
            or not math.isfinite(value):
        raise ValueError(f'{name} must be a finite number')
    return float(value)


def check_relative_change(r):
    r = _real(r, 'Relative change r')
    if not O1_MIN_CHANGE <= r <= 0:
        raise ValueError(f'O1 relative change must be in [{O1_MIN_CHANGE}, 0); got {r}')
    return r


def check_share(s):
    s = _real(s, 'Share s')
    if not 0 <= s <= 1:
        raise ValueError(f'O2 share must be in (0, 1] (0 = identity); got {s}')
    return s


def check_seed(seed):
    if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
        raise ValueError('Use a non-negative integer seed')
    return seed


def check_relation(relation):
    if isinstance(relation, str) or not hasattr(relation, '__len__') or len(relation) != 2 \
            or not all(isinstance(label, str) for label in relation):
        raise ValueError('relation must be a pair of activity labels (a, b)')
    return tuple(relation)


def _check_traces(traces):
    missing = [c for c in TRACE_COLUMNS if c not in traces]
    if missing:
        raise ValueError(f'Trace table lacks columns: {missing}')


# --- shared helpers ------------------------------------------------------------------------------------------------
def _ordered(traces):
    """A sorted copy (case_id, pos); the caller's frame is never touched."""
    _check_traces(traces)
    return traces[TRACE_COLUMNS].sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)


def _ns(stamps):
    return pd.to_datetime(stamps, utc=True).dt.as_unit('ns').astype('int64').to_numpy()


def _to_ts(ns, index):
    """UTC nanosecond timestamps aligned to `index` (keeps the datetime64[ns, UTC] dtype)."""
    return pd.to_datetime(pd.Series(np.asarray(ns, dtype='int64'), index=index), utc=True).dt.as_unit('ns')


def case_sequences(frame):
    """Activity tuple per case, in row order; cases in order of first appearance.

    Same result as `frame.groupby('case_id', sort=False).activity.agg(tuple)`, without per-group Python overhead.
    An empty frame uses that expression directly, so even the dtype of an empty result is unchanged.
    """
    if frame.empty:
        return frame.groupby('case_id', sort=False).activity.agg(tuple)
    codes, cases = pd.factorize(frame.case_id, sort=False)
    order = np.argsort(codes, kind='stable')
    activities = frame.activity.to_numpy(dtype=object)[order]
    bounds = np.flatnonzero(np.diff(codes[order])) + 1
    values = [tuple(part) for part in np.split(activities, bounds)]
    return pd.Series(values, index=pd.Index(cases, name='case_id'), name='activity', dtype=object)


_sequences = case_sequences


def _variant_lookup(ordered):
    """Activity sequence -> (variant_id, variant_pooled), taken from the input traces."""
    ids = ordered.drop_duplicates('case_id').set_index('case_id')[['variant_id', 'variant_pooled']]
    table = ids.join(_sequences(ordered).rename('sequence')).drop_duplicates('sequence')
    return dict(zip(table.sequence, zip(table.variant_id, table.variant_pooled)))


def _rederive(frame, lookup):
    """Positions, gaps, variants and completion follow from the new trace (same formulas as `build_cohort`)."""
    grouped = frame.groupby('case_id', sort=False)
    frame['pos'] = (grouped.cumcount() + 1).astype('int64')
    frame['gap_hours'] = (frame.ts - grouped.ts.shift()).dt.total_seconds() / 3600
    variants = _sequences(frame).map(lambda seq: lookup.get(seq, (NEW_VARIANT_ID, NEW_VARIANT_ID)))
    frame['variant_id'] = frame.case_id.map(variants.str[0])
    frame['variant_pooled'] = frame.case_id.map(variants.str[1])
    frame['is_complete'] = frame.case_id.map(grouped.activity.last().eq(COMPLETION_ACTIVITY)).astype(bool)
    return frame


def _replace_cases(ordered, changed_cases, new_rows):
    """Keep unaffected rows bit-identical; swap in re-derived rows of affected cases."""
    new_rows = _rederive(new_rows.reset_index(drop=True), _variant_lookup(ordered))
    kept = ordered.loc[~ordered.case_id.isin(changed_cases)]
    out = pd.concat([kept, new_rows[TRACE_COLUMNS]], ignore_index=True)
    return out.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)[TRACE_COLUMNS]


def _ids(cases):
    return tuple(sorted(map(str, cases)))


# --- O1 ------------------------------------------------------------------------------------------------------------
def relation_mask(traces, source, target):
    """Boolean per row of the ordered table: this event is the `target` end of a directly-follows `source`→`target`."""
    previous = traces.groupby('case_id', sort=False).activity.shift()
    return previous.eq(source).to_numpy() & traces.activity.eq(target).to_numpy()


def scale_gap(traces, relation, r):
    """O1: every gap g_k on relation a→b becomes round_half_even(g_k·(1+r)) ns; t'_k = t'_{k−1} + g'_k.

    Returns `(new_traces, affected_case_ids)`. Deterministic: every case containing a→b is affected. r = 0 or an
    absent relation returns an identical copy and no affected case. r ∉ [−0.5, 0] raises ValueError.
    """
    source, target = check_relation(relation)
    r = check_relative_change(r)
    ordered = _ordered(traces)
    mask = relation_mask(ordered, source, target)
    if r == 0 or not mask.any():
        return ordered, ()
    case_codes = pd.factorize(ordered.case_id)[0]
    first = np.r_[True, case_codes[1:] != case_codes[:-1]]
    ns = _ns(ordered.ts)
    gaps = np.diff(ns, prepend=ns[0])
    gaps[first] = 0
    scaled = gaps.copy()
    # np.rint rounds half to even; the product is formed in float64 exactly as in gap_scenario.scaled_templates.
    scaled[mask] = np.rint(gaps[mask].astype(np.float64) * (1.0 + r)).astype(np.int64)
    starts = pd.Series(ns).groupby(case_codes).transform('first').to_numpy()
    new_ns = starts + pd.Series(scaled).groupby(case_codes).cumsum().to_numpy()
    changed_cases = ordered.case_id[mask].unique()
    rows = ordered.case_id.isin(changed_cases).to_numpy()
    new_rows = ordered.loc[rows].copy()
    new_rows['ts'] = _to_ts(new_ns[rows], new_rows.index)
    return _replace_cases(ordered, changed_cases, new_rows), _ids(changed_cases)


# --- O2 ------------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=200_000)
def case_uniform(case_id, seed=SELECTION_SEED):
    """u_c: first `random()` of default_rng(SeedSequence([seed, h_c])), h_c = first 8 bytes (big-endian) of
    sha256(UTF-8 case id). Independent of s and of the cohort, so affected sets are nested in s."""
    check_seed(seed)
    h = int.from_bytes(hashlib.sha256(str(case_id).encode('utf-8')).digest()[:8], 'big')
    return float(np.random.default_rng(np.random.SeedSequence([seed, h])).random())


def rework_selection(traces, target, s, seed=SELECTION_SEED):
    """One row per eligible case (X at first position i and last position j > i) with u_c and the selection flag.

    Columns: case_id, first_pos (i), last_pos (j), t_first, t_last (of X), removable_days (t_j − t_i), u, affected.
    """
    s = check_share(s)
    check_seed(seed)
    ordered = _ordered(traces)
    hits = ordered.loc[ordered.activity.eq(target), ['case_id', 'pos', 'ts']]
    span = hits.groupby('case_id', sort=True).agg(first_pos=('pos', 'min'), last_pos=('pos', 'max'),
                                                   t_first=('ts', 'first'), t_last=('ts', 'last'))
    span = span.loc[span.last_pos > span.first_pos].reset_index()
    span['removable_days'] = (span.t_last - span.t_first).dt.total_seconds() / 86_400
    span['u'] = [case_uniform(c, seed) for c in span.case_id]
    span['affected'] = span.u < s
    return span


def remove_rework(traces, target, s, seed=SELECTION_SEED):
    """O2: in affected cases remove e_{i+1}..e_j and shift every later event by −(t_j − t_i).

    Returns `(new_traces, affected_case_ids)`. Later events keep their own gaps; if j = n the case ends at t_i.
    s = 0 or no eligible case returns an identical copy and no affected case.
    """
    s = check_share(s)
    check_seed(seed)
    ordered = _ordered(traces)
    if s == 0:
        return ordered, ()
    selection = rework_selection(ordered, target, s, seed)
    selection = selection.loc[selection.affected]
    if selection.empty:
        return ordered, ()
    rows = ordered.loc[ordered.case_id.isin(selection.case_id)].merge(
        selection[['case_id', 'first_pos', 'last_pos', 't_first', 't_last']], on='case_id', how='left')
    keep = (rows.pos <= rows.first_pos) | (rows.pos > rows.last_pos)
    shift = _ns(rows.t_last) - _ns(rows.t_first)
    ns = _ns(rows.ts) - np.where(rows.pos > rows.last_pos, shift, 0)
    rows['ts'] = _to_ts(ns, rows.index)
    changed = selection.case_id.to_numpy()
    return _replace_cases(ordered, changed, rows.loc[keep, TRACE_COLUMNS].copy()), _ids(changed)


# --- O3 ------------------------------------------------------------------------------------------------------------
def skip_activity(traces, activity, *args, **kwargs):
    """O3 stub: not implemented by design (protocol §5); always `not_executable('no_operator')`."""
    return not_executable('no_operator', O3_ID, 'O3 skip_activity is a stub and is never executable')


# --- callable operators for trace_replay.replay (traces -> traces) -----------------------------------------------------
@dataclass(frozen=True)
class ScaleGap:
    source: str
    target: str
    relative_change: float
    operator_id: str = O1_ID

    def __post_init__(self):
        check_relation((self.source, self.target))
        check_relative_change(self.relative_change)

    def apply(self, traces):
        return scale_gap(traces, (self.source, self.target), self.relative_change)

    def __call__(self, traces):
        return self.apply(traces)[0]

    def describe(self):
        return asdict(self) | {'version': OPERATORS_VERSION, 'relation': f'{self.source} -> {self.target}'}


@dataclass(frozen=True)
class RemoveRework:
    target: str
    share: float
    seed: int = SELECTION_SEED
    operator_id: str = O2_ID

    def __post_init__(self):
        check_share(self.share)
        check_seed(self.seed)

    def apply(self, traces):
        return remove_rework(traces, self.target, self.share, self.seed)

    def __call__(self, traces):
        return self.apply(traces)[0]

    def describe(self):
        return asdict(self) | {'version': OPERATORS_VERSION, 'assumption': O2_ASSUMPTION,
                               'selection': 'u_c keyed by (seed, sha256(case id)); affected iff eligible and u_c < s'}
