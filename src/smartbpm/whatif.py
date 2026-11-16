"""Analyst what-if runs on recorded histories (Block 7): "what happens to the whole process if we optimise one step?"

These are analyst sensitivity runs, separate from AI recommendations: no approval is involved and nothing here is an
AI proposal. Every result is a modelled what-if on recorded histories; not a forecast or proven saving.

Method (shared with the scenario engines):
- The baseline resamples whole recorded histories uniformly by case (complete-history baseline), N replications of
  `cases` histories each, with a fixed seed list (`gap_scenario.draw_uniform`).
- Gap what-if: every recorded gap on ONE directly-follows transition is multiplied by (1 - reduction); routing and
  all other gaps stay as recorded. Common random numbers: the scenario re-uses exactly the baseline draws, so a 0%
  reduction reproduces the baseline bit for bit. 100% means "this wait removed entirely" - a theoretical bound.
- Rework what-if: the repetition engine's case-level mixture (`repeat_scenario.draw_histories`) with the probability
  of repeating the target activity multiplied by (1 - reduction); its own 0% arm is its baseline.
- Intervals: Monte Carlo 95% intervals of the mean across replications (t-based, `evaluation.mc_summary`), and for
  differences the paired per-replication differences. They exclude model, calibration and feasibility uncertainty.
"""
import math

import numpy as np

from smartbpm.simulation.evaluation import mc_summary
from smartbpm.simulation.gap_scenario import draw_uniform, edge_positions
from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS, draw_histories
from smartbpm.simulation.trace_bootstrap import DAY_NS

DISCLAIMER = 'Modelled what-if on recorded histories; not a forecast or proven saving.'
SEEDS = tuple(range(41001, 41031))  # N = 30 fixed replication seeds (recorded in every output)
CASES = 5000                         # histories per replication (the engines' maximum)
GAP_REDUCTIONS = (0.0, 0.10, 0.25, 0.50, 0.75, 1.0)
REPEAT_REDUCTIONS = (0.0, 0.25, 0.50, 1.0)
UPPER_BOUND_NOTE = '100% = this wait removed entirely: a theoretical upper bound, not a realistic target.'
TOP3 = (('Request Payment', 'Payment Handled'),
        ('Declaration FINAL_APPROVED by SUPERVISOR', 'Request Payment'),
        ('Declaration APPROVED by ADMINISTRATION', 'Declaration FINAL_APPROVED by SUPERVISOR'))
LOOP_ACTIVITY = 'Declaration SUBMITTED by EMPLOYEE'
METRICS = ('mean_days', 'median_days', 'p90_days', 'share_above_threshold', 'mean_repetitions_per_case')
LABELS = {'mean_days': 'Mean case duration (days)', 'median_days': 'Median case duration (days)',
          'p90_days': 'P90 case duration (days)',
          'share_above_threshold': f'Share of cases above {LONG_RUNNING_THRESHOLD_DAYS:.3f} days (fraction)',
          'mean_repetitions_per_case': 'Mean repeated events per case'}


def _templates(model_or_templates):
    return model_or_templates['trace']['templates'] if isinstance(model_or_templates, dict) else model_or_templates


def repetitions(templates):
    """Repeated events per history: events minus distinct activities."""
    return np.asarray([len(t['activities']) - len(set(t['activities'])) for t in templates], dtype=float)


def spans_days(templates, source=None, target=None, reduction=0.0):
    """Case span (days) per history after multiplying gaps on source -> target by (1 - reduction).

    Integer-nanosecond arithmetic with the engine's rounding, so reduction 0 returns the recorded spans exactly.
    """
    if isinstance(reduction, bool) or not isinstance(reduction, (int, float)) or not math.isfinite(reduction) \
            or not 0 <= reduction <= 1:
        raise ValueError('Reduction must be a fraction from 0 to 1')
    spans = []
    for t in templates:
        total = sum(t['gaps_ns'])
        if source is not None and reduction:
            for i in edge_positions(t['activities'], source, target):
                total += int(round(t['gaps_ns'][i] * (1 - reduction))) - t['gaps_ns'][i]
        spans.append(total / DAY_NS)
    return np.asarray(spans, dtype=float)


def metrics(spans, reps, draws):
    s = spans[draws]
    return {'mean_days': float(s.mean()), 'median_days': float(np.median(s)), 'p90_days': float(np.quantile(s, .9)),
            'share_above_threshold': float(np.mean(s > LONG_RUNNING_THRESHOLD_DAYS)),
            'mean_repetitions_per_case': float(reps[draws].mean())}


