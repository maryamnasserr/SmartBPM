"""Post-design descriptive repeat/timestamp context; never used for model tuning."""
from collections import Counter
from pathlib import Path
import sys

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.common import write_json, file_hash
from smartbpm.simulation.data import load_permitted


def repeat_context(events,target):
    frame=ordered_events(events)
    before,after=Counter(),Counter()
    immediate_gaps,recurrence_gaps=[],[]
    repeated_cases=terminal_repeats=0
    for _,group in frame.groupby(C.case,sort=True):
        acts=group[C.activity].tolist();times=group[C.timestamp].tolist()
        positions=[i for i,a in enumerate(acts) if a==target]
        repeated_cases+=len(positions)>1
        for previous,current in zip(positions,positions[1:]):
            before[acts[current-1]]+=1
            if current+1<len(acts):after[acts[current+1]]+=1
            else:terminal_repeats+=1
            immediate_gaps.append((times[current]-times[current-1]).total_seconds()/3600)
            recurrence_gaps.append((times[current]-times[previous]).total_seconds()/3600)
    def stats(values):
        return {'mean_hours':float(np.mean(values)),'median_hours':float(np.median(values)),
                'p95_hours':float(np.quantile(values,.95))} if values else None
    assert sum(before.values())==len(immediate_gaps)==sum(after.values())+terminal_repeats
    return {'target':target,'repeated_cases':int(repeated_cases),'repeat_occurrences':len(immediate_gaps),
        'immediate_predecessor_counts':dict(before),'immediate_successor_counts':dict(after),
        'terminal_repeat_occurrences':terminal_repeats,
        'predecessor_to_repeat_elapsed':stats(immediate_gaps),
        'previous_target_to_repeat_elapsed':stats(recurrence_gaps),
        'interpretation':'Observed elapsed intervals only; no causal delay, service time or time-saving effect identified.'}


def main():
    parts,_,provenance=load_permitted(ROOT)
    report={'purpose':'Post-primary descriptive context only; not a new calibrated mechanism or evaluation-driven correction',
        'source':provenance,'code_sha256':file_hash(Path(__file__)),
        'partitions':{k:repeat_context(parts[k].events,'Declaration SUBMITTED by EMPLOYEE') for k in ['train','validation']}}
    write_json(ROOT/'outputs/reports/scientific_audit/repeat_context.json',report)
    for name,data in report['partitions'].items():
        print(name,data)


if __name__=='__main__':main()
