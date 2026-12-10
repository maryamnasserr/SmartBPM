"""Manual live try of LLM-B (planner, prompt c1.0) on a recommendation from llm_a_try.json, then a PREVIEW replay.

Uses the real, hash-verified log: pools, data tools and the preview all use the EARLIER period only (cases starting
before the ML validation start); the later period is not touched. Nothing is saved to the recommendation store; the
result goes to the git-ignored outputs/two_stage/llm_b_try.json. A hard budget limits the real model calls.

    python scripts/manual/llm_b_try.py --live                 # recommendation 1, with data tools
    python scripts/manual/llm_b_try.py --live --rec 2
    python scripts/manual/llm_b_try.py --live --no-tools      # the no-tools comparison arm
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BUDGET = 12
PREVIEW_REPLICATIONS = 200


def _row(rows, metric):
    return next(r for r in rows if r['metric'] == metric)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--live', action='store_true', help='required: confirm live OpenAI requests')
    parser.add_argument('--rec', type=int, default=1, help='which recommendation of llm_a_try.json (1-based)')
    parser.add_argument('--no-tools', action='store_true', help='planner without data tools')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / 'src'))
    if not args.live:
        print(f'Refusing to run: pass --live to confirm up to {BUDGET} live OpenAI requests. Nothing was sent.')
        return 2
    source = ROOT / 'outputs/two_stage/llm_a_try.json'
    if not source.is_file():
        print('Run scripts/manual/llm_a_try.py --live first.')
        return 2
    recs = json.loads(source.read_text(encoding='utf-8'))['recommendations']
    if not 1 <= args.rec <= len(recs):
        print(f'--rec must be between 1 and {len(recs)}.')
        return 2
    recommendation = recs[args.rec - 1]

    import pandas as pd
    from smartbpm.env_config import load_env
    from smartbpm.pathway.clients import stage_client
    from smartbpm.pathway.compiler import CallBudget, compile_plan
    from smartbpm.pathway.data_tools import DataTools
    from smartbpm.pathway.executor import PlanInvalid, run_plan
    from smartbpm.preprocessing import Columns
    from smartbpm.recommendation_llm import load_config
    from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort, load_verified_events, temporal_cutoff
    load_env()
    config = load_config(provider='openai')
    if not config.api_key:
        print('Refusing to run: OPENAI_API_KEY is not set (.env). Nothing was sent.')
        return 2

    print('Loading the verified log and the earlier period...', flush=True)
    events, provenance = load_verified_events(ROOT)
    traces = build_cohort(PRIMARY, events=events, provenance=provenance).traces
    cutoff = pd.Timestamp(temporal_cutoff(ROOT))
    earlier = traces.loc[pd.to_datetime(traces.start_ts, utc=True) < cutoff].reset_index(drop=True)
    c = Columns()
    amount = pd.to_numeric(events.groupby(c.case)['case:Amount'].first(), errors='coerce')
    amount.index = amount.index.astype(str)
    attrs = amount.to_frame('amount')
    tools = DataTools.from_traces(earlier, case_attributes=attrs)
    print(f'Earlier period: {earlier.case_id.nunique():,} declarations (start before {cutoff.date()}).')
    print(f'Recommendation {args.rec}: {recommendation["title"]}')
    print(f'Planning with {config.model} ({"no tools" if args.no_tools else "with data tools"}, '
          f'budget {BUDGET} calls)...', flush=True)

    budget = CallBudget(BUDGET)
    result = compile_plan(stage_client(config, 'llm_b'), recommendation, f'try-{args.rec}', tools.profile, tools,
                          budget=budget, use_tools=not args.no_tools)
    out = {'recommendation': recommendation, 'compile': {
        'ok': result.ok, 'plan': result.plan, 'report': result.report, 'repairs': result.repairs,
        'model_calls': result.model_calls, 'tool_calls': result.tool_calls, 'errors': result.errors,
        'versions': result.versions, 'provenance': result.provenance}}
    print(f'\nok: {result.ok} | model calls: {result.model_calls} | tool calls: {len(result.tool_calls)} | '
          f'repairs: {result.repairs} | usage: {result.provenance.get("usage")}')
    for call in result.tool_calls:
        print('  tool:', call['tool'], json.dumps(call['arguments'])[:120])
    for e in result.errors:
        print('ERROR:', e)
    if result.plan:
        plan = result.plan
        print('\nclass:', result.report['outcome_class'], '| selected cases:', result.report['selected_cases'])
        print('selector:', json.dumps({k: v for k, v in plan['case_selector'].items() if v not in ([], None, False)}))
        for i, step in enumerate(plan['steps'], 1):
            print(f'  step {i}:', json.dumps({k: v for k, v in step.items() if v not in ([], None, '')}))
        print('not simulable:', plan['not_simulable_parts'])
        print('fidelity note:', plan['fidelity_note'])
        for w in result.report['warnings']:
            print('warning:', w['code'], w['detail'])
        for e in result.report['errors']:
            print('validator error:', e['code'], e['detail'])
    if result.ok and result.plan['steps']:
        print(f'\nPreview replay on the earlier period ({PREVIEW_REPLICATIONS} bootstrap draws)...', flush=True)
        try:
            preview = run_plan(result.plan, mode='preview', earlier_traces=earlier, case_attributes=attrs,
                               bootstrap_replications=PREVIEW_REPLICATIONS)
        except PlanInvalid as error:
            print('Preview refused:', error.report.to_dict()['errors'])
            preview = None
        if preview:
            out['preview'] = preview
            for point in preview['points']:
                cycle, long = _row(point['rows'], 'cycle_time_mean_days'), _row(point['rows'], 'share_long_running')
                ci = cycle['ci95'] or [None, None]
                print(f"  {point['label']}: affected {point['affected_cases']:,} | mean days "
                      f"{cycle['baseline']:.2f} -> {cycle['improved']:.2f} (diff {cycle['difference']:+.2f}, "
                      f"95% [{ci[0]:+.2f}, {ci[1]:+.2f}]) | long-running {100 * long['difference']:+.1f} pp | "
                      f"{point.get('verdict', {}).get('label', '')}")
                if point.get('verdict', {}).get('caution'):
                    print('     caution:', point['verdict']['caution'])
    target = ROOT / 'outputs/two_stage/llm_b_try.json'
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(f'\nFull result saved to {target.relative_to(ROOT)}')
    return 0 if result.ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
