"""Retrospective empirical mixture sensitivity, not a causal process simulator.

Only the case-level probability of target repetition changes. Conditional whole
history distributions remain fixed. Duration differences are composition effects;
they do not estimate the time saved by preventing a repeat in the same case.
Legacy temporal baselines and their failed validations are left untouched.
"""
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from smartbpm.dashboard import C, load_dashboard_events
from smartbpm.simulation.common import digest, file_hash
from smartbpm.simulation.data import Partition
from smartbpm.simulation.evaluation import profile, distances, mc_summary, CRITERIA
from smartbpm.simulation.model import key
from smartbpm.simulation.trace_bootstrap import fit_trace_model, validate_trace_model, DAY_NS

ENGINE = 'historical-repeat-mixture-1.0'
ASSUMPTIONS = [
    'Retrospective full-scope reconstruction, not temporal prediction or independent holdout validation.',
    'Sample a repeated-target or nonrepeated-target history with a specified case probability, then sample uniformly by historical case within that group.',
    'Only mixture probability changes; both conditional path/gap distributions remain fixed. Marginal routing and other activities can change through historical association.',
    'Cases with fewer than two target occurrences include cases with no target activity.',
    'Synthetic span differences reflect reweighting of different histories, not time saved in the same case or a causal intervention effect.',
    'Recorded gaps are elapsed times, not active service time, queue time or resource capacity.',
    'No historical records, business controls, resources, calendars or ML artifacts are changed.',
    'Paired Monte Carlo intervals condition on the fixed empirical model; they exclude model, calibration and intervention-feasibility uncertainty.',
]


def fit_mixture(events, target, provenance):
    """Calibrate from an explicitly scoped historical population."""
    if target not in set(events[C.activity]):
        raise ValueError('Target activity is absent from the historical scope')
    trace = fit_trace_model(Partition('train', events), provenance)
    repeated = sum(t['count'] for t in trace['templates'] if t['activities'].count(target) > 1)
    if not 0 < repeated < trace['training_cases']:
        raise ValueError('Both repeated-target and nonrepeated-target histories are required')
    model = {'engine': ENGINE, 'trace': trace, 'target_activity': target,
             'baseline_probability': repeated / trace['training_cases'],
             'repeated_cases': repeated, 'cohort_cases': trace['training_cases'],
             'provenance': provenance, 'assumptions': ASSUMPTIONS}
    model['model_id'] = digest(model)
    return validate_mixture(model)


def validate_mixture(model):
    if model.get('engine') != ENGINE or model.get('model_id') != digest({k:v for k,v in model.items() if k != 'model_id'}):
        raise ValueError('Scenario model integrity/version mismatch')
    trace = validate_trace_model(model['trace'])
    repeated = sum(t['count'] for t in trace['templates'] if t['activities'].count(model['target_activity']) > 1)
    if not 0 < repeated < trace['training_cases'] or model['repeated_cases'] != repeated or model['cohort_cases'] != trace['training_cases'] or model['baseline_probability'] != repeated / trace['training_cases']:
        raise ValueError('Invalid baseline repetition probability')
    return model


def calibrate(root, target, scope, dataset_sha256):
    """Verify data hashes and use exactly the recommendation's whole-case scope."""
    root = Path(root)
    source = root/'data/processed/domestic_declarations_cleaned.parquet'
    audit = json.loads((root/'outputs/reports/preprocessing_report.json').read_text())
    current = file_hash(source)
    if current != dataset_sha256 or current != audit['output_sha256'] or file_hash(root/'data/raw/DomesticDeclarations.xes') != audit['source_sha256']:
        raise ValueError('Recommendation or historical data provenance is stale')
    events = load_dashboard_events(source)
    if scope != 'full_log':
        if not scope.startswith('cases_containing:'):
            raise ValueError('Unsupported historical scope')
        activity = scope.removeprefix('cases_containing:')
        if activity not in set(events[C.activity]):
            raise ValueError('Scope activity is absent from historical data')
        ids = events.loc[events[C.activity].eq(activity), C.case]
        events = events.loc[events[C.case].isin(ids)].copy()
    provenance = {'dataset_sha256': current, 'scope': scope,
                  'source_sha256': audit['source_sha256'],
                  'population': 'All verified historical cases in recommendation scope; retrospective only'}
    return fit_mixture(events, target, provenance), profile(events)


