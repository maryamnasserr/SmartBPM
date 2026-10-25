"""Empirical starts, next/END probabilities and edge/context gap distributions."""
from collections import Counter, defaultdict
import json
import math

from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation import VERSION
from smartbpm.simulation.common import digest


def key(*parts):
    return json.dumps(parts, ensure_ascii=False, separators=(',', ':'))


def fit_model(partition, order=1, minimum_context=10, provenance=None):
    if partition.name != 'train':
        raise ValueError('Calibration accepts simulation train only')
    if order not in (1,2) or type(minimum_context) is not int or minimum_context < 1:
        raise ValueError('Invalid model settings')
    frame = ordered_events(partition.events)
    if frame.empty:
        raise ValueError('Cannot calibrate an empty event log')
    starts, first, second = Counter(), defaultdict(Counter), defaultdict(Counter)
    pools = defaultdict(list)
    for _, group in frame.groupby(C.case, sort=True):
        acts = group[C.activity].tolist()
        stamps = group[C.timestamp].dt.as_unit('ns').astype('int64').tolist()
        starts[acts[0]] += 1
        for i, current in enumerate(acts):
            previous = acts[i-1] if i else None
            target = acts[i+1] if i+1 < len(acts) else None
            first[key(None,current)][target] += 1
            second[key(previous,current)][target] += 1
            if target is not None:
                gap = int(stamps[i+1]-stamps[i])
                if gap < 0:
                    raise ValueError('Negative observed elapsed time')
                pools[key('edge',current,target)].append(gap)
                pools[key('context',previous,current,target)].append(gap)
    used_pools = {}
    def state_table(counts, contextual):
        result = {}
        for state in sorted(counts):
            counter = counts[state]
            total = sum(counter.values())
            if contextual and total < minimum_context:
                continue
            previous,current = json.loads(state)
            outcomes = []
            for target,count in sorted(counter.items(), key=lambda x:(x[0] is None, x[0] or '')):
                pool_id = None
                if target is not None:
                    contextual_id = key('context',previous,current,target)
                    pool_id = contextual_id if contextual and len(pools[contextual_id]) >= minimum_context else key('edge',current,target)
                    used_pools[pool_id] = sorted(pools[pool_id])
                outcomes.append({'next_activity':target, 'count':count, 'probability':count/total, 'timing_pool':pool_id})
            result[state] = {'observations':total, 'outcomes':outcomes}
        return result
    fallback = state_table(first, False)
    contexts = state_table(second, True) if order == 2 else {}
    model = {'version':VERSION, 'method':'empirical semi-Markov', 'order':order,
        'minimum_context':minimum_context, 'max_events':100,
        'training_cases':sum(starts.values()), 'training_events':len(frame),
        'training_id_sha256':digest(sorted(frame[C.case].unique().tolist())),
        'start_probabilities':[{'activity':a,'count':n,'probability':n/sum(starts.values())} for a,n in sorted(starts.items())],
        'fallback_states':fallback, 'context_states':contexts, 'timing_pools_ns':used_pools,
        'provenance':provenance or {},
        'assumptions':['Observed END is a recorded boundary, not verified completion.',
            'Gaps are empirical inter-event elapsed times, not service or queue times.',
            'Conditional gaps sampled independently; calendar and unobserved case effects are not modeled.',
            'Sparse contextual states/timing back off using training observations only.',
            'Rare transitions, zero gaps and long tails retained; no clipping.']}
    model['model_id'] = digest(model)
    return validate_model(model)


def validate_model(model):
    if model.get('version') != VERSION or model.get('model_id') != digest({k:v for k,v in model.items() if k != 'model_id'}):
        raise ValueError('Simulation model integrity/version mismatch')
    if model['order'] not in (1,2) or not model['fallback_states']:
        raise ValueError('Invalid simulation state model')
    def normalized(rows):
        probabilities = [r['probability'] for r in rows]
        if not probabilities or any(not math.isfinite(p) or p <= 0 for p in probabilities) or not math.isclose(sum(probabilities),1,abs_tol=1e-12):
            raise ValueError('Invalid probability normalization')
        counts = [r['count'] for r in rows]
        if any(type(c) is not int or c <= 0 for c in counts):
            raise ValueError('Invalid empirical count')
        if any(not math.isclose(p,c/sum(counts),abs_tol=1e-12) for p,c in zip(probabilities,counts)):
            raise ValueError('Probabilities do not match empirical counts')
    normalized(model['start_probabilities'])
    acts = {json.loads(k)[1] for k in model['fallback_states']}
    if not {r['activity'] for r in model['start_probabilities']} <= acts:
        raise ValueError('Unknown initial activity')
    for states in (model['fallback_states'], model['context_states']):
        for state in states.values():
            normalized(state['outcomes'])
            for row in state['outcomes']:
                target = row['next_activity']
                if target is None:
                    if row['timing_pool'] is not None:
                        raise ValueError('END cannot consume elapsed time')
                elif target not in acts or row['timing_pool'] not in model['timing_pools_ns']:
                    raise ValueError('Missing activity/timing support')
    for pool in model['timing_pools_ns'].values():
        if not pool or any(type(x) is not int or x < 0 for x in pool):
            raise ValueError('Invalid empirical gap pool')
    if sum(r['count'] for r in model['start_probabilities']) != model['training_cases']:
        raise ValueError('Start-count conservation failure')
    terminal = sum(r['count'] for s in model['fallback_states'].values() for r in s['outcomes'] if r['next_activity'] is None)
    if terminal != model['training_cases'] or sum(s['observations'] for s in model['fallback_states'].values()) != model['training_events']:
        raise ValueError('Event/terminal conservation failure')
    return model
