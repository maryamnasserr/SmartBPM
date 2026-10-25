"""Sequential bounded sampling, with explicit natural versus guard termination."""
import numpy as np
import pandas as pd

from smartbpm.dashboard import C
from smartbpm.simulation.model import key, validate_model


def simulate(model, number_cases=1000, seed=42, max_events=None):
    validate_model(model)
    limit = model['max_events'] if max_events is None else max_events
    if type(number_cases) is not int or not 1 <= number_cases <= 5000:
        raise ValueError('Synthetic case count must be between one and five thousand')
    if type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Seed must be an unsigned thirty-two-bit integer')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Maximum events must be between one and one hundred')
    rng = np.random.default_rng(seed)
    starts = model['start_probabilities']
    start_cdf = np.cumsum([r['probability'] for r in starts])
    compiled = {}
    for table in ('fallback_states','context_states'):
        compiled[table] = {k:(s['outcomes'],np.cumsum([r['probability'] for r in s['outcomes']])) for k,s in model[table].items()}
    def draw(rows,cdf):
        return rows[min(int(np.searchsorted(cdf,rng.random(),side='right')),len(rows)-1)]
    rows, cases = [], []
    origin = pd.Timestamp('2000-01-01',tz='UTC')
    maximum_ns = pd.Timestamp.max.value-origin.value
    for case_number in range(number_cases):
        identifier = f'SYN-{case_number+1:06d}'
        current,previous,elapsed = draw(starts,start_cdf)['activity'],None,0
        reason = 'maximum_event_guard'
        for position in range(limit):
            rows.append((identifier,current,elapsed,origin+pd.Timedelta(elapsed,unit='ns'),len(rows)))
            state = compiled['context_states'].get(key(previous,current),compiled['fallback_states'][key(None,current)])
            outcome = draw(*state)
            target = outcome['next_activity']
            if target is None:
                reason = 'observed_terminal_sampled'
                break
            if position+1 == limit:
                break
            pool = model['timing_pools_ns'][outcome['timing_pool']]
            elapsed += pool[int(rng.integers(len(pool)))]
            if elapsed > maximum_ns:
                raise ValueError('Synthetic timestamp exceeded representable range; no partial run returned')
            previous,current = current,target
        cases.append((identifier,position+1,elapsed/86_400_000_000_000,reason))
    events = pd.DataFrame(rows,columns=[C.case,C.activity,'elapsed_ns',C.timestamp,'_source_order'])
    events['synthetic'] = True
    summary = pd.DataFrame(cases,columns=[C.case,'event_count','duration_days','termination_reason'])
    return events, summary
