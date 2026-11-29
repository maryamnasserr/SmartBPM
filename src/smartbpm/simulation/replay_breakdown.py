"""Per-path breakdown of a current vs AI-recommended replay (presentation-free, testable without Streamlit).

Everything here READS results of the existing engine: the two arms come from `trace_replay.replay` (baseline) and
`replay_evaluation.run_arm` (the same approved change operators, same composition order), and the comparison rows
come from `replay_evaluation.run_comparison`. Nothing here changes a trace, an operator or the approval gate.

- `path_table` / `quick_picks`: the variant catalogue as a readable table and the page's quick selections.
- `recommendation_verdict`: the page's four-label verdict on the bootstrap rows (materiality + guardrails).
- `per_path`, `weighted_estimate`: per-path effect (rare paths pooled) and the estimate re-weighted to real path shares.
- `path_changes`, `example_case`: which cases changed path, and one recorded vs replayed case per path.
"""
import json

import pandas as pd

from smartbpm.simulation.replay_cohort import RARE_VARIANT_ID, RARE_VARIANT_MIN_CASES
from smartbpm.simulation.replay_evaluation import MATERIALITY, run_arm
from smartbpm.simulation.replay_selection import plain_path, select_cases
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS
from smartbpm.simulation.trace_replay import replay

BREAKDOWN_VERSION = 'replay-breakdown-1.0'
RARE_LABEL = 'Rare paths'
NEW_PATH = 'new path (not recorded in the log)'
SLOW_MIN_CASES = 30
TOP_N = 5
PICKS = ('All paths', f'{TOP_N} most common paths', 'Paths with rework',
         f'Slow paths (mean > {LONG_RUNNING_THRESHOLD_DAYS:.1f} days, ≥ {SLOW_MIN_CASES} cases)')
GUARDRAILS = ('cycle_time_p90_days', 'rework_rate')
PRIMARY = ('cycle_time_mean_days', 'share_long_running')
VERDICT_LABELS = {'recommended': 'Recommended', 'recommended_with_caution': 'Recommended with caution',
                  'inconclusive': 'Inconclusive', 'not_recommended': 'Not recommended'}
RESULT_KPIS = (('cycle_time_mean_days', 'Mean duration', 'days'),
               ('cycle_time_median_days', 'Median duration', 'days'),
               ('cycle_time_p90_days', '90th percentile duration', 'days'),
               ('share_long_running', f'Share > {LONG_RUNNING_THRESHOLD_DAYS:.1f} days', 'share'),
               ('rework_rate', 'Rework rate (cases repeating a step)', 'share'))
TIME_FORMAT = '%Y-%m-%d %H:%M'


def _sequence(text):
    return tuple(json.loads(text)) if isinstance(text, str) else tuple(text)


# --- 1. choose paths ------------------------------------------------------------------------------------------------
def path_table(catalogue):
    """Rank, readable path, cases, share of all cases (%), recorded mean/median days, rework yes/no (one row per path)."""
    table = catalogue.reset_index(drop=True)
    return pd.DataFrame({'Rank': range(1, len(table) + 1), 'Path ID': table.variant_id, 'Path': table.path,
                         'Cases': table.case_count.astype(int), 'Share of all cases (%)': table.case_share * 100,
                         'Mean days': table.mean_days, 'Median days': table.median_days,
                         'Contains rework': table.has_repeat.map({True: 'yes', False: 'no'})})


def quick_picks(catalogue):
    """{pick label: [variant ids]} in catalogue (rank) order."""
    table = catalogue.reset_index(drop=True)
    slow = table.mean_days.gt(LONG_RUNNING_THRESHOLD_DAYS) & table.case_count.ge(SLOW_MIN_CASES)
    return {PICKS[0]: table.variant_id.tolist(), PICKS[1]: table.variant_id.head(TOP_N).tolist(),
            PICKS[2]: table.loc[table.has_repeat, 'variant_id'].tolist(), PICKS[3]: table.loc[slow, 'variant_id'].tolist()}


def coverage(cohort, population):
    """Paths, cases and share of all recorded cases covered by a selection."""
    return {'paths': int(cohort.manifest.n_variants), 'cases': int(cohort.manifest.n_cases),
            'population_cases': int(population.manifest.n_cases),
            'share_of_all_cases': cohort.manifest.n_cases / population.manifest.n_cases}


def is_sample(cohort):
    sample = cohort.manifest.sample or {}
    return any(r['selected_cases'] < r['population_cases'] for r in sample.get('variants', []))


