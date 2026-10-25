"""Calibrate/freeze/evaluate the baseline once, or run validation-only exploration."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.simulation.common import write_json
from smartbpm.simulation.evaluation import evaluate
from smartbpm.simulation.workflow import run_baseline,load_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=int,default=2000)
    parser.add_argument('--replications',type=int,default=10)
    parser.add_argument('--seed',type=int,default=16000)
    parser.add_argument('--validation-only',action='store_true',help='Use frozen model; compare custom run only to simulation validation')
    args = parser.parse_args()
    try:
        if args.validation_only:
            if not 2 <= args.replications <= 10 or not 0 <= args.seed <= 2**32-11:
                raise ValueError('Invalid replication count or seed')
            bundle = load_bundle(ROOT)
            report,events = evaluate(bundle['model'],bundle['validation'],args.cases,
                                      [args.seed+i for i in range(args.replications)])
            folder = ROOT/'outputs/simulations/latest_validation'
            write_json(folder/'summary.json',report)
            events.to_parquet(folder/'synthetic_events.parquet',index=False)
        else:
            report = run_baseline(ROOT,args.cases,args.replications,args.seed)
        print(json.dumps({k:report[k] for k in ('reference_partition','cases_per_replication',
            'replications','metrics','acceptance','all_criteria_met')},indent=2,allow_nan=False))
        return 0
    except (OSError,ValueError,KeyError) as exc:
        print('Baseline simulation failed: ' + str(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
