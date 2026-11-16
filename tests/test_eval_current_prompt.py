"""Current (final, v2.3) prompt evaluation: separation from pilots v2.1 and v2.2, mocked 5 selections x 2 arms.

No network. The pilot ledger rows come from the committed manifests (v2.1: pilot 1, v2.2: pilot 2).
"""
import importlib.util
import json
from pathlib import Path
import time

import pytest

from smartbpm.io_utils import canonical
from smartbpm.recommendation_llm import LLMClient, PROMPT_VERSION, groq_config
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_validation import RecommendationError, mock_response, validate_output

ROOT = Path(__file__).resolve().parents[1]
PILOT_MANIFEST = ROOT / 'outputs/eval/attempts_manifest.json'          # pilot 1 export (v2.1)
PILOT2_MANIFEST = ROOT / 'outputs/eval/attempts_manifest_v2.2.json'    # pilot 2 export; its 'attempts' hold v2.1 + v2.2
spec = importlib.util.spec_from_file_location('evaluate_rag_v22', ROOT / 'scripts/evaluate_rag.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.fixture(scope='module')
def inputs():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    return runner._real_inputs(runner.SELECTIONS)


@pytest.fixture(scope='module')
def requests(inputs):
    package, knowledge, selections = inputs
    return runner.build_requests(package, knowledge, selections, groq_config(''))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import requests as http
    monkeypatch.setattr(http, 'post', lambda *a, **k: pytest.fail('Unexpected HTTP request'))


def pilot_attempts():
    return json.loads(PILOT2_MANIFEST.read_text(encoding='utf-8'))['attempts']


def ideal(request):
    """A conformant answer: the deterministic proposal on the selected finding, with correct citations."""
    output = mock_response(request['package'])
    for rec in output['recommendations']:
        passage = request['rag']['passages'][0] if request['rag'] else None
        rec['source_citations'] = [{'source_id': passage['source_id'], 'passage_id': passage['passage_id']}] if passage else []
    return output


class Fixed:
    def __init__(self, content):
        self.content, self.messages = content, []

    def complete(self, *, messages, schema, config):
        self.messages.append(messages)
        return {'content': self.content, 'finish_reason': 'stop', 'usage': {'input_tokens': 10, 'output_tokens': 20}}


# --- The final v2.3 run is separate from pilots v2.1 and v2.2 --------------------------------------------------

@pytest.mark.integration
def test_current_request_keys_are_new_and_the_pilots_cannot_block_them(requests):
    pilot = pilot_attempts()
    assert len(pilot) == 20 and {a['prompt_version'] for a in pilot} == {'2.1', '2.2'}
    assert PROMPT_VERSION == '2.3'
    assert not {r['request_key'] for r in requests} & {a['request_key'] for a in pilot}


def seed_pilot(ledger):
    for a in pilot_attempts():  # the recorded v2.1 + v2.2 pilot rows, copied into an isolated ledger
        ledger.add(**{k: a[k] for k in runner.FIELDS if k not in ('attempt_number', 'role')})


@pytest.mark.integration
def test_current_run_uses_only_its_primary_attempts_in_reports_and_rubric(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    db, out_root = tmp_path / 'eval.sqlite3', tmp_path / 'eval'
    ledger = runner.AttemptLedger(db)
    seed_pilot(ledger)
    out_root.mkdir()
    pilot_copy = out_root / 'attempts_manifest.json'
    pilot_copy.write_bytes(PILOT_MANIFEST.read_bytes())
    pilot2_copy = out_root / 'attempts_manifest_v2.2.json'
    pilot2_copy.write_bytes(PILOT2_MANIFEST.read_bytes())
    lines = []
    runner.main(['--dry-run', '--db', str(db), '--out-root', str(out_root)], inputs=inputs, out=lines.append)
    assert any(l.startswith(f'LEDGER prompt v{PROMPT_VERSION}: 0/10 requests done') and '10 remaining' in l for l in lines)
    assert any(l.startswith('PILOT 20 earlier attempt(s)') and '(v2.1, v2.2)' in l
               and 'excluded from the main comparison' in l for l in lines)

    class Mixed:  # first two answers invalid, the rest valid abstentions
        calls = 0

        def complete(self, **kwargs):
            Mixed.calls += 1
            content = json.dumps({'recommendations': [], 'abstention_reason': ''}) if Mixed.calls <= 2 else \
                json.dumps({'recommendations': [], 'abstention_reason': 'Insufficient evidence for this test fixture.'})
            return {'content': content, 'finish_reason': 'stop', 'usage': {'input_tokens': 1, 'output_tokens': 1}}
    repository = RecommendationRepository(db)
    common = ['--db', str(db), '--out-root', str(out_root)]
    runner.main(['--live', '--max-calls', '10'] + common, inputs=inputs, adapter=Mixed(), repository=repository,
                sleep=lambda s: None, out=lambda *_: None)
    assert Mixed.calls == 10  # the 20 pilot attempts did not block a single current request
    time.sleep(1.1)
    runner.main(['--live', '--max-calls', '2', '--retry-invalid'] + common, inputs=inputs, adapter=Mixed(),
                repository=repository, sleep=lambda s: None, out=lambda *_: None)
    assert Mixed.calls == 12

    requests = runner.build_requests(*inputs, groq_config(''))
    comparison = runner.comparison_set(ledger, requests)
    assert len(comparison) == 10 and {(a['role'], a['prompt_version']) for a in comparison} == {('primary', '2.3')}
    assert [a['status'] for a in comparison].count('invalid_output') == 2  # primaries stay; retries never replace them
    manifest = json.loads((out_root / 'attempts_manifest_v2.3.json').read_text(encoding='utf-8'))
    assert [a['sequence'] for a in manifest['primary_comparison']] == [a['sequence'] for a in comparison]
    assert {r['raw_response_path'] for r in manifest['rubric_sheet']} == {a['raw_response_path'] for a in comparison}
    assert len(manifest['rubric_sheet']) == 10 and all(set(r['scores']) == set(runner.RUBRIC) for r in manifest['rubric_sheet'])
    reasons = sorted(e['excluded_because'] for e in manifest['excluded'])
    assert reasons.count('pilot – excluded from the main comparison') == 20 and reasons.count('role retry') == 2
    assert pilot_copy.read_bytes() == PILOT_MANIFEST.read_bytes()  # the pilot exports are never rewritten
    assert pilot2_copy.read_bytes() == PILOT2_MANIFEST.read_bytes()


# --- 5 selections x 2 arms through the v2.3 prompt build with an ideal mocked answer ---------------------------

@pytest.mark.integration
def test_ideal_answers_pass_for_all_ten_requests_under_v2_3(requests, tmp_path):
    assert len(requests) == 10
    repository = RecommendationRepository(tmp_path / 'r.sqlite3')
    for request in requests:
        adapter = Fixed(canonical(ideal(request)))
        result = generate_recommendations(request['package'], LLMClient(groq_config('TEST-ONLY'), adapter), repository,
                                          rag=request['rag'])
        system = adapter.messages[0][0]['content']
        rag = request['arm'] == 'groq_rag'
        assert system.startswith('SmartBPM AI Process Improvement Analyst. Prompt version 2.3.')
        assert ('RAG context is enabled' in system) == rag
        assert ('You MUST cite at least one retrieved passage ID' in system) == rag  # each arm: only its own rule
        assert ('source_citations must be an empty list.' in system) == (not rag)
        assert 'EXAMPLE ONLY' not in system and '-0.1' not in system and '-0.2' not in system
        assert result['metadata']['prompt_version'] == '2.3' and result['request_key'] == request['request_key']
        assert len(result['output']['recommendations']) == 1, request['selection_id']


def mutate(request, **changes):
    output = ideal(request)
    output['recommendations'][0].update(changes)
    return output


def by_pair(requests, selection, arm):
    return next(r for r in requests if (r['selection_id'], r['arm']) == (selection, arm))


@pytest.mark.integration
def test_each_known_pilot_mistake_fails_with_the_right_reason(requests):
    only = by_pair(requests, 'SEL-A-payment-end', 'groq_only')
    rag = by_pair(requests, 'SEL-A-payment-end', 'groq_rag')
    sel_b = by_pair(requests, 'SEL-B-supervisor-to-payment', 'groq_only')
    evidence_id = only['package']['evidence'][-1]['evidence_id']
    top_level_title = ideal(only)
    top_level_title['title'] = top_level_title['recommendations'][0].pop('title')
    cases = [
        (only, top_level_title, 'does not match recommendation schema'),
        (only, mutate(only, source_citations=[{'source_id': 'S1', 'passage_id': evidence_id}]), 'does not match recommendation schema'),
        (only, mutate(only, source_citations=[{'source_id': 'S1', 'passage_id': 'OFF-002'}]), 'Source citations require a saved RAG context'),
        (rag, mutate(rag, source_citations=[{'source_id': 'S1', 'passage_id': 'OFF-999'}]), 'Citation does not refer to a retrieved passage'),
        (rag, mutate(rag, source_citations=[]), 'RAG recommendation requires retrieved source citations'),
        (only, mutate(only, suggested_change='Investigate a proportional shortening of the gap, targeting a 20% reduction.'),
         'No numerical claims'),
        (only, mutate(only, suggested_change='Apply a proportional reduction to the recorded elapsed gap on this transition.'),
         'framed as an investigation'),
        (only, mutate(only, assumptions=['Assumes the recorded gap reflects avoidable waiting that owners could shorten.']),
         'Explicit hypothetical assumption required'),
        (sel_b, mutate(sel_b, affected_activities=['Request Payment', 'Payment Handled'], target_activity='Payment Handled'),
         'Proposed transition or activity is not the selected finding it cites'),
    ]
    for request, output, reason in cases:
        with pytest.raises(RecommendationError, match=reason):
            validate_output(canonical(output), request['package'], rag=request['rag'])
        first = runner.failure_reasons(canonical(output), request['package'], request['rag'])[0]
        assert first.startswith('validator: ') and reason in first


@pytest.mark.integration
def test_off_target_proposal_gets_the_binding_screen(requests):
    sel_b = by_pair(requests, 'SEL-B-supervisor-to-payment', 'groq_only')
    output = mutate(sel_b, affected_activities=['Request Payment', 'Payment Handled'], target_activity='Payment Handled')
    reasons = runner.failure_reasons(canonical(output), sel_b['package'])
    assert any(r.startswith('screen: proposed transition/activity is not a selected finding it cites') for r in reasons)


@pytest.mark.integration
def test_abstention_quoting_a_finding_id_is_valid_but_flagged_for_review(inputs, requests, tmp_path, monkeypatch):
    """Not a validation rule (only one new check was added): the eval runner flags it for Block 6 review."""
    only = by_pair(requests, 'SEL-A-payment-end', 'groq_only')
    finding = next(e['evidence_id'] for e in only['package']['evidence'] if e['kind'] == 'observed_gap')
    text = json.dumps({'recommendations': [], 'abstention_reason':
                       f'The observed_gap evidence ({finding}) does not provide a distinct finding.'})
    assert validate_output(text, only['package']) is not None
    assert runner.review_flags(text) == [f"abstention quotes finding ID(s) ['{finding}']: check that no selected "
                                         'finding supports a change']
    assert runner.review_flags(json.dumps(ideal(only))) == []
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    lines = []
    runner.main(['--live', '--max-calls', '1', '--db', str(tmp_path / 'e.sqlite3'), '--out-root', str(tmp_path / 'eval')],
                inputs=inputs, adapter=Fixed(text),
                repository=RecommendationRepository(tmp_path / 'e.sqlite3'), sleep=lambda s: None, out=lines.append)
    assert any(l.startswith('    review flag: abstention quotes finding ID') for l in lines)
    row = runner.AttemptLedger(tmp_path / 'e.sqlite3').attempts()[0]
    assert row['status'] == 'valid_stored' and row['note'].startswith('review flags: abstention quotes finding ID')


# --- --status-json (read by scripts/run_gated_live.ps1) ---------------------------------------------------------

def status(inputs, db, out_root):
    lines = []
    assert runner.main(['--status-json', '--db', str(db), '--out-root', str(out_root)], inputs=inputs,
                       adapter=Fixed('unused'), out=lines.append) == 0
    assert len(lines) == 1  # exactly one JSON object on stdout, so the PowerShell script can parse it
    return json.loads(lines[0])


@pytest.mark.integration
def test_status_json_without_key_and_without_sending(inputs, tmp_path, monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    db = tmp_path / 'eval.sqlite3'
    runner.AttemptLedger(db)  # empty ledger
    seed_pilot(runner.AttemptLedger(db))  # v2.1 pilot rows must not count
    report = status(inputs, db, tmp_path / 'eval')
    assert report['prompt_version'] == '2.3'
    assert report['totals'] == {'requests': 10, 'valid': 0, 'invalid': 0, 'remaining': 10, 'sent': 0}
    first = report['requests'][0]
    assert first == {'selection_id': 'SEL-A-payment-end', 'arm': 'groq_only', 'state': 'remaining', 'attempt_number': None,
                     'role': None, 'retries': [], 'no_response_attempts': 0, 'request_buildable': True}
    assert not (tmp_path / 'eval').exists()  # read-only: no run folder, no manifest


@pytest.mark.integration
def test_status_json_reports_primary_state_attempt_and_role(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    db, out_root = tmp_path / 'eval.sqlite3', tmp_path / 'eval'
    repository = RecommendationRepository(db)
    invalid = json.dumps({'recommendations': [], 'abstention_reason': ''})
    valid = json.dumps({'recommendations': [], 'abstention_reason': 'Insufficient evidence for this test fixture.'})
    common = ['--db', str(db), '--out-root', str(out_root)]
    runner.main(['--live', '--max-calls', '1'] + common, inputs=inputs, adapter=Fixed(invalid), repository=repository,
                sleep=lambda s: None, out=lambda *_: None)
    time.sleep(1.1)
    runner.main(['--live', '--max-calls', '1'] + common, inputs=inputs, adapter=Fixed(valid), repository=repository,
                sleep=lambda s: None, out=lambda *_: None)
    time.sleep(1.1)
    runner.main(['--live', '--max-calls', '1', '--retry-invalid'] + common, inputs=inputs, adapter=Fixed(valid),
                repository=repository, sleep=lambda s: None, out=lambda *_: None)
    monkeypatch.delenv('GROQ_API_KEY')
    report = status(inputs, db, out_root)
    rows = {(r['selection_id'], r['arm']): r for r in report['requests']}
    only, rag = rows[('SEL-A-payment-end', 'groq_only')], rows[('SEL-A-payment-end', 'groq_rag')]
    assert (only['state'], only['attempt_number'], only['role'], only['retries']) == ('invalid', 1, 'primary', ['valid_stored'])
    assert (rag['state'], rag['attempt_number'], rag['role']) == ('valid', 1, 'primary')
    assert report['totals'] == {'requests': 10, 'valid': 1, 'invalid': 1, 'remaining': 8, 'sent': 3}


@pytest.mark.integration
def test_live_exits_4_when_groq_stops_the_run(inputs, tmp_path, monkeypatch):
    from smartbpm.recommendation_llm import ProviderError

    class RateLimited:
        def complete(self, **kwargs):
            raise ProviderError('Groq rate limit reached. Wait before explicitly trying again; no automatic retry was made.')
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    db = tmp_path / 'eval.sqlite3'
    lines = []
    code = runner.main(['--live', '--max-calls', '2', '--db', str(db), '--out-root', str(tmp_path / 'eval')], inputs=inputs,
                       adapter=RateLimited(), repository=RecommendationRepository(db), sleep=lambda s: None, out=lines.append)
    assert code == runner.EXIT_PROVIDER_STOP == 4 and lines[-1].startswith('Stopped: Groq refused the run')
    ok = runner.main(['--live', '--max-calls', '1', '--db', str(db), '--out-root', str(tmp_path / 'eval2')], inputs=inputs,
                     adapter=Fixed(json.dumps({'recommendations': [], 'abstention_reason': 'Insufficient evidence here.'})),
                     repository=RecommendationRepository(db), sleep=lambda s: None, out=lambda *_: None)
    assert ok == 0