def _design(number, seeds):
    if type(number) is not int or not 100 <= number <= 5000:
        raise ValueError('Use one hundred to five thousand cases per replication')
    if not isinstance(seeds, (list, tuple)) or not 2 <= len(seeds) <= 20 or any(type(s) is not int or not 0 <= s <= 2**32-1 for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError('Use two to twenty distinct unsigned integer seeds')


def draw_histories(model, number, seed, probability):
    """Two common uniforms per case: group choice and conditional history choice."""
    if type(number) is not int or not 1 <= number <= 5000 or type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Invalid sampling count or seed')
    if isinstance(probability, bool) or not isinstance(probability, (int, float)) or not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError('Invalid repetition probability')
    uniforms = np.random.default_rng(seed).random((number, 2))
    templates = model['trace']['templates']
    mask = uniforms[:, 0] < probability
    draws = np.empty(number, dtype=int)
    for repeated in (False, True):
        indices = np.array([i for i,t in enumerate(templates) if (t['activities'].count(model['target_activity']) > 1) == repeated])
        cumulative = np.cumsum([templates[i]['count'] for i in indices])
        positions = mask == repeated
        choices = np.searchsorted(cumulative, uniforms[positions, 1] * cumulative[-1], side='right')
        draws[positions] = indices[choices]
    return draws


def sampled_profile(model, draws):
    templates = model['trace']['templates']
    durations = [sum(templates[i]['gaps_ns']) / DAY_NS for i in draws]
    counts = [len(templates[i]['activities']) for i in draws]
    any_repeat = sum(len(templates[i]['activities']) > len(set(templates[i]['activities'])) for i in draws)
    target_repeat = sum(templates[i]['activities'].count(model['target_activity']) > 1 for i in draws)
    counters = {k:Counter() for k in ['activity_counts','transition_counts','initial_activity_counts','final_activity_counts','variant_counts']}
    for index, weight in Counter(draws.tolist()).items():
        seq = templates[index]['activities']
        counters['activity_counts'].update({a:n*weight for a,n in Counter(seq).items()})
        counters['transition_counts'].update({key(a,b):n*weight for (a,b),n in Counter(zip(seq, seq[1:])).items()})
        counters['initial_activity_counts'][seq[0]] += weight
        counters['final_activity_counts'][seq[-1]] += weight
        counters['variant_counts'][key(*seq)] += weight
    return {'metrics': {'cases':len(draws), 'events':int(sum(counts)),
                        'mean_days':float(np.mean(durations)), 'median_days':float(np.median(durations)),
                        'p90_days':float(np.quantile(durations,.9)), 'p95_days':float(np.quantile(durations,.95)),
                        'average_events':float(np.mean(counts)), 'repetition_rate':any_repeat/len(draws),
                        'target_repetition_rate':target_repeat/len(draws), 'forced_truncation_rate':0.},
            'duration_days':durations, 'event_counts':counts, **{k:dict(v) for k,v in counters.items()}}


def synthetic_events(model, draws):
    rows = []
    origin = pd.Timestamp('2000-01-01', tz='UTC')
    for case, index in enumerate(draws):
        template = model['trace']['templates'][index]
        elapsed = 0
        for position, activity in enumerate(template['activities']):
            if position:
                elapsed += template['gaps_ns'][position-1]
            rows.append((f'SYN-{case+1:06d}', activity, origin+pd.Timedelta(elapsed,unit='ns'), elapsed, len(rows), True))
    return pd.DataFrame(rows, columns=[C.case,C.activity,C.timestamp,'elapsed_ns','_source_order','synthetic'])


def baseline_check(model, reference, number=5000, seeds=(30001,30002,30003,30004,30005)):
    """Check sampling fidelity against calibration scope, not predictive validity."""
    validate_mixture(model)
    _design(number, seeds)
    observed = deepcopy(reference)
    observed['metrics']['target_repetition_rate'] = model['baseline_probability']
    # Weighted histories reproduce the empirical population exactly. Expanding
    # integer weights here tests every distribution, not only selected averages.
    census = np.repeat(np.arange(len(model['trace']['templates'])), [t['count'] for t in model['trace']['templates']])
    reconstructed = sampled_profile(model, census)
    exact = distances(observed, reconstructed)
    reconstruction_ok = all(abs(v) < 1e-12 for v in exact.values()) and all(abs(observed['metrics'][k]-reconstructed['metrics'][k]) < 1e-10 for k in observed['metrics'])
    per_seed = []
    for seed in seeds:
        sampled = sampled_profile(model, draw_histories(model, number, seed, model['baseline_probability']))
        errors = distances(observed, sampled)
        checks = {}
        for name, limit in CRITERIA.items():
            if name.endswith('_relative_error'):
                k = name.removesuffix('_relative_error'); actual = observed['metrics'][k]
                value = abs(sampled['metrics'][k]-actual)/abs(actual) if actual else (0. if sampled['metrics'][k] == 0 else None)
            elif name == 'repetition_rate_absolute_error':
                value = abs(sampled['metrics']['repetition_rate']-observed['metrics']['repetition_rate'])
            elif name == 'forced_truncation_rate':
                value = 0.
            else:
                value = errors[name]
            checks[name] = {'value':value, 'limit':limit, 'passed':value is not None and value <= limit}
        per_seed.append({'seed':seed,'metrics':sampled['metrics'],'distances':errors,'acceptance':checks})
    return {'model_id':model['model_id'], 'validation_scope':'in-sample empirical reconstruction and Monte Carlo fidelity; no predictive or causal validation',
            'reconstruction_ok':reconstruction_ok, 'reconstruction_distances':exact,
            'historical_metrics':observed['metrics'], 'cases_per_replication':number, 'seeds':list(seeds),
            'per_replication':per_seed, 'all_sampling_criteria_met':all(c['passed'] for r in per_seed for c in r['acceptance'].values()),
            'assumptions':ASSUMPTIONS}


def compare(model, relative_change, number=2000, seeds=(31001,31002,31003,31004,31005)):
    validate_mixture(model)
    _design(number, seeds)
    if isinstance(relative_change, bool) or not isinstance(relative_change, (int,float)) or not math.isfinite(relative_change) or not -.5 <= relative_change < 0:
        raise ValueError('Relative change must be finite and in [-0.5, 0)')
    original = model['baseline_probability']; proposed = original*(1+relative_change)
    per_seed = []; first = None
    for seed in seeds:
        baseline = draw_histories(model, number, seed, original)
        scenario = draw_histories(model, number, seed, proposed)
        a,b = sampled_profile(model, baseline), sampled_profile(model, scenario)
        per_seed.append({'seed':seed, 'baseline':a['metrics'], 'scenario':b['metrics'],
                         'routing_tv_between_scenarios':distances(a,b)['transition_tv']})
        if first is None:
            first = (synthetic_events(model, baseline), synthetic_events(model, scenario), a, b)
    comparison = []
    for metric in ['mean_days','median_days','p95_days','average_events','target_repetition_rate','repetition_rate']:
        a = [r['baseline'][metric] for r in per_seed]; b = [r['scenario'][metric] for r in per_seed]
        delta = mc_summary(np.asarray(b)-np.asarray(a))
        mean_a,mean_b = float(np.mean(a)),float(np.mean(b))
        comparison.append({'metric':metric, 'baseline':mean_a, 'scenario':mean_b,
                           'absolute_difference':mean_b-mean_a, 'percentage_difference':100*(mean_b-mean_a)/abs(mean_a) if mean_a else None,
                           'paired_difference_sd':delta['replication_sd'], 'paired_difference_ci95':delta['mc_mean_ci95'],
                           'baseline_replication_sd':mc_summary(a)['replication_sd'], 'scenario_replication_sd':mc_summary(b)['replication_sd']})
    report = {'engine':ENGINE, 'model_id':model['model_id'], 'dataset':model['provenance'],
              'target_activity':model['target_activity'], 'parameter':'repeated_activity_probability',
              'original_value':original,'proposed_value':proposed,'relative_change':relative_change,
              'cases_per_replication':number,'seeds':list(seeds),'comparison':comparison,'per_replication':per_seed,
              'first_replication_profiles':{'baseline':first[2],'scenario':first[3]},
              'randomness':'Common uniforms for stratum choice and conditional template choice per synthetic case.',
              'assumptions':ASSUMPTIONS, 'causal_duration_benefit_estimated':False}
    return report, first[0], first[1]
