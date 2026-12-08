"""Execute a validated Pathway Change Program on a trace table (counterfactual replay, no queueing).

Selected cases are rewritten step by step; every other case stays bit-identical. Positions, gaps, variants and
completion of changed cases are re-derived with the same helpers as the O1/O2 operators (`change_operators`).

Timing rules (all deterministic, no free random numbers):
  * a case's "speed quantile" q is the rank of its ORIGINAL total duration among the pool cases' durations, so a slow
    case stays slow when a gap is drawn from data;
  * observed timings take the q-quantile of the real gaps of that relation in the POOL (earlier period only);
  * assumed timings use the plan's value_hours, or a sweep value;
  * shares (adoption, CUT_LOOP, PROB) use the keyed uniform number u_c of `change_operators.case_uniform`, so the
    affected set is nested in the share and CUT_LOOP reproduces O2 exactly.

If a step cannot be applied to one case (e.g. too few real cases for its local neighbourhood), that case keeps its
trace for that step and the reason is counted in `step_info`; nothing is invented silently.

Modes (`run_plan`): 'preview' replays the EARLIER period (for modifying a plan); 'evaluation' replays the LATER period
and refuses a plan that is not locked. Pools always come from the earlier period.
"""
from dataclasses import dataclass, field
import itertools

import numpy as np
import pandas as pd

from smartbpm.pathway.profile import DEFAULT_N_MIN, LogProfile
from smartbpm.pathway.validator import MAGNITUDE_FIELDS, validate_plan
from smartbpm.simulation.change_operators import SELECTION_SEED, _ns, _ordered, _replace_cases, _to_ts, case_uniform
from smartbpm.simulation.replay_cohort import TRACE_COLUMNS

EXECUTOR_VERSION = 'pcp-executor-1.0'
HOUR_NS = 3_600 * 10**9
ADOPTION_SEED = 7_100_001          # adoption share of the case selector (independent of the CUT_LOOP/O2 seed)
PROB_SEED = 7_100_002              # PROB step
SIMULATED_RESOURCE = 'SIMULATED'
EXAMPLE_CASES = 3
EVENT_GUARDRAILS = ('events_per_case_mean', 'events_per_case_p90')


class PlanInvalid(ValueError):
    def __init__(self, report):
        super().__init__('The plan did not pass validation; it was not simulated.')
        self.report = report


class PlanNotLocked(PermissionError):
    pass


# --- pools from the earlier period --------------------------------------------------------------------------------
class PathwayPool:
    """Empirical timings from the earlier/training period: relation gaps, case durations, path suffixes."""

    def __init__(self, traces, n_min=DEFAULT_N_MIN):
        ordered = _ordered(traces)
        self.n_min = n_min
        previous = ordered.groupby('case_id', sort=False).activity.shift()
        frame = pd.DataFrame({'a': previous, 'b': ordered.activity, 'g': ordered.gap_hours}).dropna()
        self.edges = {key: np.sort(part.g.to_numpy(dtype=float)) for key, part in frame.groupby(['a', 'b'], sort=False)}
        ns = _ns(ordered.ts)
        acts, res = ordered.activity.to_numpy(dtype=object), ordered.resource.to_numpy(dtype=object)
        self.cases = [(tuple(acts[idx]), tuple(res[idx]), ns[idx])
                      for idx in ordered.groupby('case_id', sort=True).indices.values()]
        self.durations = np.sort([(t[-1] - t[0]) / HOUR_NS for _, _, t in self.cases])
        self._donors = {}

    def quantile_of(self, duration_hours):
        if not len(self.durations):
            return .5
        return float(np.clip(np.searchsorted(self.durations, duration_hours, 'right') / len(self.durations), 0, 1))

    def edge_value(self, a, b, q):
        pool = self.edges.get((a, b))
        if pool is None or len(pool) < self.n_min:
            return None
        return float(np.quantile(pool, q))

    def _suffixes(self, key, accept):
        if key not in self._donors:
            found = []
            for acts, res, ts in self.cases:
                if key[1] in acts:
                    i = acts.index(key[1])
                    if accept(acts, i):
                        found.append(((ts[-1] - ts[i]), acts[i + 1:], res[i + 1:], np.diff(ts[i:])))
            found.sort(key=lambda d: d[0])
            self._donors[key] = found
        return self._donors[key]

    def reroute_donors(self, from_activity, path):
        path = tuple(path)
        return self._suffixes(('reroute', from_activity, path), lambda acts, i: acts[i:] == path)

    def prob_donors(self, source, target, takes):
        return self._suffixes(('prob', source, target, takes),
                              lambda acts, i: i + 1 < len(acts) and (acts[i + 1] == target) == takes)

    def pick(self, donors, q):
        if len(donors) < self.n_min:
            return None
        return donors[min(len(donors) - 1, int(round(q * (len(donors) - 1))))]


