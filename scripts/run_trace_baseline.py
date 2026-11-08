"""Calibrate and compare the limited trace bootstrap against development validation."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.simulation.trace_workflow import prepare_trace_baseline


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases',type=int,default=2000)
    p.add_argument('--replications',type=int,default=5)
    p.add_argument('--seed',type=int,default=27001)
    args=p.parse_args()
    if not 2<=args.replications<=10 or not 0<=args.seed<=2**32-11:
        p.error('Use 2-10 replications and an unsigned seed with space for subsequent seeds')
    try:
        report=prepare_trace_baseline(ROOT,args.cases,tuple(args.seed+i for i in range(args.replications)))
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('Trace baseline preparation failed: '+str(exc));return 1
    print(json.dumps({k:report[k] for k in ['method','evaluation_status','cases_per_replication',
        'replications','all_criteria_met','acceptance']},indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
