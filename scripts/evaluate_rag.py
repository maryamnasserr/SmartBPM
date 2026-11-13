"""Groq-only vs Groq+RAG evaluation: dry-run by default; live calls only with --live and a hard cap.

    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py                      # = --dry-run: build + validate 10 requests, estimate tokens
    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --live --max-calls 10  # ONLY way to send (needs GROQ_API_KEY)
    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --retrieval-eval     # legacy offline retrieval metrics

Requests: the 5 evidence selections in outputs/eval/evidence_selections.json x 2 arms (groq_only, groq_rag).
Live mode: no automatic retries (groq_config retries=0, one attempt per request); stops on HTTP 429 (rate limit) or
401/403 (authentication); skips any request whose exact cache key already has a stored valid result; saves every
raw response, validation result and timing to outputs/eval/live_<UTC timestamp>/.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from smartbpm.rag_knowledge import load_knowledge, digest  # noqa: E402
from smartbpm.rag_retrieval import retrieve_passages, retrieve_context, CONFIG  # noqa: E402
from smartbpm.recommendation_evidence import validate_package, canonical  # noqa: E402
from smartbpm.recommendation_llm import messages_for  # noqa: E402

CASES = [
    {'id':'resubmission','query':'rejection resubmission repeat','relevant':['OFF-003']},
    {'id':'permission','query':'prior travel permit permission','relevant':['OFF-001']},
    {'id':'approval','query':'approval supervisor payment director','relevant':['OFF-002']},
    {'id':'coverage','query':'pilot department university coverage','relevant':['OFF-004']},
    {'id':'limitations','query':'bottlenecks throughput questions','relevant':['OFF-006']},
    {'id':'cross_process','query':'international budget overspend percentages','relevant':[]},
    {'id':'unrelated','query':'quantum photons galaxies','relevant':[]},
    {'id':'empty','query':'','relevant':[]},
]
RUBRIC = ['factual_correctness','process_rule_awareness','citation_validity',
          'domestic_scope_relevance','unsupported_claims','actionability',
          'simulation_compatibility','explanation_quality']
SELECTIONS = ROOT / 'outputs/eval/evidence_selections.json'
EVAL_DB = ROOT / 'outputs/eval/eval_recommendations.sqlite3'
ARMS = ('groq_only', 'groq_rag')
MAX_LIVE_CALLS = 10
STOP_MARKERS = ('rate limit', 'authentication or access failed')  # GroqAdapter messages for HTTP 429 and 401/403


def evaluate(knowledge):
    rows=[]
    for case in CASES:
        started=time.perf_counter()
        found=[r['passage_id'] for r in retrieve_passages(knowledge,case['query'])]
        elapsed=(time.perf_counter()-started)*1000
        relevant=set(case['relevant']);hits=len(relevant & set(found))
        rows.append({**case,'retrieved':found,'retrieval_ms':elapsed,
                     'precision':hits/len(found) if found else None,
                     'recall':hits/len(relevant) if relevant else None,
                     'empty_correct':not found if not relevant else None,
                     'top_one_correct':found[0] in relevant if found and relevant else None})
    return {'knowledge_version':knowledge['version'],'retrieval_config':CONFIG,'cases':rows,
            'macro_recall_nonempty':sum(r['recall'] for r in rows if r['recall'] is not None)/5,
            'top_one_accuracy_nonempty':sum(bool(r['top_one_correct']) for r in rows if r['relevant'])/5,
            'correct_empty_cases':sum(r['empty_correct'] is True for r in rows),
            'limitation':'Tiny hand-authored development set, not an independent retrieval benchmark or evidence of better recommendations.'}


def prepare_pair(knowledge,package):
    validate_package(package)
    context=retrieve_context(knowledge,package)
    return {'study_version':'1.0','evidence_package_id':package['package_id'],
            'evidence_sha256':digest(package),'rag_context':context,
            'comparable_settings':{'model':'openai/gpt-oss-20b','temperature':.1,
                'max_completion_tokens':2048,'context_tokens':8192,'reasoning_effort':'low'},
            'arms':{'A_without_RAG':messages_for(package,1),'B_with_RAG':messages_for(package,1,rag=context)},
            'ratings':{arm:{metric:None for metric in RUBRIC} for arm in ('A','B')},
            'executed':False,'conclusion':None,
            'instruction':'Requests prepared offline only. Live execution requires explicit user authorization; model outputs need independent review.'}


# --- Selection-based Groq-only vs Groq+RAG study ------------------------------------------------------------

def load_selections(path=SELECTIONS):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    ids = [s['id'] for s in data['selections']]
    if len(ids) != len(set(ids)) or tuple(data['arms']) != ARMS:
        raise ValueError('Selections need unique IDs and the arms groq_only, groq_rag')
    return data


def resolve(package, selection):
    """Evidence IDs for a selection; every rule must match exactly one evidence item."""
    def value(item, field):
        return item['facts'].get(field)
    ids = []
    for rule in selection['evidence']:
        matches = [e['evidence_id'] for e in package['evidence'] if e['kind'] == rule['kind']
                   and all(value(e, k) == v for k, v in rule.items() if k != 'kind')]
        if len(matches) != 1:
            raise ValueError(f"{selection['id']}: rule {rule} matched {len(matches)} evidence items")
        ids.append(matches[0])
    return ids


def estimate_tokens(text):
    """Same conservative estimate as LLMClient.generate: UTF-8 bytes / 3, rounded up."""
    return math.ceil(len(text.encode('utf-8')) / 3)


def build_requests(package, knowledge, selections, config):
    """All requests (selection x arm), validated offline. Nothing is sent."""
    from smartbpm.recommendation_evidence import select_evidence
    from smartbpm.recommendation_service import request_key
    from smartbpm.recommendation_validation import mock_response
    requests = []
    for selection in selections['selections']:
        chosen = select_evidence(package, resolve(package, selection))
        for arm in ARMS:
            rag, problems = None, []
            if arm == 'groq_rag':
                rag = retrieve_context(knowledge, chosen)
                if not rag['passages']:
                    problems.append('RAG retrieval returned no passages for this selection')
                    rag = None
            messages = messages_for(chosen, 1, rag=rag)
            estimated_input = estimate_tokens(canonical(messages))
            if estimated_input + config.max_tokens + 256 > config.context_tokens:
                problems.append('Exceeds the conservative context budget')
            key = request_key(chosen, config, 1, rag)[0] if not problems else None
            requests.append({'selection_id': selection['id'], 'arm': arm, 'package': chosen, 'rag': rag,
                             'evidence_ids': [e['evidence_id'] for e in chosen['evidence']],
                             'passages': [p['passage_id'] for p in (rag or {}).get('passages', [])],
                             'estimated_input_tokens': estimated_input,
                             'typical_output_tokens': estimate_tokens(canonical(mock_response(chosen, 1))),
                             'output_token_cap': config.max_tokens,
                             'request_key': key, 'valid': not problems, 'problems': problems})
    return requests


def print_dry_run(requests, out=print):
    out(f"{'selection':30} {'arm':10} {'evidence':>8} {'passages':>8} {'input tok':>9} {'typ. out':>8} {'out cap':>7}  status")
    for r in requests:
        out(f"{r['selection_id']:30} {r['arm']:10} {len(r['evidence_ids']):>8} {len(r['passages']):>8} "
            f"{r['estimated_input_tokens']:>9} {r['typical_output_tokens']:>8} {r['output_token_cap']:>7}  "
            + ('valid' if r['valid'] else 'INVALID: ' + '; '.join(r['problems'])))
    valid = [r for r in requests if r['valid']]
    total_in = sum(r['estimated_input_tokens'] for r in valid)
    out(f"TOTAL {len(valid)}/{len(requests)} valid requests · estimated input {total_in:,} tokens · "
        f"typical output {sum(r['typical_output_tokens'] for r in valid):,} tokens · output cap {sum(r['output_token_cap'] for r in valid):,} tokens")
    out('Dry run only: nothing was sent.')
    return total_in


class RecordingAdapter:
    """Wraps the transport adapter to keep the raw completion (or error) and the timing."""
    def __init__(self, inner):
        self.inner, self.raw, self.error, self.seconds = inner, None, None, None

    def complete(self, **kwargs):
        started = time.perf_counter()
        try:
            self.raw = self.inner.complete(**kwargs)
            return self.raw
        except Exception as exc:
            self.error = str(exc)
            raise
        finally:
            self.seconds = time.perf_counter() - started


def run_live(requests, *, adapter, config, repository, max_calls, out_dir, out=print):
    """Send at most max_calls requests; never retry; stop on 429/401/403; skip stored results."""
    from smartbpm.recommendation_llm import LLMClient, ProviderError
    from smartbpm.recommendation_service import generate_recommendations
    from smartbpm.recommendation_validation import RecommendationError
    if type(max_calls) is not int or not 1 <= max_calls <= MAX_LIVE_CALLS:
        raise ValueError(f'max_calls must be 1..{MAX_LIVE_CALLS}')
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=False)
    calls, stopped, records = 0, None, []
    for r in requests:
        base = {'selection_id': r['selection_id'], 'arm': r['arm'], 'request_key': r['request_key'],
                'evidence_ids': r['evidence_ids'], 'passages': r['passages']}
        if stopped:
            records.append({**base, 'status': 'not_sent_stopped', 'reason': stopped})
        elif not r['valid']:
            records.append({**base, 'status': 'not_sent_invalid', 'reason': '; '.join(r['problems'])})
        elif repository.by_request(r['request_key']):
            records.append({**base, 'status': 'skipped_existing_valid_result'})
        elif calls >= max_calls:
            records.append({**base, 'status': 'not_sent_call_cap'})
        else:
            recorder, calls = RecordingAdapter(adapter), calls + 1
            record = {**base, 'call_number': calls}
            try:
                result = generate_recommendations(r['package'], LLMClient(config, recorder), repository, rag=r['rag'])
                record.update(status='valid_stored', generation_id=result['generation_id'],
                              recommendation_count=len(result['output']['recommendations']))
            except RecommendationError as exc:
                record.update(status='invalid_output', validation_error=str(exc))
            except ProviderError as exc:
                record.update(status='provider_error', error=str(exc))
                if any(marker in str(exc).lower() for marker in STOP_MARKERS):
                    stopped = str(exc)
            record.update(raw_response=recorder.raw, transport_error=recorder.error, seconds=recorder.seconds)
            (out_dir / f"{r['selection_id']}__{r['arm']}.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
            records.append(record)
        out(f"[{records[-1]['status']}] {r['selection_id']} / {r['arm']}")
    summary = {'calls_sent': calls, 'max_calls': max_calls, 'stopped_reason': stopped,
               'model': config.model, 'retries': config.retries,
               'records': [{k: v for k, v in rec.items() if k != 'raw_response'} for rec in records]}
    (out_dir / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    out(f'{calls} live call(s) sent; results in {out_dir}')
    return records


def _real_inputs(selections_path):
    from smartbpm.ml_training import forbid_test_reads
    from smartbpm.recommendation_evidence import retrieve
    selections = load_selections(selections_path)
    with forbid_test_reads():  # ML evidence uses validation rows only
        package = retrieve(ROOT, include_ml=selections['include_ml'])
    return package, load_knowledge(ROOT / 'data/rag_knowledge'), selections


def main(argv=None, *, inputs=None, adapter=None, repository=None, out=print):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='default: build and validate requests, estimate tokens, send nothing')
    mode.add_argument('--live', action='store_true', help='send live Groq requests (requires --max-calls and GROQ_API_KEY)')
    mode.add_argument('--retrieval-eval', action='store_true', help='legacy offline retrieval metrics')
    parser.add_argument('--max-calls', type=int, help=f'hard cap on live requests (1..{MAX_LIVE_CALLS}); only with --live')
    parser.add_argument('--selections', type=Path, default=SELECTIONS)
    parser.add_argument('--db', type=Path, default=EVAL_DB, help='review database for live results')
    parser.add_argument('--out-root', type=Path, default=ROOT / 'outputs/eval', help='live results go to <out-root>/live_<UTC timestamp>/')
    parser.add_argument('--evidence', type=Path, help='legacy: exported verified evidence JSON; never a raw event log')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/reports/rag/retrieval_evaluation.json')
    args = parser.parse_args(argv)
    if args.retrieval_eval or args.evidence:
        knowledge = load_knowledge(ROOT / 'data/rag_knowledge')
        result = {'retrieval': evaluate(knowledge)}
        if args.evidence:
            result['paired_study'] = prepare_pair(knowledge, json.loads(args.evidence.read_text(encoding='utf-8-sig')))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        out(f'Offline evaluation written to {args.output}')
        return 0
    if args.max_calls is not None and not args.live:
        out('Refusing: --max-calls is only valid together with --live. Nothing was sent.')
        return 2
    from smartbpm.recommendation_llm import groq_config, load_config
    if args.live:
        if args.max_calls is None or not 1 <= args.max_calls <= MAX_LIVE_CALLS:
            out(f'Refusing: --live needs --max-calls between 1 and {MAX_LIVE_CALLS}. Nothing was sent.')
            return 2
        config = load_config()
        if config.provider != 'groq':
            out('Refusing: GROQ_API_KEY is not set in this environment. Nothing was sent.')
            return 2
    else:
        config = groq_config('')  # identical settings; no credential needed to build requests
    package, knowledge, selections = inputs if inputs is not None else _real_inputs(args.selections)
    requests = build_requests(package, knowledge, selections, config)
    if not args.live:
        print_dry_run(requests, out)
        return 0 if all(r['valid'] for r in requests) else 1
    from smartbpm.recommendation_llm import GroqAdapter
    from smartbpm.recommendation_repository import RecommendationRepository
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    run_live(requests, adapter=adapter if adapter is not None else GroqAdapter(), config=config,
             repository=repository if repository is not None else RecommendationRepository(args.db),
             max_calls=args.max_calls, out_dir=args.out_root / f'live_{stamp}', out=out)
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    raise SystemExit(main())