# --- one case -----------------------------------------------------------------------------------------------------
@dataclass
class _Case:
    case_id: object
    acts: list
    res: list
    ts: list
    q: float

    def copy(self):
        return _Case(self.case_id, list(self.acts), list(self.res), list(self.ts), self.q)

    def shift(self, start, delta):
        for k in range(start, len(self.ts)):
            self.ts[k] += delta


def _hours_ns(hours):
    return int(np.rint(float(hours) * HOUR_NS))


def _remove(case, step, pool, value):
    target, changed = step['activity'], False
    while True:
        hits = [i for i, a in enumerate(case.acts) if a == target and i > 0]
        if not hits:
            return 'changed' if changed else ('start_event' if target in case.acts else 'not_applicable')
        i = hits[0]
        if i == len(case.acts) - 1:
            del case.acts[i], case.res[i], case.ts[i]
        else:
            p, n = case.acts[i - 1], case.acts[i + 1]
            gap = value if step['timing_source'] == 'assumed' else pool.edge_value(p, n, case.q)
            if gap is None:
                return 'pool_too_small'
            delta = (case.ts[i - 1] + _hours_ns(gap)) - case.ts[i + 1]
            del case.acts[i], case.res[i], case.ts[i]
            case.shift(i, delta)
        changed = True


def _insert(case, step, pool, value):
    if step['after'] not in case.acts:
        return 'not_applicable'
    i = case.acts.index(step['after'])
    gap = value if step['timing_source'] == 'assumed' else pool.edge_value(step['after'], step['activity'], case.q)
    if gap is None:
        return 'pool_too_small'
    d = _hours_ns(gap)
    case.acts.insert(i + 1, step['activity'])
    case.res.insert(i + 1, SIMULATED_RESOURCE)
    case.ts.insert(i + 1, case.ts[i] + d)
    case.shift(i + 2, d)
    return 'changed'


def _scale_gap(case, step):
    a, b, r = step['source'], step['target'], step['relative_change']
    ts = np.asarray(case.ts, dtype=np.int64)
    gaps = np.diff(ts, prepend=ts[0])
    gaps[0] = 0
    mask = np.array([k > 0 and case.acts[k - 1] == a and case.acts[k] == b for k in range(len(ts))])
    if not mask.any() or r == 0:
        return 'not_applicable'
    gaps[mask] = np.rint(gaps[mask].astype(np.float64) * (1.0 + r)).astype(np.int64)   # same formula as O1
    case.ts = list(ts[0] + np.cumsum(gaps))
    return 'changed'


def _cut_loop(case, step):
    hits = [i for i, a in enumerate(case.acts) if a == step['activity']]
    if len(hits) < 2:
        return 'not_applicable'
    if not case_uniform(case.case_id, SELECTION_SEED) < step['share']:
        return 'not_selected'
    i, j = hits[0], hits[-1]
    shift = case.ts[j] - case.ts[i]                                    # same rule as O2
    del case.acts[i + 1:j + 1], case.res[i + 1:j + 1], case.ts[i + 1:j + 1]
    case.shift(i + 1, -shift)
    return 'changed'


def _pairs(case, first, second):
    return [k for k in range(1, len(case.acts) - 1) if case.acts[k] == first and case.acts[k + 1] == second]


def _parallel(case, step):
    hits = _pairs(case, step['first'], step['second'])
    if not hits:
        return 'not_applicable'
    for k in hits:
        saving = min(case.ts[k] - case.ts[k - 1], case.ts[k + 1] - case.ts[k])
        case.shift(k + 1, -saving)
    return 'changed'


