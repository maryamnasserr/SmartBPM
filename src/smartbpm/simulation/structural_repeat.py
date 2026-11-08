"""Research-only event-level what-if; no duration effect is identified.

Remove all target occurrences after the first in a sampled eligible case, while
keeping both recorded endpoints and every retained timestamp. This defines a
structural stress test, not a fitted causal mechanism or validated new workflow.
Existing production approval does not silently authorize these extra assumptions.
"""
from collections import Counter
import math

import numpy as np

from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.common import digest
from smartbpm.simulation.model import key

VERSION = 'endpoint-preserving-repeat-whatif-1.0'
ASSUMPTIONS = [
    'Research-only copied histories; source data and production simulation are not modified.',
    'A selected eligible repeated case loses all target occurrences after its first occurrence.',
    'Cases ending in a repeated target are ineligible: their endpoint cannot be preserved by removing every repeat.',
    'Every nonremoved label, relative order and timestamp remains fixed; elapsed gaps across deleted markers are merged.',
    'New bypass adjacencies are hypothetical and may violate actual business controls; feasibility is unverified.',
    'There is no treatment/control outcome evidence: duration effects and downstream behavioral responses are unidentified.',
    'Unchanged span is imposed by the endpoint constraint; it is not evidence that a real intervention has zero duration effect.',
]


def fit_operator(partition, target, relative_change=-.3):
    if partition.name != 'train':
        raise ValueError('Structural calibration accepts training only')
    if isinstance(relative_change,bool) or not isinstance(relative_change,(int,float)) or not math.isfinite(relative_change) or not -.5 <= relative_change < 0:
        raise ValueError('Relative change must be finite and in [-0.5, 0)')
    events = ordered_events(partition.events)
    if events.empty or target not in set(events[C.activity]):
        raise ValueError('Target activity is absent from calibration')
    repeated = eligible = 0
    edges = Counter()
    for _,group in events.groupby(C.case,sort=True):
        sequence = group[C.activity].tolist()
        repeat = sequence.count(target)>1
        repeated += repeat
        eligible += repeat and sequence[-1]!=target
        edges.update(key(a,b) for a,b in zip(sequence,sequence[1:]))
    if not eligible:
        raise ValueError('No endpoint-preserving repeated cases available')
    probability = -relative_change*repeated/eligible
    if probability > 1:
        raise ValueError('Requested repeat reduction cannot preserve endpoints with this eligibility pool')
    model = {'version':VERSION,'target_activity':target,'relative_change':relative_change,
             'calibration_cases':int(events[C.case].nunique()),'repeated_cases':int(repeated),
             'eligible_cases':int(eligible),'case_selection_probability':probability,
             'baseline_repeat_probability':repeated/events[C.case].nunique(),
             'calibration_membership_sha256':digest(sorted(events[C.case].unique().tolist())),
             'calibration_max_timestamp':events[C.timestamp].max().isoformat(),
             'observed_training_edges':sorted(edges), 'assumptions':ASSUMPTIONS}
    model['operator_id'] = digest(model)
    return validate_operator(model)


def validate_operator(model):
    if model.get('version') != VERSION or model.get('operator_id') != digest({k:v for k,v in model.items() if k!='operator_id'}):
        raise ValueError('Structural operator integrity/version mismatch')
    n,r,e = (model[k] for k in ['calibration_cases','repeated_cases','eligible_cases'])
    q,change = model['case_selection_probability'],model['relative_change']
    if any(type(x) is not int for x in [n,r,e]) or not 0 < e <= r <= n:
        raise ValueError('Invalid structural calibration counts')
    if isinstance(q,bool) or not isinstance(q,(int,float)) or not math.isfinite(q) or not 0 <= q <= 1 or isinstance(change,bool) or not isinstance(change,(int,float)) or not math.isfinite(change) or not -.5 <= change < 0:
        raise ValueError('Invalid structural parameter bounds')
    if not math.isclose(q,-change*r/e,rel_tol=1e-12) or model['baseline_repeat_probability'] != r/n:
        raise ValueError('Structural probability/count mismatch')
    return model


def apply_operator(events, model, seed):
    validate_operator(model)
    if 'hypothetical_structural_copy' in events:
        raise ValueError('Do not compound an already hypothetical structural copy')
    if type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise ValueError('Use an unsigned integer seed')
    before = ordered_events(events)
    if before.empty:
        raise ValueError('Structural evaluation requires nonempty histories')
    target = model['target_activity']
    if target not in set(before[C.activity]):
        raise ValueError('Target absent from evaluation population')
    rng = np.random.default_rng(seed)
    keep = np.ones(len(before),dtype=bool)
    selected = eligible = repeated = 0
    bypass = Counter()
    for _,group in before.groupby(C.case,sort=True):
        sequence = group[C.activity].tolist()
        positions = np.flatnonzero(group[C.activity].eq(target).to_numpy())
        repeat = len(positions)>1
        repeated += repeat
        possible = repeat and sequence[-1]!=target
        eligible += possible
        uniform = rng.random()  # Same fixed one-draw-per-case rule in every run.
        if possible and uniform < model['case_selection_probability']:
            selected += 1
            remove = set(positions[1:].tolist())
            keep[group.index.to_numpy()[positions[1:]]] = False
            retained = [i for i in range(len(group)) if i not in remove]
            for a,b in zip(retained,retained[1:]):
                if b-a>1:
                    bypass[key(sequence[a],sequence[b])] += 1
    after = before.loc[keep].copy()
    # Mechanical invariants are necessary, not proof of operational feasibility.
    first_last = lambda frame: frame.groupby(C.case,sort=True).agg(
        first=(C.timestamp,'first'), last=(C.timestamp,'last'),
        first_activity=(C.activity,'first'), last_activity=(C.activity,'last'))
    if not first_last(before).equals(first_last(after)):
        raise ValueError('Structural experiment changed a protected endpoint')
    non_target_before = before.loc[before[C.activity].ne(target)].reset_index(drop=True)
    non_target_after = after.loc[after[C.activity].ne(target)].reset_index(drop=True)
    if not non_target_before.equals(non_target_after):
        raise ValueError('Structural experiment changed unrelated events')
    after['hypothetical_structural_copy'] = True
    summary = {'seed':seed,'operator_id':model['operator_id'],'cases':int(before[C.case].nunique()),
               'baseline_repeated_cases':int(repeated),'eligible_cases':int(eligible),
               'selected_cases':selected,'removed_events':int((~keep).sum()),
               'scenario_repeated_cases':int(repeated-selected),
               'baseline_repeat_probability':repeated/before[C.case].nunique(),
               'scenario_repeat_probability':(repeated-selected)/before[C.case].nunique(),
               'new_bypass_counts':dict(bypass),
               'bypasses_unseen_in_training':{k:v for k,v in bypass.items() if k not in model['observed_training_edges']},
               'endpoints_preserved':True,'unrelated_events_preserved':True,
               'duration_effect_estimate':None,'duration_identifiability':'unidentified; spans fixed by construction',
               'feasibility':'unverified; new adjacencies and control necessity require process-owner evidence'}
    return after.reset_index(drop=True),summary
