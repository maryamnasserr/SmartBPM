"""Descriptive distribution errors and conditional Monte Carlo uncertainty."""
from collections import Counter

import numpy as np
from scipy.stats import ks_2samp, t, wasserstein_distance

from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.engine import simulate
from smartbpm.simulation.model import key

CRITERIA = {
    'mean_days_relative_error':.25, 'median_days_relative_error':.20,
    'p90_days_relative_error':.30, 'p95_days_relative_error':.35,
    'average_events_relative_error':.15, 'duration_ks':.15,
    'normalized_duration_wasserstein':.25, 'event_count_tv':.10,
    'activity_tv':.10, 'transition_tv':.15, 'variant_tv':.25,
    'initial_activity_tv':.05, 'final_activity_tv':.08,
    'repetition_rate_absolute_error':.05, 'forced_truncation_rate':0.,
}


def profile(events, synthetic_cases=None):
    frame = ordered_events(events)
    if frame.empty:
        raise ValueError('Evaluation requires nonempty cases')
    durations, counts, repeats = [], [], []
    activities, transitions, starts, ends, variants = Counter(),Counter(),Counter(),Counter(),Counter()
    for _, group in frame.groupby(C.case,sort=True):
        sequence = group[C.activity].tolist()
        counts.append(len(sequence))
        durations.append((group[C.timestamp].iloc[-1]-group[C.timestamp].iloc[0]).value/86_400_000_000_000)
        repeats.append(len(sequence) > len(set(sequence)))
        activities.update(sequence)
        transitions.update(key(a,b) for a,b in zip(sequence,sequence[1:]))
        starts[sequence[0]] += 1
        ends[sequence[-1]] += 1
        variants[key(*sequence)] += 1
    values = np.asarray(durations)
    forced = 0
    if synthetic_cases is not None:
        if len(synthetic_cases) != len(values) or not synthetic_cases[C.case].is_unique or set(synthetic_cases[C.case]) != set(frame[C.case]):
            raise ValueError('Synthetic case/event membership mismatch')
        actual = frame.groupby(C.case).agg(first=(C.timestamp,'first'),last=(C.timestamp,'last'),n=(C.activity,'size'))
        stored = synthetic_cases.set_index(C.case).loc[actual.index]
        if not np.allclose((actual['last']-actual['first']).dt.total_seconds()/86400,stored.duration_days) or not np.array_equal(actual.n,stored.event_count):
            raise ValueError('Synthetic case duration/count mismatch')
        if not stored.termination_reason.isin(['observed_terminal_sampled','maximum_event_guard']).all():
            raise ValueError('Invalid synthetic termination reason')
        forced = int(stored.termination_reason.eq('maximum_event_guard').sum())
    stats = {'cases':len(values), 'events':len(frame), 'mean_days':float(values.mean()),
        'median_days':float(np.quantile(values,.5)), 'p90_days':float(np.quantile(values,.9)),
        'p95_days':float(np.quantile(values,.95)), 'average_events':float(np.mean(counts)),
        'repetition_rate':float(np.mean(repeats)), 'forced_truncation_rate':forced/len(values)}
    return {'metrics':stats, 'duration_days':durations, 'event_counts':counts,
        'activity_counts':dict(sorted(activities.items())), 'transition_counts':dict(sorted(transitions.items())),
        'initial_activity_counts':dict(sorted(starts.items())), 'final_activity_counts':dict(sorted(ends.items())),
        'variant_counts':dict(sorted(variants.items()))}


def total_variation(a,b):
    sa,sb = sum(a.values()),sum(b.values())
    if not sa or not sb:
        return 0. if sa == sb else 1.
    return .5*sum(abs(a.get(k,0)/sa-b.get(k,0)/sb) for k in set(a)|set(b))