def _reorder(case, step, pool):
    first, second = step['first'], step['second']
    hits = _pairs(case, first, second)
    if not hits:
        return 'not_applicable'
    k = hits[0]
    g_ps = pool.edge_value(case.acts[k - 1], second, case.q)
    g_sf = pool.edge_value(second, first, case.q)
    if g_ps is None or g_sf is None:
        return 'pool_too_small'
    rest = case.ts[k + 2] - case.ts[k + 1] if k + 2 < len(case.ts) else None
    old_next = case.ts[k + 2] if rest is not None else None
    t_second = case.ts[k - 1] + _hours_ns(g_ps)
    t_first = t_second + _hours_ns(g_sf)
    case.acts[k], case.acts[k + 1] = second, first
    case.res[k], case.res[k + 1] = case.res[k + 1], case.res[k]
    case.ts[k], case.ts[k + 1] = t_second, t_first
    if rest is not None:
        case.shift(k + 2, (t_first + rest) - old_next)
    return 'changed'


def _replace_suffix(case, i, donor):
    _, acts, res, gaps = donor
    case.acts = case.acts[:i + 1] + list(acts)
    case.res = case.res[:i + 1] + list(res)
    case.ts = case.ts[:i + 1] + list(case.ts[i] + np.cumsum(gaps).astype(np.int64))


def _reroute(case, step, pool):
    start = step['from_activity']
    if start not in case.acts:
        return 'not_applicable'
    i = case.acts.index(start)
    if tuple(case.acts[i:]) == tuple(step['to_path']):
        return 'not_applicable'
    donor = pool.pick(pool.reroute_donors(start, step['to_path']), case.q)
    if donor is None:
        return 'pool_too_small'
    _replace_suffix(case, i, donor)
    return 'changed'


def _prob(case, step, pool, fraction):
    a, b, rc = step['source'], step['target'], step['relative_change']
    if a not in case.acts:
        return 'not_applicable'
    i = case.acts.index(a)
    if i + 1 >= len(case.acts):
        return 'not_applicable'
    takes = case.acts[i + 1] == b
    if (rc < 0) != takes or rc == 0:
        return 'not_applicable'
    if not case_uniform(case.case_id, PROB_SEED) < (-rc if rc < 0 else fraction):
        return 'not_selected'
    donor = pool.pick(pool.prob_donors(a, b, takes=not takes), case.q)
    if donor is None:
        return 'pool_too_small'
    _replace_suffix(case, i, donor)
    return 'changed'


# --- whole plan ---------------------------------------------------------------------------------------------------
@dataclass
class PlanRun:
    traces: pd.DataFrame = field(repr=False)
    affected: tuple
    step_info: list
    overrides: dict
    version: str = EXECUTOR_VERSION


def _step_values(plan, overrides):
    return [overrides.get(i, step.get('value_hours')) for i, step in enumerate(plan['steps'])]


def _selected_ids(ordered, plan, case_attributes, ml_flagged, n_min):
    selector = plan['case_selector']
    profile = LogProfile.from_traces(ordered, case_attributes=case_attributes, ml_flagged=ml_flagged, n_min=n_min)
    mask = profile.selector_mask(selector)
    share = selector['adoption_share']
    ids = [c for c in mask[mask].index]
    if share < 1:
        ids = [c for c in ids if case_uniform(c, ADOPTION_SEED) < share]
    return set(map(str, ids))


def _prob_fractions(cases, plan, overrides=None):
    """For PROB steps with a positive change: the share of non-takers to switch so takers grow by relative_change."""
    out = {}
    for i, step in enumerate(plan['steps']):
        change = (overrides or {}).get(i, step['relative_change']) if step['op'] == 'PROB' else 0
        if step['op'] != 'PROB' or change <= 0:
            continue
        takers = others = 0
        for c in cases:
            if step['source'] in c.acts:
                k = c.acts.index(step['source'])
                if k + 1 < len(c.acts):
                    if c.acts[k + 1] == step['target']:
                        takers += 1
                    else:
                        others += 1
        out[i] = min(1.0, change * takers / others) if others else 0.0
    return out


