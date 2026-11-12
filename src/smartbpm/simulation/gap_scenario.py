"""Retrospective observed-gap scaling over recorded histories, not a causal process simulator.

Both arms sample the same whole historical histories (uniform by case, with replacement).
The scenario arm multiplies every recorded elapsed gap on ONE cited directly-follows
transition (source -> target) by (1 + relative_change). Routing, event counts and all other
gaps are unchanged. Recorded gaps include waiting and unobserved work; shortening them does
not model queues, staffing, downstream reactions or the feasibility of the change.
"""
from copy import deepcopy
import math

import numpy as np

from smartbpm.simulation.common import digest
from smartbpm.simulation.data import Partition
from smartbpm.simulation.evaluation import profile
from smartbpm.simulation.repeat_scenario import (LONG_RUNNING_THRESHOLD_DAYS, QUANTILE_DEFINITION, _design,
    exact_profile, fidelity_check, load_scope, paired_comparison, sampled_profile, synthetic_events)
from smartbpm.simulation.trace_bootstrap import DAY_NS, fit_trace_model, validate_trace_model

ENGINE = 'observed-gap-scaling-1.0'
HOUR_NS = 3_600_000_000_000
GAP_METRICS = ['mean_days', 'median_days', 'p90_days', 'p95_days', 'share_above_threshold',
               'average_events', 'edge_gap_hours_mean']
ASSUMPTIONS = [
    'Retrospective full-scope reconstruction, not temporal prediction or independent holdout validation.',
    'Both arms resample identical recorded histories; only gaps on the cited source -> target transition are multiplied by (1 + relative change).',
    'Routing, repetitions, event counts and every other recorded gap stay fixed; downstream or upstream reactions are not modelled.',
    'Recorded gaps are elapsed times including waiting and unobserved work, not active service time, queue time or capacity.',
    'Span differences are a deterministic transformation of historical records, not an estimated causal or operational time saving.',
    'Paired Monte Carlo intervals condition on the fixed empirical model; they exclude model, calibration and feasibility uncertainty.',
]


def edge_positions(activities, source, target):
    return [i for i in range(len(activities)-1) if activities[i] == source and activities[i+1] == target]


def edge_statistics(templates, source, target):
    """Per-template occurrence counts and summed edge gaps (ns)."""
    occurrences = np.asarray([len(edge_positions(t['activities'], source, target)) for t in templates], dtype=float)
    sums = np.asarray([sum(t['gaps_ns'][i] for i in edge_positions(t['activities'], source, target)) for t in templates], dtype=float)
    return occurrences, sums


def fit_gap_model(events, source, target, provenance):
    trace = fit_trace_model(Partition('train', events), provenance)
    templates = trace['templates']
    affected = sum(t['count'] for t in templates if edge_positions(t['activities'], source, target))
    if not affected:
        raise ValueError('The cited transition does not occur in the historical scope')
    gaps = [t['gaps_ns'][i] for t in templates for i in edge_positions(t['activities'], source, target) for _ in range(t['count'])]
    model = {'engine': ENGINE, 'trace': trace, 'source_activity': source, 'target_activity': target,
             'affected_cases': affected, 'edge_occurrences': len(gaps), 'cohort_cases': trace['training_cases'],
             'baseline_median_gap_hours': float(np.median(gaps)) / HOUR_NS,
             'baseline_mean_gap_hours': float(np.mean(gaps)) / HOUR_NS,
             'provenance': provenance, 'assumptions': ASSUMPTIONS}
    model['model_id'] = digest(model)
    return validate_gap_model(model)


def validate_gap_model(model):
    if model.get('engine') != ENGINE or model.get('model_id') != digest({k: v for k, v in model.items() if k != 'model_id'}):
        raise ValueError('Gap scenario model integrity/version mismatch')
    templates = validate_trace_model(model['trace'])['templates']
    affected = sum(t['count'] for t in templates if edge_positions(t['activities'], model['source_activity'], model['target_activity']))
    occurrences = sum(len(edge_positions(t['activities'], model['source_activity'], model['target_activity']))*t['count'] for t in templates)
    if not affected or affected != model['affected_cases'] or occurrences != model['edge_occurrences'] \
            or model['cohort_cases'] != model['trace']['training_cases']:
        raise ValueError('Gap scenario edge statistics do not match the calibrated histories')
    return model


def calibrate(root, source, target, scope, dataset_sha256):
    events, provenance = load_scope(root, scope, dataset_sha256)
    return fit_gap_model(events, source, target, provenance), profile(events)


def _check_change(relative_change):
    if isinstance(relative_change, bool) or not isinstance(relative_change, (int, float)) \
            or not math.isfinite(relative_change) or not -.5 <= relative_change < 0:
        raise ValueError('Relative change must be finite and in [-0.5, 0)')


