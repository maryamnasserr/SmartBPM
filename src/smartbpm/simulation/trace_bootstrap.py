"""Transparent case-history bootstrap, preserving joint path and elapsed-gap structure.

This limited replay baseline has no queues, resources, arrival process or causal
intervention effects. Only explicit simulation-training histories may calibrate it.
"""
from collections import Counter
import numpy as np
import pandas as pd
from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.common import digest

VERSION = 'trace-bootstrap-1.0'
DAY_NS = 86_400_000_000_000


def fit_trace_model(partition, provenance=None):
    if partition.name != 'train':
        raise ValueError('Trace calibration accepts simulation train only')
    frame = ordered_events(partition.events)
    if frame.empty:
        raise ValueError('Cannot calibrate empty histories')
    histories = Counter()
    for _, group in frame.groupby(C.case, sort=True):
        stamps = group[C.timestamp].dt.as_unit('ns').astype('int64').tolist()
        gaps = tuple(int(b-a) for a,b in zip(stamps,stamps[1:]))
        histories[(tuple(group[C.activity]),gaps)] += 1
    templates = [{'activities':list(activities), 'gaps_ns':list(gaps), 'count':count}
                 for (activities,gaps),count in sorted(histories.items())]
    model = {'version':VERSION, 'method':'empirical whole-history bootstrap',
        'training_cases':int(frame[C.case].nunique()), 'training_events':len(frame),
        'training_id_sha256':digest(sorted(frame[C.case].unique().tolist())),
        'templates':templates, 'provenance':provenance or {},
        'assumptions':[
            'Sample complete training histories uniformly by case, with replacement; template counts preserve empirical mass.',
            'Paths and gap vectors stay together; no independent activity-time or causal resource model is inferred.',
            'Only observed training paths and gap vectors can be generated; unseen behavior is not modeled.',
            'Each final event is an observed boundary, not verified business completion.',
            'Gaps are recorded elapsed times, not service time, queue waits or employee work.',
            'No arrivals, concurrency, resource capacity, calendar changes or intervention effects are modeled.',
            'Illustrative UTC origin is 2000-01-01; zero gaps, repeated activities and long tails are retained.',
            'Temporal drift and maturity/endpoint exclusions may limit transfer to later declarations.']}
    model['model_id'] = digest(model)
    return validate_trace_model(model)


def validate_trace_model(model):
    if model.get('version') != VERSION or model.get('model_id') != digest({k:v for k,v in model.items() if k != 'model_id'}):
        raise ValueError('Trace model integrity/version mismatch')
    templates = model.get('templates')
    if not isinstance(templates,list) or not templates:
        raise ValueError('Missing empirical histories')
    maximum_ns = pd.Timestamp.max.value-pd.Timestamp('2000-01-01',tz='UTC').value
    for template in templates:
        acts,gaps,count = template['activities'],template['gaps_ns'],template['count']
        if not acts or any(not isinstance(a,str) or not a.strip() for a in acts):
            raise ValueError('Invalid activity history')
        if len(gaps) != len(acts)-1 or any(type(x) is not int or x < 0 for x in gaps):
            raise ValueError('Invalid elapsed gap vector')
        if type(count) is not int or count < 1 or sum(gaps) > maximum_ns:
            raise ValueError('Invalid history weight or timestamp range')
    if sum(t['count'] for t in templates) != model['training_cases'] or sum(len(t['activities'])*t['count'] for t in templates) != model['training_events']:
        raise ValueError('Training case/event conservation failure')
    return model


def simulate_traces(model, number_cases=1000, seed=42):
    validate_trace_model(model)
    if type(number_cases) is not int or not 1 <= number_cases <= 5000:
        raise ValueError('Synthetic case count must be between one and five thousand')
    if type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Seed must be an unsigned thirty-two-bit integer')
    rng = np.random.default_rng(seed)
    templates = model['templates']
    # Integer draws avoid floating-point normalization of empirical case weights.
    cumulative = np.cumsum([t['count'] for t in templates])
    draws = np.searchsorted(cumulative,rng.integers(int(cumulative[-1]),size=number_cases),side='right')
    origin = pd.Timestamp('2000-01-01',tz='UTC')
    records,cases = [],[]
    for case_number,index in enumerate(draws):
        template = templates[int(index)]
        identifier,elapsed = f'SYN-{case_number+1:06d}',0
        for position,activity in enumerate(template['activities']):
            if position:
                elapsed += template['gaps_ns'][position-1]
            records.append((identifier,activity,elapsed,origin+pd.Timedelta(elapsed,unit='ns'),len(records),True))
        cases.append((identifier,len(template['activities']),elapsed/DAY_NS,'observed_terminal_sampled'))
    events = pd.DataFrame(records,columns=[C.case,C.activity,'elapsed_ns',C.timestamp,'_source_order','synthetic'])
    summaries = pd.DataFrame(cases,columns=[C.case,'event_count','duration_days','termination_reason'])
    return events,summaries


def expected_profile(model):
    """Analytic training expectation; distinguish it from finite-sample runs."""
    validate_trace_model(model)
    from smartbpm.simulation.model import key
    activities,transitions,variants,endpoints = Counter(),Counter(),Counter(),Counter()
    durations,weights = [],[]
    for template in model['templates']:
        seq,n = template['activities'],template['count']
        activities.update({a:count*n for a,count in Counter(seq).items()})
        transitions.update({key(a,b):count*n for (a,b),count in Counter(zip(seq,seq[1:])).items()})
        variants[key(*seq)] += n
        endpoints[seq[-1]] += n
        durations.append(sum(template['gaps_ns'])/DAY_NS);weights.append(n)
    return {'mean_days':float(np.average(durations,weights=weights)),
        'activity_counts':dict(activities),'transition_counts':dict(transitions),
        'variant_counts':dict(variants),'final_activity_counts':dict(endpoints)}