def execute_plan(traces, plan, pool, *, overrides=None, case_attributes=None, ml_flagged=None):
    """Apply `plan` to the selected cases of `traces`. Returns a PlanRun (never mutates `traces`)."""
    overrides = dict(overrides or {})
    ordered = _ordered(traces)
    if not plan['steps']:
        return PlanRun(ordered, (), [], overrides)
    selected = _selected_ids(ordered, plan, case_attributes, ml_flagged, pool.n_min)
    values = _step_values(plan, overrides)
    ns = _ns(ordered.ts)
    groups = ordered.groupby('case_id', sort=False)
    cases = []
    for case_id, idx in groups.indices.items():
        if str(case_id) not in selected:
            continue
        t = [int(x) for x in ns[idx]]
        cases.append(_Case(case_id, list(ordered.activity.to_numpy()[idx]), list(ordered.resource.to_numpy()[idx]), t,
                           pool.quantile_of((t[-1] - t[0]) / HOUR_NS)))
    fractions = _prob_fractions(cases, plan, overrides)
    info = [{'step': i, 'op': s['op'], 'changed': 0, 'not_applicable': 0, 'not_selected': 0, 'skipped': {}}
            for i, s in enumerate(plan['steps'])]
    changed_ids, new_cases = [], []
    for case in cases:
        original, current = case.copy(), case
        for i, step in enumerate(plan['steps']):
            trial = current.copy()
            op = step['op']
            if op in MAGNITUDE_FIELDS and i in overrides:
                step = {**step, MAGNITUDE_FIELDS[op]: overrides[i]}
            if op == 'REMOVE':
                status = _remove(trial, step, pool, values[i])
            elif op == 'INSERT':
                status = _insert(trial, step, pool, values[i])
            elif op == 'SCALE_GAP':
                status = _scale_gap(trial, step)
            elif op == 'CUT_LOOP':
                status = _cut_loop(trial, step)
            elif op == 'PARALLEL':
                status = _parallel(trial, step)
            elif op == 'REORDER':
                status = _reorder(trial, step, pool)
            elif op == 'REROUTE':
                status = _reroute(trial, step, pool)
            elif op == 'PROB':
                status = _prob(trial, step, pool, fractions.get(i, 0.0))
            else:
                raise ValueError(f'unknown op {op}')
            if status == 'changed':
                current = trial
                info[i]['changed'] += 1
            elif status in ('not_applicable', 'not_selected'):
                info[i][status] += 1
            else:
                info[i]['skipped'][status] = info[i]['skipped'].get(status, 0) + 1
        if current.acts != original.acts or current.ts != original.ts:
            changed_ids.append(case.case_id)
            new_cases.append(current)
    if not changed_ids:
        return PlanRun(ordered, (), info, overrides)
    static = ordered.drop_duplicates('case_id').set_index('case_id')
    rows = []
    for c in new_cases:
        s = static.loc[c.case_id]
        for act, res, t in zip(c.acts, c.res, c.ts):
            rows.append({'case_id': c.case_id, 'pos': 0, 'activity': act, 'resource': res, 'ts': t, 'gap_hours': np.nan,
                         'variant_id': '', 'variant_pooled': '', 'path_group': s.path_group, 'start_ts': s.start_ts,
                         'is_complete': False, 'design_weight': s.design_weight})
    new_rows = pd.DataFrame(rows)
    new_rows['ts'] = _to_ts(new_rows.ts.to_numpy(dtype=np.int64), new_rows.index)
    new_rows = new_rows.sort_values(['case_id', 'ts'], kind='stable')
    out = _replace_cases(ordered, changed_ids, new_rows[TRACE_COLUMNS])
    return PlanRun(out, tuple(sorted(map(str, changed_ids))), info, overrides)


def sweep_points(plan):
    """Base point (every assumed value as stated) plus one-at-a-time points for each other sweep value."""
    points = [{'label': 'as stated', 'overrides': {}}]
    for i, step in enumerate(plan['steps']):
        field = MAGNITUDE_FIELDS.get(step['op'])
        if field:
            for v in step.get('sweep_values') or []:
                if v != step[field]:
                    points.append({'label': f'step {i + 1} ({step["op"]}) {field} = {v:g}', 'overrides': {i: v}})
        if step.get('timing_source') == 'assumed':
            for v in step.get('sweep_hours') or []:
                if v != step.get('value_hours'):
                    points.append({'label': f'step {i + 1} ({step["op"]} {step.get("activity", "")}) = {v:g} h',
                                   'overrides': {i: v}})
    return points