# --- arms ------------------------------------------------------------------------------------------------------------
def arm_traces(cohort, interventions):
    """(baseline traces, AI-recommended traces) from the engine: the same replay and operators as the comparison."""
    improved, _ = run_arm(cohort, list(interventions))
    return replay(cohort), improved


# --- 4a. verdict -----------------------------------------------------------------------------------------------------
def recommendation_verdict(rows, thresholds=None):
    """Four-label verdict on the paired bootstrap rows (first match wins).

    1. Not recommended  – mean duration or long-running share worsens (95% range entirely above 0).
    2. Recommended      – mean improves by ≥ 0.5 days or the long-running share by ≥ 1 pp, with its whole 95% range
                          below 0, and neither guardrail (p90 duration, rework rate) worsens (range entirely above 0).
       Recommended with caution – the same, but a guardrail worsens.
    3. Inconclusive     – a primary KPI improves clearly (range below 0) but by less than the threshold.
    4. Not recommended  – no clear improvement.
    """
    limits = dict(MATERIALITY if thresholds is None else thresholds)
    by = {r['metric']: r for r in rows}
    primary = [by[k] for k in PRIMARY]
    if any(not r.get('ci95') for r in primary):
        raise ValueError('The verdict needs 95% bootstrap ranges for mean duration and long-running share')
    guard = [by[k]['label'] for k in GUARDRAILS if k in by and by[k].get('ci95') and by[k]['ci95'][0] > 0]
    worse = [r['label'] for r in primary if r['ci95'][0] > 0]
    clear = [r for r in primary if r['ci95'][1] < 0]
    material = [r['label'] for r in clear if -r['difference'] >= limits[r['metric']] - 1e-12]
    if worse:
        code, reason = 'not_recommended', 'It makes a primary KPI worse: ' + ', '.join(worse) + '.'
    elif material and guard:
        code, reason = 'recommended_with_caution', ('Material improvement (' + ', '.join(material) + '), but a '
                                                    'guardrail worsens: ' + ', '.join(guard) + '.')
    elif material:
        code, reason = 'recommended', ('Material improvement with the whole 95% range below zero: '
                                       + ', '.join(material) + '; guardrails do not worsen.')
    elif clear:
        code, reason = 'inconclusive', ('A clear improvement, but smaller than the materiality threshold '
                                        f"({limits['cycle_time_mean_days']} days mean or "
                                        f"{limits['share_long_running'] * 100:.0f} pp long-running share).")
    else:
        code, reason = 'not_recommended', 'No clear improvement: the 95% ranges of both primary KPIs include zero.'
    return {'code': code, 'label': VERDICT_LABELS[code], 'reason': reason, 'thresholds': limits,
            'guardrails_worse': guard}


def kpi_table(rows):
    """Before/after table of the five headline KPIs with the 95% range of the difference (shares in %)."""
    by = {r['metric']: r for r in rows}
    out = []
    for key, label, unit in RESULT_KPIS:
        r = by[key]
        scale = 100 if unit == 'share' else 1
        low, high = (r['ci95'] if r.get('ci95') else (None, None))
        out.append({'KPI': label, 'Unit': '%' if unit == 'share' else 'days',
                    'Current': None if r['baseline'] is None else r['baseline'] * scale,
                    'AI-recommended': None if r['improved'] is None else r['improved'] * scale,
                    'Difference': None if r['difference'] is None else r['difference'] * scale,
                    '95% range low': None if low is None else low * scale,
                    '95% range high': None if high is None else high * scale})
    return pd.DataFrame(out)


# --- 4b/4c. per path and weighted --------------------------------------------------------------------------------------
def _per_variant_frame(per_variant, catalogue):
    frame = pd.DataFrame(per_variant)
    info = catalogue[['variant_id', 'path', 'case_count', 'case_share', 'pooled_id']]
    return frame.merge(info, on='variant_id', how='left', validate='one_to_one')