def _check_design(seeds, cases):
    if type(cases) is not int or not 100 <= cases <= 5000:
        raise ValueError('Use 100 to 5000 histories per replication')
    if not isinstance(seeds, (list, tuple)) or not 2 <= len(seeds) <= 100 or len(set(seeds)) != len(seeds) \
            or any(type(s) is not int or not 0 <= s <= 2**32 - 1 for s in seeds):
        raise ValueError('Use 2 to 100 distinct unsigned integer seeds')


def baseline_draws(templates, seeds, cases):
    _check_design(seeds, cases)
    holder = {'trace': {'templates': templates}}
    return [draw_uniform(holder, cases, seed) for seed in seeds]


def summarise(per_seed):
    """{metric: mc_summary over replications} for a list of per-seed metric dicts."""
    return {m: mc_summary([r[m] for r in per_seed]) for m in METRICS}


def paired(base, scen):
    """{metric: mc_summary of per-seed scenario - baseline}."""
    return {m: mc_summary([b[m] - a[m] for a, b in zip(base, scen)]) for m in METRICS}


def baseline(templates, seeds=SEEDS, cases=CASES):
    reps, spans = repetitions(templates), spans_days(templates)
    per_seed = [metrics(spans, reps, d) for d in baseline_draws(templates, seeds, cases)]
    return {'per_seed': per_seed, 'summary': summarise(per_seed)}


def gap_point(templates, source, target, reduction, seeds=SEEDS, cases=CASES, draws=None, base=None):
    """One sweep point with common random numbers (the baseline draws)."""
    if not any(edge_positions(t['activities'], source, target) for t in templates):
        raise ValueError(f'The transition {source} -> {target} does not occur in the recorded histories')
    draws = draws if draws is not None else baseline_draws(templates, seeds, cases)
    reps = repetitions(templates)
    base = base if base is not None else [metrics(spans_days(templates), reps, d) for d in draws]
    spans = spans_days(templates, source, target, reduction)
    scen = [metrics(spans, reps, d) for d in draws]
    return {'transition': f'{source} → {target}', 'source': source, 'target': target, 'reduction': reduction,
            'per_seed': scen, 'summary': summarise(scen), 'difference': paired(base, scen),
            'upper_bound': reduction == 1.0}


def gap_sweep(templates, transitions=TOP3, reductions=GAP_REDUCTIONS, seeds=SEEDS, cases=CASES):
    draws = baseline_draws(templates, seeds, cases)
    reps = repetitions(templates)
    base = [metrics(spans_days(templates), reps, d) for d in draws]
    return [gap_point(templates, s, t, r, seeds, cases, draws, base) for s, t in transitions for r in reductions]


def repetition_sweep(templates, activity=LOOP_ACTIVITY, reductions=REPEAT_REDUCTIONS, seeds=SEEDS, cases=CASES):
    """Rework what-if: fewer cases repeat `activity`; each level re-uses the same seeds (CRN within this engine)."""
    _check_design(seeds, cases)
    repeated = sum(t['count'] for t in templates if t['activities'].count(activity) > 1)
    total = sum(t['count'] for t in templates)
    if not 0 < repeated < total:
        raise ValueError('Both repeated and non-repeated histories of the activity are required')
    probability = repeated / total
    model = {'trace': {'templates': templates}, 'target_activity': activity}
    reps, spans = repetitions(templates), spans_days(templates)
    levels = []
    base = None
    for reduction in reductions:
        p = probability * (1 - reduction)
        per_seed = [metrics(spans, reps, draw_histories(model, cases, seed, p)) for seed in seeds]
        base = per_seed if reduction == 0 else base
        levels.append({'reduction': reduction, 'repeat_probability': p, 'per_seed': per_seed,
                       'summary': summarise(per_seed)})
    for level in levels:
        level['difference'] = paired(base, level['per_seed'])
    return {'activity': activity, 'baseline_repeat_probability': probability, 'levels': levels}


def top3_comparison(sweep, reductions=(0.25, 0.50)):
    """Per reduction: each transition's change in median, p90 and share above threshold, and which is largest."""
    rows = []
    for reduction in reductions:
        points = [p for p in sweep if p['reduction'] == reduction]
        entry = {'reduction': reduction, 'transitions': [], 'largest_drop': {}}
        for p in points:
            entry['transitions'].append({'transition': p['transition'],
                                         **{m: p['difference'][m] for m in ('median_days', 'p90_days', 'share_above_threshold')}})
        for m in ('median_days', 'p90_days', 'share_above_threshold'):
            entry['largest_drop'][m] = min(entry['transitions'], key=lambda row: row[m]['mean'])['transition']
        rows.append(entry)
    return rows