def example_cases(before, after, affected, k=EXAMPLE_CASES):
    """Up to k affected cases with their trace before and after (activity, ISO timestamp)."""
    out = []
    for case_id in list(affected)[:k]:
        pick = lambda t: [(a, ts.isoformat()) for a, ts in zip(t.activity, t.ts)]
        out.append({'case_id': case_id,
                    'before': pick(before.loc[before.case_id.astype(str) == case_id]),
                    'after': pick(after.loc[after.case_id.astype(str) == case_id])})
    return out


def run_plan(plan, *, mode, earlier_traces, later_traces=None, locked=False, case_attributes=None, ml_flagged=None,
             n_min=DEFAULT_N_MIN, bootstrap_replications=None):
    """Validate, then replay the plan for every sweep point and compare with the baseline of the same cases.

    mode='preview' -> earlier period (for modifying); mode='evaluation' -> later period, only for a locked plan.
    """
    from smartbpm.simulation.replay_evaluation import comparison_rows, paired_bootstrap, verdict
    from smartbpm.simulation.replay_metrics import compute_kpis
    from smartbpm.simulation.replay_parameters import BOOTSTRAP_REPLICATIONS
    if mode not in ('preview', 'evaluation'):
        raise ValueError("mode must be 'preview' or 'evaluation'")
    if mode == 'evaluation' and not locked:
        raise PlanNotLocked('Evaluation on the later period needs a locked plan. Lock it first.')
    profile = LogProfile.from_traces(earlier_traces, case_attributes=case_attributes, ml_flagged=ml_flagged,
                                     n_min=n_min)
    report = validate_plan(plan, profile)
    if not report.valid:
        raise PlanInvalid(report)
    target = earlier_traces if mode == 'preview' else later_traces
    if target is None:
        raise ValueError('later_traces are required for evaluation')
    pool = PathwayPool(earlier_traces, n_min)
    baseline = _ordered(target)
    base_kpis = compute_kpis(baseline, include_series=False)
    reps = BOOTSTRAP_REPLICATIONS if bootstrap_replications is None else bootstrap_replications
    points = []
    for point in sweep_points(plan):
        run = execute_plan(baseline, plan, pool, overrides=point['overrides'], case_attributes=case_attributes,
                           ml_flagged=ml_flagged)
        kpis = compute_kpis(run.traces, include_series=False)
        boot = paired_bootstrap(baseline, run.traces, replications=reps)
        rows = comparison_rows(boot, base_kpis, kpis)
        added = run.traces.resource.eq(SIMULATED_RESOURCE)
        if added.any():
            # Steps the plan deliberately adds are reported on their own line ("added steps") and do not count as
            # extra events in the events-per-case guardrail; everything else (rework, cycle time) uses the full trace.
            plain = run.traces.loc[~added]
            plain_rows = {r['metric']: r for r in comparison_rows(
                paired_bootstrap(baseline, plain, replications=reps), base_kpis, compute_kpis(plain, include_series=False))}
            rows = [plain_rows[r['metric']] if r['metric'] in EVENT_GUARDRAILS else r for r in rows]
        result = {'label': point['label'], 'overrides': point['overrides'], 'affected_cases': len(run.affected),
                  'added_steps_total': int(added.sum()),
                  'added_steps_per_affected_case': float(added.sum() / len(run.affected)) if run.affected else 0.0,
                  'step_info': run.step_info, 'rows': rows}
        if reps:
            result['verdict'] = verdict(rows, len(plan['steps']))
            if added.any():
                result['verdict']['caution'] = (f'The plan adds {result["added_steps_per_affected_case"]:.2g} new '
                                                'step(s) per affected case: extra work that the log cannot cost.')
        if not points:
            result['examples'] = example_cases(baseline, run.traces, run.affected)
        points.append(result)
    return {'mode': mode, 'locked': locked, 'version': EXECUTOR_VERSION, 'validation': report.to_dict(),
            'n_cases': int(baseline.case_id.nunique()), 'baseline_kpis': {k: base_kpis[k] for k in
                                                                          ('cycle_time_mean_days', 'share_long_running',
                                                                           'events_per_case_mean', 'rework_rate')},
            'points': points}