def per_path(per_variant, catalogue):
    """Per selected path: cases, changed cases, mean before/after, Δ days, Δ %. Paths with fewer than 10 recorded
    cases in the whole log (the engine's rare-variant rule) are pooled into one 'Rare paths' row (case-weighted)."""
    frame = _per_variant_frame(per_variant, catalogue)
    frame['group'] = frame.variant_id.where(frame.pooled_id.ne(RARE_VARIANT_ID), RARE_LABEL)
    frame['sum_before'] = frame.baseline_mean_days * frame.cases
    frame['sum_after'] = frame.improved_mean_days * frame.cases
    grouped = frame.groupby('group', sort=False).agg(
        paths=('variant_id', 'size'), path=('path', 'first'), cases=('cases', 'sum'),
        changed=('affected_cases', 'sum'), path_changed=('path_changed', 'sum'),
        sum_before=('sum_before', 'sum'), sum_after=('sum_after', 'sum'), rank=('variant_id', 'first'))
    grouped['Mean before (days)'] = grouped.sum_before / grouped.cases
    grouped['Mean after (days)'] = grouped.sum_after / grouped.cases
    grouped['Δ days'] = grouped['Mean after (days)'] - grouped['Mean before (days)']
    grouped['Δ %'] = 100 * grouped['Δ days'] / grouped['Mean before (days)']
    # Unchanged cases are identical in both arms, so the whole difference belongs to the changed cases.
    grouped['saved'] = ((grouped.sum_before - grouped.sum_after) / grouped.changed).where(grouped.changed > 0)
    grouped = grouped.reset_index()
    rare = grouped.group.eq(RARE_LABEL)
    grouped.loc[rare, 'path'] = grouped.loc[rare, 'paths'].map(
        lambda n: f'{n} path{"s" if n != 1 else ""} with fewer than {RARE_VARIANT_MIN_CASES} recorded cases each, '
                  'pooled')
    grouped = pd.concat([grouped.loc[~rare].sort_values('rank'), grouped.loc[rare]])
    return pd.DataFrame({'Path ID': grouped.group, 'Path': grouped.path, 'Cases': grouped.cases.astype(int),
                         'Cases changed': grouped.changed.astype(int),
                         'Cases with a changed path': grouped.path_changed.astype(int),
                         'Mean before (days)': grouped['Mean before (days)'],
                         'Mean after (days)': grouped['Mean after (days)'], 'Δ days': grouped['Δ days'],
                         'Δ %': grouped['Δ %'],
                         'Saved per changed case (days)': grouped.saved}).reset_index(drop=True)


# --- full-log verdict ---------------------------------------------------------------------------------------------------
FULL_LOG_NOTE = 'Verdicts are decided on all declarations; the path selection shows where the change acts.'


def full_log_cohort(population, catalogue):
    """Every case of every path: the same selection as the page's 'All paths' quick pick (protocol primary cohort)."""
    return select_cases(population, sorted(catalogue.variant_id))


def full_log_comparison(repository, population, catalogue, selections, *, replications, seed):
    """The same approval-gated comparison (`scenario_service.run_recommended_replay`) on ALL recorded cases, with the
    same recommendations, scenarios, bootstrap replications and seed as the subset run."""
    from smartbpm.scenario_service import run_recommended_replay
    return run_recommended_replay(repository, full_log_cohort(population, catalogue), dict(selections),
                                  replications=replications, seed=seed)


def weighted_estimate(per_variant, catalogue, population_cases):
    """Selected paths re-weighted by their REAL share of all recorded cases.

    - `weighted_*`: mean duration per case on the selected paths, each path weighted by its share of the log (equals
      the unweighted selection mean when every case of every selected path is selected).
    - `whole_log_delta_days`: change of the whole-log mean if only the selected paths changed (the others recorded).
    """
    frame = _per_variant_frame(per_variant, catalogue)
    w = frame.case_share
    before = float((w * frame.baseline_mean_days).sum() / w.sum())
    after = float((w * frame.improved_mean_days).sum() / w.sum())
    unweighted = float((frame.cases * frame.difference_days).sum() / frame.cases.sum())
    return {'paths': int(len(frame)), 'selected_cases': int(frame.cases.sum()),
            'cases_on_selected_paths': int(frame.case_count.sum()), 'population_cases': int(population_cases),
            'share_of_log': float(w.sum()), 'weighted_before_days': before, 'weighted_after_days': after,
            'weighted_delta_days': after - before,
            'weighted_delta_percent': 100 * (after - before) / before if before else None,
            'unweighted_delta_days': unweighted,
            'whole_log_delta_days': float((w * frame.difference_days).sum()), 'version': BREAKDOWN_VERSION}


# --- 4d. path changes --------------------------------------------------------------------------------------------------
def _sequences(traces):
    return traces.sort_values(['case_id', 'pos'], kind='stable').groupby('case_id', sort=True).activity.agg(tuple)


