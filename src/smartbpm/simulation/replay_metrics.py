"""KPIs of a replayed trace table (docs/simulation/SIMULATION_PROTOCOL.md §3).

Every KPI is computed from completion timestamps only. Gaps are ELAPSED time (waiting + processing).
Activity execution time and resource utilisation are not measurable from this log and are reported as such.
Case weights (`design_weight`) are 1 for full cohorts; a stratified sample carries N_h / n_h.
"""
import numpy as np
import pandas as pd

from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS, weighted_quantile
from smartbpm.simulation.replay_cohort import COMPLETION_ACTIVITY

METRICS_VERSION = 'replay-metrics-1.0'
DAY_SECONDS = 86_400
WEEK_NS = 7 * DAY_SECONDS * 10**9
COMPLETION_WINDOWS_DAYS = (7, 14, 30)
NO_ROLE = '(no role in label)'
PRIMARY_KPIS = ('cycle_time_mean_days', 'share_long_running')
GUARDRAIL_KPIS = ('events_per_case_mean', 'events_per_case_p90', 'rework_rate')
NOT_MEASURABLE = {
    'activity_execution_time': 'Not measurable: the log records completion timestamps only (no start events).',
    'resource_utilisation': 'Not measurable: no capacities or calendars; only 2 resource values (STAFF MEMBER, SYSTEM).',
}
WIP_DEFINITION = 'Open on [t_first, t_last); L = integral of open cases / window length; L = lambda*W.'
QUANTILES = 'Linear interpolation (NumPy default) for equal weights; exact inverse-CDF weighted quantile otherwise.'


def role_of(activity):
    """Role named in the label: the text after the last ' by '; labels without one have no role."""
    return activity.rsplit(' by ', 1)[1] if ' by ' in activity else NO_ROLE


def _quantile(values, weights, q):
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if np.all(weights == weights[0]):
        return float(np.quantile(values, q))
    return weighted_quantile(values, weights, q)


def _mean(values, weights):
    return float(np.average(np.asarray(values, dtype=float), weights=np.asarray(weights, dtype=float)))


def case_table(traces):
    """One row per case: start, end, cycle days, events, rework flag, completion flag, weight, variant."""
    grouped = traces.groupby('case_id', sort=True)
    cases = grouped.agg(start=('ts', 'first'), end=('ts', 'last'), n_events=('pos', 'size'),
                        last_activity=('activity', 'last'), weight=('design_weight', 'first'),
                        variant=('variant_pooled', 'first'))
    cases['cycle_days'] = (cases.end - cases.start).dt.total_seconds() / DAY_SECONDS
    repeated = traces.groupby(['case_id', 'activity'], sort=False).size().gt(1).groupby(level=0).any()
    cases['has_rework'] = repeated.reindex(cases.index, fill_value=False).astype(bool)
    cases['is_complete'] = cases.last_activity.eq(COMPLETION_ACTIVITY)
    return cases


def wip(cases):
    """Time-averaged open cases L over the cohort window, by an event sweep, plus the Little's law check.

    A case is open on [t_first, t_last). L = (1/T) ∫ N(t) dt with T = max t_last − min t_first.
    Little's law for this closed window: L = λ·W with λ = (weighted) cases / T and W = mean cycle time.
    """
    start = cases.start.astype('int64').to_numpy()
    end = cases.end.astype('int64').to_numpy()
    weight = cases.weight.to_numpy(dtype=float)
    window_start, window_end = int(start.min()), int(end.max())
    horizon = window_end - window_start
    if horizon <= 0:
        return {'time_avg': None, 'lambda_per_day': None, 'mean_cycle_days': 0.0, 'little_lambda_w': None,
                'relative_error': None, 'window_days': 0.0, 'definition': WIP_DEFINITION}
    times = np.concatenate([start, end])
    deltas = np.concatenate([weight, -weight])
    order = np.lexsort((deltas, times))  # ends before starts at equal times; open interval is [start, end)
    times, deltas = times[order], deltas[order]
    open_cases = np.cumsum(deltas)[:-1]
    area_ns = float(np.sum(open_cases * np.diff(times).astype(float)))
    horizon_days = horizon / (DAY_SECONDS * 1e9)
    level = area_ns / horizon
    arrival_rate = weight.sum() / horizon_days
    mean_cycle = _mean(cases.cycle_days, weight)
    little = arrival_rate * mean_cycle
    return {'time_avg': level, 'lambda_per_day': arrival_rate, 'mean_cycle_days': mean_cycle,
            'little_lambda_w': little, 'relative_error': abs(level - little) / little if little else 0.0,
            'window_start': pd.Timestamp(window_start, tz='UTC').isoformat(),
            'window_end': pd.Timestamp(window_end, tz='UTC').isoformat(), 'window_days': horizon_days,
            'definition': WIP_DEFINITION}