def scaled_templates(model, relative_change):
    """Deterministic transform: edge gaps become round(gap * (1 + relative_change)) ns."""
    _check_change(relative_change)
    templates = deepcopy(model['trace']['templates'])
    for template in templates:
        for i in edge_positions(template['activities'], model['source_activity'], model['target_activity']):
            template['gaps_ns'][i] = int(round(template['gaps_ns'][i] * (1 + relative_change)))
    return templates


def draw_uniform(model, number, seed):
    """Whole-history bootstrap draws, uniform by historical case."""
    if type(number) is not int or not 1 <= number <= 5000 or type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Invalid sampling count or seed')
    cumulative = np.cumsum([t['count'] for t in model['trace']['templates']])
    return np.searchsorted(cumulative, np.random.default_rng(seed).integers(int(cumulative[-1]), size=number), side='right')


def _arm(model, templates):
    return {'trace': {'templates': templates}, 'target_activity': model['target_activity'], 'model_id': model['model_id']}


def arm_profile(model, templates, draws):
    result = sampled_profile(_arm(model, templates), draws)
    occurrences, sums = edge_statistics(templates, model['source_activity'], model['target_activity'])
    total = occurrences[draws].sum()
    result['metrics']['edge_gap_hours_mean'] = float(sums[draws].sum() / total / HOUR_NS) if total else None
    return result


def analytic_expectation(model, relative_change):
    """Exact KPIs of the case-weighted historical distribution before and after the transform."""
    validate_gap_model(model)
    base, scaled = model['trace']['templates'], scaled_templates(model, relative_change)
    weights = [t['count'] for t in base]
    results = {}
    for name, templates in (('baseline', base), ('scenario', scaled)):
        exact = exact_profile(templates, weights)
        occurrences, sums = edge_statistics(templates, model['source_activity'], model['target_activity'])
        exact['edge_gap_hours_mean'] = float(np.dot(weights, sums) / np.dot(weights, occurrences) / HOUR_NS)
        results[name] = exact
    spans_delta = [(sum(s['gaps_ns']) - sum(b['gaps_ns'])) / DAY_NS for b, s in zip(base, scaled)]
    return {'method': 'Exact case-weighted historical template distribution before/after the deterministic gap transform; no sampling.',
            'closed_form_mean_difference': float(np.average(spans_delta, weights=weights)),
            'affected_case_share': model['affected_cases'] / model['cohort_cases'],
            'quantile_definition': QUANTILE_DEFINITION,
            'long_running_threshold_days': LONG_RUNNING_THRESHOLD_DAYS,
            'metrics': {m: {'baseline': results['baseline'][m], 'scenario': results['scenario'][m],
                            'difference': results['scenario'][m] - results['baseline'][m]} for m in GAP_METRICS}}


def baseline_check(model, reference, number=5000, seeds=(30001, 30002, 30003, 30004, 30005)):
    """In-sample sampling fidelity of the shared baseline arm; not predictive validation."""
    validate_gap_model(model)
    _design(number, seeds)
    return fidelity_check(model, deepcopy(reference), lambda seed: draw_uniform(model, number, seed), number, seeds, ASSUMPTIONS)


def compare(model, relative_change, number=2000, seeds=(31001, 31002, 31003, 31004, 31005)):
    validate_gap_model(model)
    _design(number, seeds)
    _check_change(relative_change)
    base, scaled = model['trace']['templates'], scaled_templates(model, relative_change)
    per_seed, first = [], None
    for seed in seeds:
        draws = draw_uniform(model, number, seed)
        a, b = arm_profile(model, base, draws), arm_profile(model, scaled, draws)
        per_seed.append({'seed': seed, 'baseline': a['metrics'], 'scenario': b['metrics']})
        if first is None:
            first = (synthetic_events(_arm(model, base), draws), synthetic_events(_arm(model, scaled), draws), a, b)
    metrics = [m for m in GAP_METRICS if all(r['baseline'][m] is not None for r in per_seed)]
    analytic = analytic_expectation(model, relative_change)
    report = {'engine': ENGINE, 'model_id': model['model_id'], 'dataset': model['provenance'],
              'source_activity': model['source_activity'], 'target_activity': model['target_activity'],
              'parameter': 'observed_gap_hours', 'original_value': model['baseline_mean_gap_hours'],
              'proposed_value': model['baseline_mean_gap_hours'] * (1 + relative_change),
              'relative_change': relative_change, 'cases_per_replication': number, 'seeds': list(seeds),
              'comparison': paired_comparison(per_seed, analytic, metrics), 'per_replication': per_seed,
              'first_replication_profiles': {'baseline': first[2], 'scenario': first[3]},
              'analytic_expectation': analytic,
              'framing': 'Retrospective transformation of recorded elapsed gaps. The closed-form expectation is the exact answer; Monte Carlo replications only estimate it.',
              'randomness': 'Both arms use identical sampled histories per seed; only the transformed gaps differ.',
              'assumptions': ASSUMPTIONS, 'causal_duration_benefit_estimated': False}
    return report, first[0], first[1]
