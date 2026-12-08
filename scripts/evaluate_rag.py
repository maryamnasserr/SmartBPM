"""Groq-only vs Groq+RAG evaluation: dry-run by default; live calls only with --live and a hard cap.

    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py                      # = --dry-run: build + validate 10 requests, estimate tokens
    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --live --max-calls 10  # ONLY way to send (needs GROQ_API_KEY)
    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --retrieval-eval     # legacy offline retrieval metrics

    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --live --max-calls 7 --delay-seconds 70  # one run, paced
    .\\.venv\\Scripts\\python.exe scripts/evaluate_rag.py --import-legacy-runs  # backfill pre-ledger live_* folders

Requests: the 5 evidence selections in outputs/eval/evidence_selections.json x 2 arms (groq_only, groq_rag).
Exactly-once rule: every answered attempt (valid OR invalid) is recorded in the eval_attempts ledger (eval database)
and exported to outputs/eval/attempts_manifest.json. A request with any answered attempt is never sent again,
except with --retry-invalid, which sends ONE retry (attempt 2) for a request whose attempt 1 was invalid; the retry
is reported separately and never replaces attempt 1, which stays the primary result. A provider error (HTTP 429,
401/403, timeout) returns no model answer: it is logged as role 'no_response' and the request stays unanswered.
Live mode: no automatic retries; stops on HTTP 429 (rate limit) or 401/403 (authentication); --delay-seconds waits
between calls inside one run; every raw response goes to outputs/eval/live_<UTC timestamp>/.
"""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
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
MAX_ANSWERED_ATTEMPTS = 2  # attempt 1 (primary) + at most one explicit --retry-invalid
MAX_DELAY_SECONDS = 3600
STOP_MARKERS = ('rate limit', 'authentication or access failed')  # GroqAdapter messages for HTTP 429 and 401/403
ANSWERED = ('valid_stored', 'invalid_output')
EXIT_PROVIDER_STOP = 4  # --live exit code when Groq answered 429 (rate limit) or 401/403 (authentication)
PAUSE_FILE = 'LIVE_RUNS_PAUSED'  # while <out-root>/LIVE_RUNS_PAUSED exists, --live refuses before reading the key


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


# --- Attempt ledger: every answered attempt is recorded once and never replaced ---------------------------------

LEDGER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS eval_attempts (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    request_key TEXT NOT NULL, selection_id TEXT NOT NULL, arm TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('primary', 'retry', 'no_response')),
    status TEXT NOT NULL CHECK(status IN ('valid_stored', 'invalid_output', 'provider_error')),
    failure_reasons TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER, finish_reason TEXT,
    latency_seconds REAL, created_at TEXT NOT NULL, raw_response_path TEXT NOT NULL UNIQUE,
    prompt_version TEXT NOT NULL, model TEXT NOT NULL, generation_id TEXT, note TEXT NOT NULL,
    UNIQUE(request_key, attempt_number));