def weekly_completions(cases, include_series=True):
    """Completed cases per UTC ISO week (Monday 00:00) of t_last; empty weeks in the window count as 0."""
    def week(stamps):
        stamps = stamps.dt.tz_convert('UTC')
        return stamps.dt.normalize() - pd.to_timedelta(stamps.dt.weekday, unit='D')
    first, last = week(cases.start).min(), week(cases.end).max()
    weeks = pd.date_range(first, last, freq='7D')
    done = cases.loc[cases.is_complete]
    counts = done.weight.groupby(week(done.end)).sum().reindex(weeks, fill_value=0.0)
    result = {'n_weeks': len(weeks), 'mean': float(counts.mean()), 'median': float(counts.median()),
              'min': float(counts.min()), 'max': float(counts.max()),
              'definition': 'Completed cases (last activity Payment Handled) per UTC ISO week of the last event'}
    if include_series:
        result['series'] = {stamp.date().isoformat(): float(value) for stamp, value in counts.items()}
    return result


def elapsed_gaps(traces):
    """Elapsed gap (hours) per directly-follows relation a→b: occurrences, cases, mean, median, p90."""
    ordered = traces.sort_values(['case_id', 'pos'], kind='stable')
    source = ordered.groupby('case_id', sort=False).activity.shift()
    pairs = ordered.assign(source=source).loc[source.notna()]
    rows = []
    for (a, b), group in pairs.groupby(['source', 'activity'], sort=True):
        hours, weight = group.gap_hours.to_numpy(dtype=float), group.design_weight.to_numpy(dtype=float)
        rows.append({'source': a, 'target': b, 'occurrences': int(len(group)), 'cases': int(group.case_id.nunique()),
                     'mean_hours': _mean(hours, weight), 'median_hours': _quantile(hours, weight, .5),
                     'p90_hours': _quantile(hours, weight, .9)})
    return rows


def compute_kpis(traces, *, threshold_days=LONG_RUNNING_THRESHOLD_DAYS, include_series=True):
    """All measurable KPIs of plan §3 for one replayed arm."""
    if traces.empty:
        raise ValueError('Cannot compute KPIs of an empty trace table')
    cases = case_table(traces)
    w = cases.weight.to_numpy(dtype=float)
    cycle = cases.cycle_days.to_numpy(dtype=float)
    events = cases.n_events.to_numpy(dtype=float)
    event_weight = traces.design_weight.to_numpy(dtype=float)
    roles = traces.activity.map(role_of)
    workload = pd.Series(event_weight).groupby(roles.to_numpy()).sum().sort_index()
    variants = cases.weight.groupby(cases.variant).sum() / w.sum()
    kpis = {
        'n_cases': int(len(cases)), 'n_events': int(len(traces)), 'weighted_n_cases': float(w.sum()),
        'cycle_time_mean_days': _mean(cycle, w),
        'cycle_time_median_days': _quantile(cycle, w, .5),
        'cycle_time_p90_days': _quantile(cycle, w, .9),
        'cycle_time_p95_days': _quantile(cycle, w, .95),
        'share_long_running': _mean(cycle > threshold_days, w),
        'long_running_threshold_days': threshold_days,
        'events_per_case_mean': _mean(events, w),
        'events_per_case_p90': _quantile(events, w, .9),
        'rework_rate': _mean(cases.has_rework, w),
        'completed_share': _mean(cases.is_complete, w),
        **{f'completed_within_{d}d': _mean(cases.is_complete & (cases.cycle_days <= d), w)
           for d in COMPLETION_WINDOWS_DAYS},
        'wip': wip(cases),
        'weekly_completions': weekly_completions(cases, include_series),
        'workload_by_role': {role: float(n) for role, n in workload.items()},
        'elapsed_gap_hours': elapsed_gaps(traces),
        'variant_shares': {v: float(s) for v, s in variants.sort_index().items()},
        'not_measurable': NOT_MEASURABLE,
        'quantile_definition': QUANTILES,
        'metrics_version': METRICS_VERSION,
    }
    kpis['primary'] = {k: kpis[k] for k in PRIMARY_KPIS}
    kpis['guardrails'] = {k: kpis[k] for k in GUARDRAIL_KPIS}
    return kpis


def target_rework_rate(traces, activity):
    """Share of (weighted) cases in which `activity` occurs at least twice."""
    counts = traces.loc[traces.activity.eq(activity)].groupby('case_id').size()
    cases = traces.drop_duplicates('case_id').set_index('case_id').design_weight
    flags = counts.reindex(cases.index, fill_value=0).gt(1)
    return _mean(flags, cases)