def path_changes(baseline, improved, catalogue):
    """Rows 'from path → to path, cases' for every case whose activity sequence changed (largest first)."""
    known = {_sequence(s): v for v, s in zip(catalogue.variant_id, catalogue.sequence)}
    before, after = _sequences(baseline), _sequences(improved).reindex(_sequences(baseline).index)
    changed = before.ne(after)
    if not changed.any():
        return pd.DataFrame(columns=['From path ID', 'From path', 'To path ID', 'To path', 'Cases'])
    pairs = pd.DataFrame({'from': before[changed], 'to': after[changed]})
    counts = pairs.groupby(['from', 'to'], sort=False).size().reset_index(name='Cases')
    counts = counts.sort_values('Cases', ascending=False, kind='stable')
    return pd.DataFrame({'From path ID': counts['from'].map(known), 'From path': counts['from'].map(plain_path),
                         'To path ID': counts['to'].map(lambda s: known.get(s, NEW_PATH)),
                         'To path': counts['to'].map(plain_path), 'Cases': counts.Cases.astype(int)}
                        ).reset_index(drop=True)


# --- 4e. example case ---------------------------------------------------------------------------------------------------
def _days(case):
    return (case.ts.iloc[-1] - case.ts.iloc[0]).total_seconds() / 86_400


def _align(before, after):
    """Greedy left-to-right match of the replayed steps onto the recorded ones (operators only drop or shift steps)."""
    matched, j = [], 0
    activities = after.activity.tolist()
    for _, row in before.iterrows():
        if j < len(activities) and activities[j] == row.activity:
            matched.append(after.ts.iloc[j])
            j += 1
        else:
            matched.append(None)
    if j != len(activities):
        raise ValueError('The replayed case is not a subsequence of the recorded case')
    return matched


def example_case(baseline, improved, variant_id, label=lambda a: a):
    """The selected case of `variant_id` closest to its median recorded duration: step list before vs after + sentence."""
    cases = baseline.loc[baseline.variant_id.eq(variant_id)]
    if cases.empty:
        raise ValueError(f'No selected case follows {variant_id}')
    days = cases.groupby('case_id', sort=True).ts.agg(lambda s: (s.max() - s.min()).total_seconds() / 86_400)
    distance = (days - days.median()).abs()
    case_id = distance.sort_values(kind='stable').index[0]
    before = baseline.loc[baseline.case_id.eq(case_id)].sort_values('pos')
    after = improved.loc[improved.case_id.eq(case_id)].sort_values('pos')
    replayed = _align(before, after)
    steps = pd.DataFrame({'Step': [label(a) for a in before.activity],
                          'Recorded': before.ts.dt.strftime(TIME_FORMAT).tolist(),
                          'AI-recommended': [t.strftime(TIME_FORMAT) if t is not None else 'removed' for t in replayed]})
    d0, d1 = _days(before), _days(after)
    removed = sum(t is None for t in replayed)
    if removed == 0 and abs(d1 - d0) < 1e-9:
        sentence = (f'Declaration {case_id} took {d0:.1f} days as recorded; the selected recommendations do not change '
                    'it, so it is identical in both scenarios.')
    else:
        how = []
        if removed:
            how.append(f'{removed} step{"s" if removed > 1 else ""} of a rework loop '
                       f'{"are" if removed > 1 else "is"} removed and later steps move earlier')
        shorter = _shortened(before, replayed)
        if shorter:
            how.append('the waiting time before ' + ', '.join(f'“{label(a)}”' for a in shorter) + ' is shorter')
        sentence = (f'Declaration {case_id} took {d0:.1f} days as recorded; with the selected recommendations it would '
                    f'have taken {d1:.1f} days ({d0 - d1:.1f} days {"shorter" if d1 < d0 else "longer"}), because '
                    + ' and '.join(how or ['later steps move earlier']) + '.')
    return {'case_id': case_id, 'variant_id': variant_id, 'median_days': float(days.median()),
            'before_days': d0, 'after_days': d1, 'steps_removed': removed, 'steps': steps, 'sentence': sentence}


def _shortened(before, replayed):
    """Steps whose own gap to the directly preceding recorded step got shorter (both steps kept: an O1 change)."""
    stamps, activities = before.ts.tolist(), before.activity.tolist()
    return [activities[i] for i in range(1, len(stamps))
            if replayed[i] is not None and replayed[i - 1] is not None
            and replayed[i] - replayed[i - 1] < stamps[i] - stamps[i - 1]]