CREATE TRIGGER IF NOT EXISTS immutable_eval_attempts BEFORE UPDATE ON eval_attempts
    BEGIN SELECT RAISE(ABORT, 'Eval attempts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS undeletable_eval_attempts BEFORE DELETE ON eval_attempts
    BEGIN SELECT RAISE(ABORT, 'Eval attempts are immutable'); END;
'''
FIELDS = ('request_key', 'selection_id', 'arm', 'attempt_number', 'role', 'status', 'failure_reasons', 'input_tokens',
          'output_tokens', 'finish_reason', 'latency_seconds', 'created_at', 'raw_response_path', 'prompt_version',
          'model', 'generation_id', 'note')


class AttemptLedger:
    """Append-only eval_attempts table (in the eval database). Rows cannot be updated or deleted."""
    def __init__(self, path, *, read_only=False):
        self.path, self.read_only = Path(path), read_only
        if not read_only:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.executescript(LEDGER_SCHEMA)

    def _connect(self):
        if self.read_only:
            db = sqlite3.connect(f'file:{self.path.as_posix()}?mode=ro', uri=True, timeout=10)
        else:
            db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def attempts(self, request_key=None):
        if self.read_only and not self.path.exists():
            return []
        db = self._connect()
        try:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='eval_attempts'").fetchone():
                return []
            sql, args = 'SELECT * FROM eval_attempts', ()
            if request_key is not None:
                sql, args = sql + ' WHERE request_key=?', (request_key,)
            rows = db.execute(sql + ' ORDER BY sequence', args).fetchall()
        finally:
            db.close()
        return [dict(row, failure_reasons=json.loads(row['failure_reasons'])) for row in rows]

    def add(self, **values):
        """Append one attempt; attempt_number and role are derived from the existing rows, never supplied."""
        if self.read_only:
            raise PermissionError('Ledger opened read-only')
        prior = self.attempts(values['request_key'])
        values['attempt_number'] = len(prior) + 1
        if values['status'] == 'provider_error':
            values['role'] = 'no_response'
        else:
            values['role'] = 'retry' if any(a['status'] in ANSWERED for a in prior) else 'primary'
        values['failure_reasons'] = json.dumps(values.get('failure_reasons') or [], ensure_ascii=False)
        values.setdefault('note', '')
        row = {k: values.get(k) for k in FIELDS}
        db = self._connect()
        try:
            with db:
                db.execute(f"INSERT INTO eval_attempts({','.join(FIELDS)}) VALUES({','.join('?' * len(FIELDS))})",
                           [row[k] for k in FIELDS])
        finally:
            db.close()
        return dict(row, failure_reasons=json.loads(row['failure_reasons']))


def plan_request(prior, retry_invalid=False):
    """('send', role) or ('skip', status) for one request, given its prior attempts. Exactly-once by default."""
    answered = [a for a in prior if a['status'] in ANSWERED]
    if not answered:
        return 'send', 'primary'
    if any(a['status'] == 'valid_stored' for a in answered):
        return 'skip', 'skipped_existing_valid_result'
    if retry_invalid and len(answered) < MAX_ANSWERED_ATTEMPTS:
        return 'send', 'retry'
    return 'skip', 'skipped_existing_invalid_result'


def comparison_set(ledger, requests, prompt_version=None):
    """The ONLY attempts that reports and the rubric may use: primary attempts, under the current prompt version,
    for the current request keys. Retries and pilot attempts (other prompt versions / keys) are excluded."""
    from smartbpm.recommendation_llm import PROMPT_VERSION
    version = prompt_version or PROMPT_VERSION
    keys = {r['request_key']: r for r in requests if r['valid']}
    return [a for a in ledger.attempts() if a['role'] == 'primary' and a['prompt_version'] == version
            and a['request_key'] in keys and (keys[a['request_key']]['selection_id'], keys[a['request_key']]['arm'])
            == (a['selection_id'], a['arm'])]


def rubric_sheet(comparison):
    """Blind-scoring rows for Block 6, built from comparison_set() only; the arm is hidden behind a neutral label."""
    rows = []
    for i, a in enumerate(sorted(comparison, key=lambda a: a['request_key']), start=1):
        rows.append({'item': f'R{i:02d}', 'raw_response_path': a['raw_response_path'], 'status': a['status'],
                     'scores': {metric: None for metric in RUBRIC}})
    return rows


def manifest_path_for(out_root, prompt_version=None):
    """Per prompt version, so an earlier version's export (the v2.1 pilot's attempts_manifest.json) is never rewritten."""
    from smartbpm.recommendation_llm import PROMPT_VERSION
    return Path(out_root) / f'attempts_manifest_v{prompt_version or PROMPT_VERSION}.json'


def export_manifest(ledger, path, requests=None):
    """Readable, git-tracked export of the ledger plus the primary/retry split per request."""
    from smartbpm.recommendation_llm import PROMPT_VERSION
    attempts = ledger.attempts()
    by_key = {}
    for a in attempts:
        by_key.setdefault(a['request_key'], []).append(a)
    rows = []
    for r in requests or []:
        own = by_key.get(r['request_key'], [])
        primary = next((a for a in own if a['role'] == 'primary'), None)
        rows.append({'selection_id': r['selection_id'], 'arm': r['arm'], 'request_key': r['request_key'],
                     'primary_status': primary['status'] if primary else None,
                     'retries': [a['status'] for a in own if a['role'] == 'retry'],
                     'no_response_attempts': sum(a['role'] == 'no_response' for a in own)})
    comparison = comparison_set(ledger, requests or [])
    included = {a['sequence'] for a in comparison}
    manifest = {'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'prompt_version': PROMPT_VERSION,
                'rule': f'Reports and the rubric use only primary attempts under prompt v{PROMPT_VERSION} '
                        '(primary_comparison); retries and pilot attempts are listed but excluded.',
                'requests': rows, 'primary_comparison': comparison, 'rubric_sheet': rubric_sheet(comparison),
                'excluded': [dict(a, excluded_because='pilot – excluded from the main comparison'
                                  if a['prompt_version'] != PROMPT_VERSION else f"role {a['role']}")
                             for a in attempts if a['sequence'] not in included],
                'attempts': attempts}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return manifest


# --- Failure reasons: the validator's verdict plus per-rule screens that show the triggering text --------------
# The screens mirror recommendation_validation.validate_output (kept unchanged here, because its source text is part
# of the cache key). They only explain a failure; the authoritative verdict is always validate_output.
DIGIT_SCREEN = re.compile(r'\d|%|```')
CLAIM_SCREEN = re.compile(r'guarantee\w*|will (?:reduce|improve|save)|proves? (?:caus|that)|staffing shortage|'
                          r'reduce (?:staff|capacity|service time)|causes inefficiency|simulation results show', re.I)
INVESTIGATE_SCREEN = re.compile(r'\b(investigate|review|examine|check|explore)\b', re.I)


def _excerpt(text, match, width=40):
    return text[max(0, match.start() - width):match.end() + width // 2].strip()


def failure_reasons(text, package, rag=None, finish_reason=None):
    """[] when validate_output accepts the text; otherwise 'validator: ...' first, then 'screen: ...' details."""
    from jsonschema import Draft202012Validator
    from smartbpm.rag_knowledge import KnowledgeError
    from smartbpm.rag_validation import validate_citations
    from smartbpm.recommendation_llm import output_schema
    from smartbpm.recommendation_validation import RecommendationError, validate_output
    try:
        validate_output(text, package, 1, rag=rag)
        return []
    except RecommendationError as exc:
        reasons = [f'validator: {exc}']
    if finish_reason == 'length':
        reasons.append('screen: format: truncated at the output-token cap (finish_reason=length)')
    try:
        output = json.loads(text)
        if not isinstance(output, dict):
            raise ValueError
    except (TypeError, ValueError):
        start = text.find('{') if isinstance(text, str) else -1
        reasons.append('screen: format: not one JSON object' + (f' (text before JSON: {text[:start][:80]!r})' if start > 0 else ''))
        return reasons
    for error in Draft202012Validator(output_schema()).iter_errors(output):
        reasons.append(f"screen: schema: {'/'.join(map(str, error.absolute_path))}: {error.message[:160]}")
    try:
        validate_citations(output, rag)
    except KnowledgeError as exc:
        reasons.append(f'screen: citations: {exc}')
    except (KeyError, TypeError):
        reasons.append('screen: citations: not checked (malformed recommendation object)')
    evidence = {e['evidence_id']: e for e in package['evidence']}
    for rec in output.get('recommendations') or []:
        if not isinstance(rec, dict):
            continue
        unknown = [i for i in rec.get('evidence_ids', []) if i not in evidence]
        if unknown:
            reasons.append(f'screen: nonexistent evidence_ids: {unknown}')
        cited = [evidence[i] for i in rec.get('evidence_ids', []) if i in evidence]
        activities = sorted(set().union(*(set(e['activities']) for e in cited)) if cited else set(), key=len, reverse=True)
        from smartbpm.recommendation_validation import _is_proposed_finding
        try:
            bound = any(_is_proposed_finding(rec, e) for e in cited)
        except (KeyError, TypeError):
            bound = True  # malformed item: the schema screen already reports it
        if not bound:
            reasons.append(f"screen: proposed transition/activity is not a selected finding it cites: "
                           f"{rec.get('affected_activities')} -> {rec.get('target_activity')}")
        foreign = [a for a in rec.get('affected_activities') or [] if a not in activities]
        if foreign:
            gaps = [f"{e['facts'].get('source')} → {e['facts'].get('target')}" for e in cited if e['kind'] == 'observed_gap']
            reasons.append(f'screen: activities not in the cited evidence: {foreign} (cited gap findings: {gaps or "none"})')
        fields = [('title', rec.get('title')), ('suggested_change', rec.get('suggested_change')),
                  ('expected_mechanism', rec.get('expected_mechanism'))]
        fields += [(name, t) for name in ('assumptions', 'risks', 'uncertainty') for t in rec.get(name) or []]
        for name, value in fields:
            prose = str(value or '')
            for activity in activities:
                prose = prose.replace(activity, '')
            for pattern, label in ((DIGIT_SCREEN, 'number or % in prose'), (CLAIM_SCREEN, 'operational or causal claim')):
                safe = re.sub(r'\b(?:not|never|no)\s+guarantee\w*', '', prose, flags=re.I) if pattern is CLAIM_SCREEN else prose
                match = pattern.search(safe)
                if match:
                    reasons.append(f'screen: {label} in {name}: "{_excerpt(safe, match)}"')
        if 'hypothetical' not in ' '.join(rec.get('assumptions') or []).lower():
            reasons.append('screen: no assumption contains the word "hypothetical"')
        if not INVESTIGATE_SCREEN.search(str(rec.get('suggested_change') or '')):
            reasons.append(f'screen: suggested_change lacks investigate/review/examine/check/explore: '
                           f'"{str(rec.get("suggested_change"))[:90]}"')
    return reasons


def review_flags(text):
    """Flags for Block 6 human review on VALID answers (NOT validation rules; validity never changes):
    - pilot v2.1 abstained while quoting the very finding a gap proposal would cite (smartbpm.eval_review);
    - pilot v2.2 proposals copied the prompt's example answer (smartbpm.eval_similarity near-duplicate check)."""
    from smartbpm.eval_review import abstention_flags
    from smartbpm.eval_similarity import near_duplicate_flags
    try:
        output = json.loads(text)
    except (TypeError, ValueError):
        return []
    if not isinstance(output, dict):
        return []
    if not output.get('recommendations'):
        return abstention_flags(output.get('abstention_reason', ''))
    return [flag for rec in output['recommendations'] if isinstance(rec, dict) for flag in near_duplicate_flags(rec)]


def status_report(requests, ledger):
    """State of every request under the current prompt version, from its PRIMARY attempt (no key, nothing sent)."""
    from smartbpm.recommendation_llm import PROMPT_VERSION
    rows = []
    for r in requests:
        prior = ledger.attempts(r['request_key']) if r['valid'] else []
        primary = next((a for a in prior if a['role'] == 'primary'), None)
        state = 'remaining' if primary is None else 'valid' if primary['status'] == 'valid_stored' else 'invalid'
        rows.append({'selection_id': r['selection_id'], 'arm': r['arm'], 'state': state,
                     'attempt_number': primary['attempt_number'] if primary else None,
                     'role': primary['role'] if primary else None,
                     'retries': [a['status'] for a in prior if a['role'] == 'retry'],
                     'no_response_attempts': sum(a['role'] == 'no_response' for a in prior),
                     'request_buildable': r['valid']})
    count = lambda s: sum(row['state'] == s for row in rows)
    return {'prompt_version': PROMPT_VERSION, 'requests': rows,
            'totals': {'requests': len(rows), 'valid': count('valid'), 'invalid': count('invalid'),
                       'remaining': count('remaining'),
                       'sent': sum(len(ledger.attempts(r['request_key'])) for r in requests if r['valid'])}}


def ledger_status(attempts):
    """Short human-readable attempt history for the dry-run table."""
    if not attempts:
        return 'remaining'
    parts = [f"#{a['attempt_number']} {a['status'].replace('_stored', '').replace('_output', '')} ({a['role']})"
             for a in attempts]
    action, _ = plan_request(attempts)
    return ('done: ' if action == 'skip' else 'remaining: ') + ', '.join(parts)


def print_dry_run(requests, out=print, ledger=None):
    out(f"{'selection':30} {'arm':10} {'evidence':>8} {'passages':>8} {'input tok':>9} {'typ. out':>8} {'out cap':>7}  status")
    remaining_in, done, sent = 0, 0, 0
    for r in requests:
        prior = ledger.attempts(r['request_key']) if ledger is not None and r['valid'] else []
        sent += len(prior)
        if r['valid'] and plan_request(prior)[0] == 'skip':
            done += 1
        elif r['valid']:
            remaining_in += r['estimated_input_tokens']
        out(f"{r['selection_id']:30} {r['arm']:10} {len(r['evidence_ids']):>8} {len(r['passages']):>8} "
            f"{r['estimated_input_tokens']:>9} {r['typical_output_tokens']:>8} {r['output_token_cap']:>7}  "
            + (('valid · ' + ledger_status(prior)) if r['valid'] else 'INVALID: ' + '; '.join(r['problems'])))
    valid = [r for r in requests if r['valid']]
    total_in = sum(r['estimated_input_tokens'] for r in valid)
    if ledger is not None:
        from smartbpm.recommendation_llm import PROMPT_VERSION
        current = {r['request_key'] for r in valid}
        pilot = [a for a in ledger.attempts() if a['request_key'] not in current]
        out(f'LEDGER prompt v{PROMPT_VERSION}: {done}/{len(valid)} requests done (primary attempt answered) · '
            f'{len(valid) - done} remaining · {sent} live call(s) recorded for these requests · '
            f'remaining estimated input {remaining_in:,} tokens')
        if pilot:
            versions = ', '.join(sorted({f"v{a['prompt_version']}" for a in pilot}))
            out(f'PILOT {len(pilot)} earlier attempt(s) under other request keys ({versions}): '
                'pilot – excluded from the main comparison; they do not block these requests')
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


def run_live(requests, *, adapter, config, repository, max_calls, out_dir, out=print, ledger=None,
             retry_invalid=False, delay_seconds=0, sleep=time.sleep, manifest_path=None):
    """Send at most max_calls requests, each answered at most once (one explicit retry with retry_invalid).

    Never retries automatically; stops on 429/401/403; waits delay_seconds between calls; records every attempt.
    """
    from smartbpm.recommendation_llm import LLMClient, PROMPT_VERSION, ProviderError
    from smartbpm.recommendation_service import generate_recommendations
    from smartbpm.recommendation_validation import RecommendationError
    if type(max_calls) is not int or not 1 <= max_calls <= MAX_LIVE_CALLS:
        raise ValueError(f'max_calls must be 1..{MAX_LIVE_CALLS}')
    if not 0 <= delay_seconds <= MAX_DELAY_SECONDS:
        raise ValueError(f'delay_seconds must be 0..{MAX_DELAY_SECONDS}')
    if ledger is None:
        raise ValueError('A live run needs the attempt ledger')
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=False)
    calls, stopped, records = 0, None, []
    for r in requests:
        base = {'selection_id': r['selection_id'], 'arm': r['arm'], 'request_key': r['request_key'],
                'evidence_ids': r['evidence_ids'], 'passages': r['passages']}
        prior = ledger.attempts(r['request_key']) if r['valid'] else []
        action, detail = plan_request(prior, retry_invalid)
        if stopped:
            records.append({**base, 'status': 'not_sent_stopped', 'reason': stopped})
        elif not r['valid']:
            records.append({**base, 'status': 'not_sent_invalid', 'reason': '; '.join(r['problems'])})
        elif action == 'skip':
            records.append({**base, 'status': detail, 'prior_attempts': len(prior)})
        elif not prior and repository.by_request(r['request_key']):  # valid result stored before the ledger existed
            records.append({**base, 'status': 'skipped_existing_valid_result', 'prior_attempts': 0})
        elif calls >= max_calls:
            records.append({**base, 'status': 'not_sent_call_cap'})
        else:
            if calls and delay_seconds:
                out(f'waiting {delay_seconds:g} s before the next call')
                sleep(delay_seconds)
            attempt_number = len(prior) + 1
            path = out_dir / f"{r['selection_id']}__{r['arm']}__attempt{attempt_number}.json"
            recorder, calls = RecordingAdapter(adapter), calls + 1
            record = {**base, 'call_number': calls, 'attempt_number': attempt_number,
                      'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
            reasons = []
            try:
                result = generate_recommendations(r['package'], LLMClient(config, recorder), repository, rag=r['rag'])
                record.update(status='valid_stored', generation_id=result['generation_id'],
                              recommendation_count=len(result['output']['recommendations']),
                              review_flags=review_flags((recorder.raw or {}).get('content')))
            except RecommendationError as exc:
                record.update(status='invalid_output', validation_error=str(exc))
                content = (recorder.raw or {}).get('content')
                reasons = failure_reasons(content, r['package'], r['rag'], (recorder.raw or {}).get('finish_reason')) \
                    if content is not None else [f'validator: {exc}']
            except ProviderError as exc:
                record.update(status='provider_error', error=str(exc))
                reasons = [f'provider: {exc}']
                if any(marker in str(exc).lower() for marker in STOP_MARKERS):
                    stopped = str(exc)
            usage = (recorder.raw or {}).get('usage') or {}
            record.update(failure_reasons=reasons, raw_response=recorder.raw, transport_error=recorder.error,
                          seconds=recorder.seconds)
            with open(path, 'x', encoding='utf-8') as handle:  # never overwrite an earlier raw record
                handle.write(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
            row = ledger.add(request_key=r['request_key'], selection_id=r['selection_id'], arm=r['arm'],
                             status=record['status'], failure_reasons=reasons, input_tokens=usage.get('input_tokens'),
                             output_tokens=usage.get('output_tokens'),
                             finish_reason=(recorder.raw or {}).get('finish_reason'), latency_seconds=recorder.seconds,
                             created_at=record['created_at'], raw_response_path=_portable(path),
                             prompt_version=PROMPT_VERSION, model=config.model,
                             generation_id=record.get('generation_id'),
                             note='review flags: ' + '; '.join(record['review_flags']) if record.get('review_flags') else '')
            if row['attempt_number'] != attempt_number:
                raise RuntimeError('Attempt ledger changed during the run')
            record['role'] = row['role']
            records.append(record)
        latest = records[-1]
        suffix = ''
        if 'role' in latest:
            suffix = f" (attempt {latest['attempt_number']}, {latest['role']}" + (
                ': reported separately, excluded from the primary comparison)' if latest['role'] == 'retry' else ')')
        out(f"[{latest['status']}] {r['selection_id']} / {r['arm']}{suffix}")
        for flag in latest.get('review_flags') or []:
            out(f'    review flag: {flag}')
    summary = {'calls_sent': calls, 'max_calls': max_calls, 'stopped_reason': stopped, 'retry_invalid': retry_invalid,
               'delay_seconds': delay_seconds, 'model': config.model, 'retries': config.retries,
               'records': [{k: v for k, v in rec.items() if k != 'raw_response'} for rec in records]}
    (out_dir / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    if manifest_path is not None:
        export_manifest(ledger, manifest_path, requests)
    out(f'{calls} live call(s) sent; results in {out_dir}')
    return records


def _portable(path):
    from smartbpm.io_utils import portable_path
    return portable_path(path, ROOT)


def import_legacy_runs(ledger, requests, out_root, out=print):
    """Record every sent call found in live_* folders that the ledger lacks, oldest first; idempotent (raw-file path).

    The raw files are the ground truth, so an empty ledger rebuilt with this function is lossless. Pre-ledger runs
    re-sent invalid requests, so later calls for the same request become role 'retry'. A ledger-native file keeps
    its own timestamp and reasons; its file-name attempt number is what the ledger held when it was sent.
    """
    from smartbpm.recommendation_llm import PROMPT_VERSION
    by_pair = {(r['selection_id'], r['arm']): r for r in requests}
    known = {a['raw_response_path'] for a in ledger.attempts()}
    added = []
    # glob is case-insensitive on Windows (it also matches LIVE_RUNS_PAUSED): keep only real run folders
    run_dirs = [d for d in Path(out_root).glob('live_*') if d.is_dir() and re.fullmatch(r'live_\d{8}T\d{6}Z', d.name)]
    for run_dir in sorted(run_dirs, key=lambda d: d.name):
        stamp = datetime.strptime(run_dir.name[5:], '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
        for path in sorted(run_dir.glob('SEL-*.json')):
            record = json.loads(path.read_text(encoding='utf-8'))
            if 'call_number' not in record or _portable(path) in known:
                continue  # not sent, or already recorded
            native = 'attempt_number' in record
            request = by_pair.get((record['selection_id'], record['arm']))
            same = request is not None and request['request_key'] == record['request_key']
            raw = record.get('raw_response') or {}
            if record['status'] == 'invalid_output' and same and raw.get('content') is not None:
                reasons = failure_reasons(raw['content'], request['package'], request['rag'], raw.get('finish_reason'))
            elif record['status'] == 'valid_stored':
                reasons = []
            else:
                reasons = [record.get('validation_error') or record.get('error') or record['status']]
            usage = raw.get('usage') or {}
            if native:
                note = (f"re-recorded from {run_dir.name}; sent as file attempt {record['attempt_number']} by the "
                        'ledger script, numbered here in chronological order')
            else:
                note = (f'backfilled from pre-ledger run {run_dir.name} (run start time; the pre-ledger script '
                        're-sent invalid requests)')
            row = ledger.add(request_key=record['request_key'], selection_id=record['selection_id'], arm=record['arm'],
                             status=record['status'], failure_reasons=reasons, input_tokens=usage.get('input_tokens'),
                             output_tokens=usage.get('output_tokens'), finish_reason=raw.get('finish_reason'),
                             latency_seconds=record.get('seconds'),
                             created_at=record.get('created_at') or stamp.isoformat(timespec='seconds'),
                             raw_response_path=_portable(path), prompt_version=PROMPT_VERSION if same else 'unknown',
                             model='openai/gpt-oss-20b', generation_id=record.get('generation_id'), note=note)
            added.append(row)
            out(f"imported {run_dir.name}: {row['selection_id']} / {row['arm']} -> attempt {row['attempt_number']} "
                f"({row['role']}, {row['status']})")
    return added


def _real_inputs(selections_path):
    from smartbpm.ml_training import forbid_test_reads
    from smartbpm.recommendation_evidence import retrieve
    selections = load_selections(selections_path)
    with forbid_test_reads():  # ML evidence uses validation rows only
        package = retrieve(ROOT, include_ml=selections['include_ml'])
    return package, load_knowledge(ROOT / 'data/rag_knowledge'), selections


def main(argv=None, *, inputs=None, adapter=None, repository=None, ledger=None, sleep=time.sleep, out=print):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='default: build and validate requests, show ledger status, send nothing')
    mode.add_argument('--live', action='store_true', help='send live Groq requests (requires --max-calls and GROQ_API_KEY)')
    mode.add_argument('--retrieval-eval', action='store_true', help='legacy offline retrieval metrics')
    mode.add_argument('--import-legacy-runs', action='store_true',
                      help='backfill the ledger from pre-ledger live_* folders under --out-root; sends nothing')
    mode.add_argument('--status-json', action='store_true',
                      help='print one JSON object with the state of every request under the current prompt; '
                           'needs no key and sends nothing')
    parser.add_argument('--max-calls', type=int, help=f'hard cap on live requests (1..{MAX_LIVE_CALLS}); only with --live')
    parser.add_argument('--retry-invalid', action='store_true',
                        help='with --live only: send ONE retry (attempt 2) for requests whose attempt 1 was invalid')
    parser.add_argument('--delay-seconds', type=float, default=0,
                        help=f'with --live only: wait this long between calls inside one run (0..{MAX_DELAY_SECONDS})')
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
    for flag, given in (('--max-calls', args.max_calls is not None), ('--retry-invalid', args.retry_invalid),
                        ('--delay-seconds', args.delay_seconds != 0)):
        if given and not args.live:
            out(f'Refusing: {flag} is only valid together with --live. Nothing was sent.')
            return 2
    from smartbpm.env_config import load_env
    from smartbpm.recommendation_llm import groq_config, resolve_api_key
    load_env()
    if args.live:
        pause = args.out_root / PAUSE_FILE
        if pause.exists():
            out(f'Refusing: live runs are paused while {pause} exists (delete it to resume). Nothing was sent.')
            return 3
        if args.max_calls is None or not 1 <= args.max_calls <= MAX_LIVE_CALLS:
            out(f'Refusing: --live needs --max-calls between 1 and {MAX_LIVE_CALLS}. Nothing was sent.')
            return 2
        if not 0 <= args.delay_seconds <= MAX_DELAY_SECONDS:
            out(f'Refusing: --delay-seconds must be between 0 and {MAX_DELAY_SECONDS}. Nothing was sent.')
            return 2
        key = resolve_api_key()[0]  # always Groq: this runner reproduces the recorded Groq evaluation
        config = groq_config(key)
        if not key:
            out('Refusing: no Groq key found (GROQ_API_KEY environment variable or a secrets file). Nothing was sent.')
            return 2
    else:
        config = groq_config('')  # identical settings; no credential needed to build requests
    db_path = Path(repository.path) if repository is not None else args.db  # the ledger lives beside the generations
    manifest_path = manifest_path_for(args.out_root)
    package, knowledge, selections = inputs if inputs is not None else _real_inputs(args.selections)
    requests = build_requests(package, knowledge, selections, config)
    if args.import_legacy_runs:
        ledger = ledger if ledger is not None else AttemptLedger(db_path)
        added = import_legacy_runs(ledger, requests, args.out_root, out)
        export_manifest(ledger, manifest_path, requests)
        out(f'{len(added)} legacy attempt(s) imported; manifest {manifest_path}. Nothing was sent.')
        return 0
    if args.status_json:
        out(json.dumps(status_report(requests, ledger if ledger is not None else AttemptLedger(db_path, read_only=True)),
                       ensure_ascii=False))
        return 0
    if not args.live:
        print_dry_run(requests, out, ledger if ledger is not None else AttemptLedger(db_path, read_only=True))
        return 0 if all(r['valid'] for r in requests) else 1
    from smartbpm.recommendation_llm import GroqAdapter
    from smartbpm.recommendation_repository import RecommendationRepository
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    records = run_live(requests, adapter=adapter if adapter is not None else GroqAdapter(), config=config,
             repository=repository if repository is not None else RecommendationRepository(args.db),
             max_calls=args.max_calls, out_dir=args.out_root / f'live_{stamp}', out=out,
             ledger=ledger if ledger is not None else AttemptLedger(db_path), retry_invalid=args.retry_invalid,
             delay_seconds=args.delay_seconds, sleep=sleep, manifest_path=manifest_path)
    if any(rec['status'] == 'not_sent_stopped' for rec in records) or any(
            rec['status'] == 'provider_error' and any(m in rec.get('error', '').lower() for m in STOP_MARKERS)
            for rec in records):
        out('Stopped: Groq refused the run (rate limit or authentication). No further calls were made.')
        return EXIT_PROVIDER_STOP
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='backslashreplace')
    raise SystemExit(main())