def distances(reference, simulated):
    historical, synthetic = reference['duration_days'],simulated['duration_days']
    mean = reference['metrics']['mean_days']
    wd = float(wasserstein_distance(historical,synthetic))
    result = {'duration_ks':float(ks_2samp(historical,synthetic,method='asymp').statistic),
              'duration_wasserstein_days':wd,
              'normalized_duration_wasserstein':wd/mean if mean else (0. if not wd else 1.)}
    for label,column in [('activity','activity_counts'),('transition','transition_counts'),
            ('variant','variant_counts'),('initial_activity','initial_activity_counts'),('final_activity','final_activity_counts')]:
        result[label+'_tv'] = total_variation(reference[column],simulated[column])
    result['event_count_tv'] = total_variation(Counter(reference['event_counts']),Counter(simulated['event_counts']))
    return result


def mc_summary(values):
    values = np.asarray(values,dtype=float)
    mean,sd = float(values.mean()),float(values.std(ddof=1))
    width = float(t.ppf(.975,len(values)-1)*sd/np.sqrt(len(values)))
    return {'mean':mean,'replication_sd':sd,'mc_mean_ci95':[mean-width,mean+width],
            'replication_range':[float(values.min()),float(values.max())]}


def evaluate(model, reference_partition, number_cases=2000, seeds=tuple(range(17001,17011)), *, simulator=simulate):
    if reference_partition.name not in ('validation','holdout'):
        raise ValueError('Evaluate against explicit simulation validation or holdout only')
    if any(type(seed) is not int or not 0 <= seed <= 2**32-1 for seed in seeds):
        raise ValueError('Replication seeds must be unsigned thirty-two-bit integers')
    if not 2 <= len(seeds) <= 20 or len(set(seeds)) != len(seeds):
        raise ValueError('Use two to twenty distinct replication seeds')
    reference = profile(reference_partition.events)
    metrics, distribution_errors, per_seed = {},{},[]
    first_events,first_profile = None,None
    for seed in seeds:
        events,cases = simulator(model,number_cases,seed)
        simulated = profile(events,cases)
        error = distances(reference,simulated)
        for k,v in simulated['metrics'].items():
            metrics.setdefault(k,[]).append(v)
        for k,v in error.items():
            distribution_errors.setdefault(k,[]).append(v)
        per_seed.append({'seed':int(seed),'metrics':simulated['metrics'],'distances':error})
        if first_events is None:
            first_events,first_profile = events,simulated
    comparison = {}
    for name,values in metrics.items():
        uncertainty = mc_summary(values)
        historical = reference['metrics'][name]
        absolute = abs(uncertainty['mean']-historical)
        comparison[name] = {'historical':historical,'simulated':uncertainty['mean'],
            'absolute_error':absolute,'relative_error':absolute/abs(historical) if historical else None,**uncertainty}
    dist = {k:mc_summary(v) for k,v in distribution_errors.items()}
    checks = {}
    for name,limit in CRITERIA.items():
        if name.endswith('_relative_error'):
            value = comparison[name.removesuffix('_relative_error')]['relative_error']
        elif name == 'repetition_rate_absolute_error':
            value = comparison['repetition_rate']['absolute_error']
        elif name == 'forced_truncation_rate':
            value = comparison[name]['simulated']
        else:
            value = dist[name]['mean']
        checks[name] = {'value':value,'limit':limit,'passed':value is not None and value <= limit}
    score = float(np.mean([min(c['value']/c['limit'],10.) if c['limit'] and c['value'] is not None else (0. if c['passed'] else 10.) for c in checks.values()]))
    report = {'reference_partition':reference_partition.name,'model_id':model['model_id'],
        'cases_per_replication':number_cases,'replications':len(seeds),'seeds':list(seeds),
        'metrics':comparison,'distances':dist,'acceptance':checks,
        'all_criteria_met':all(c['passed'] for c in checks.values()),'selection_score':score,
        'per_replication':per_seed,'reference_profile':reference,'first_replication_profile':first_profile,
        'uncertainty_scope':'t-based interval for Monte Carlo mean conditional on fixed model and reference cohort; excludes calibration/sampling/model uncertainty',
        'ks_interpretation':'Descriptive ECDF distance; no continuous-null p-value claim',
        'limitations':model['assumptions']}
    return report,first_events
