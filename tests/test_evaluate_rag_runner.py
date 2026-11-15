"""scripts/evaluate_rag.py: dry-run by default, live only with --live + cap; all transport mocked."""
import importlib.util
import json
from pathlib import Path
import time

import pytest

from smartbpm.recommendation_llm import PROMPT_VERSION, ProviderError, groq_config
from smartbpm.recommendation_repository import RecommendationRepository

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('evaluate_rag_runner', ROOT / 'scripts/evaluate_rag.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
ABSTAIN = json.dumps({'recommendations': [], 'abstention_reason': 'Insufficient evidence for a justified hypothesis in this test.'})
RATE_LIMIT = 'Groq rate limit reached. Wait before explicitly trying again; no automatic retry was made.'
AUTH = 'Groq authentication or access failed. Check the backend GROQ_API_KEY and model access.'


@pytest.fixture(scope='module')
def inputs():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    return runner._real_inputs(runner.SELECTIONS)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import requests
    monkeypatch.setattr(requests, 'post', lambda *a, **k: pytest.fail('Unexpected HTTP request'))


NEITHER = json.dumps({'recommendations': [], 'abstention_reason': ''})  # parses, but fails validation


class FakeGroq:
    def __init__(self, fail_on=None, error=RATE_LIMIT, content=ABSTAIN):
        self.calls, self.fail_on, self.error, self.content = 0, fail_on, error, content

    def complete(self, **kwargs):
        self.calls += 1
        if self.calls == self.fail_on:
            raise ProviderError(self.error)
        return {'content': self.content, 'finish_reason': 'stop', 'usage': {'input_tokens': 100, 'output_tokens': 50}}


def run(argv, inputs, tmp_path, adapter=None, repository=None, sleep=None):
    lines = []
    extra = ['--out-root', str(tmp_path / 'eval')] + ([] if repository is not None else ['--db', str(tmp_path / 'db.sqlite3')])
    code = runner.main(argv + extra, inputs=inputs, adapter=adapter, repository=repository,
                       sleep=sleep or (lambda s: pytest.fail('unexpected sleep')), out=lines.append)
    return code, lines


def summary_of(run_dir):
    return json.loads((run_dir / 'summary.json').read_text(encoding='utf-8'))


@pytest.mark.integration
def test_selections_resolve_to_exactly_one_item_per_rule(inputs):
    package, _, selections = inputs
    assert len(selections['selections']) == 5
    for selection in selections['selections']:
        ids = runner.resolve(package, selection)
        assert len(ids) == len(selection['evidence']) == len(set(ids))
    with pytest.raises(ValueError, match='matched 0'):
        runner.resolve(package, {'id': 'X', 'evidence': [{'kind': 'observed_gap', 'source': 'A', 'target': 'B'}]})


@pytest.mark.integration
def test_dry_run_builds_and_validates_ten_requests_without_sending(inputs, tmp_path, monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    code, lines = run([], inputs, tmp_path)
    assert code == 0 and lines[-1] == 'Dry run only: nothing was sent.'
    assert lines[-2].startswith('TOTAL 10/10 valid requests')
    package, knowledge, selections = inputs
    requests = runner.build_requests(package, knowledge, selections, groq_config(''))
    assert len(requests) == 10 and all(r['valid'] for r in requests)
    assert all(r['estimated_input_tokens'] + 2048 + 256 <= 8192 for r in requests)
    assert all(r['passages'] for r in requests if r['arm'] == 'groq_rag')
    assert all(not r['passages'] for r in requests if r['arm'] == 'groq_only')
    assert len({r['request_key'] for r in requests}) == 10
    assert not (tmp_path / 'eval').exists()
    assert runner.main(['--dry-run', '--out-root', str(tmp_path / 'eval')], inputs=inputs, out=lambda *_: None) == 0


@pytest.mark.parametrize('argv,message', [
    (['--max-calls', '3'], 'only valid together with --live'),
    (['--live'], 'needs --max-calls'),
    (['--live', '--max-calls', '0'], 'needs --max-calls'),
    (['--live', '--max-calls', '11'], 'needs --max-calls'),
    (['--live', '--max-calls', '3'], 'GROQ_API_KEY is not set'),
])
def test_refuses_without_live_flag_cap_or_key(argv, message, tmp_path, monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    adapter = FakeGroq()
    code, lines = run(argv, ('unused', 'unused', 'unused'), tmp_path, adapter=adapter)
    assert code == 2 and message in lines[0] and 'Nothing was sent' in lines[0] and adapter.calls == 0
    assert not (tmp_path / 'eval').exists()


@pytest.mark.integration
def test_live_respects_cap_saves_raw_responses_and_skips_stored(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    repository = RecommendationRepository(tmp_path / 'eval.sqlite3')
    first = FakeGroq()
    assert run(['--live', '--max-calls', '3'], inputs, tmp_path, first, repository)[0] == 0
    assert first.calls == 3
    run_dir = next((tmp_path / 'eval').glob('live_*'))
    summary = summary_of(run_dir)
    statuses = [r['status'] for r in summary['records']]
    assert statuses.count('valid_stored') == 3 and statuses.count('not_sent_call_cap') == 7
    assert summary['retries'] == 0 and summary['calls_sent'] == 3
    assert 'TEST-ONLY' not in (run_dir / 'summary.json').read_text(encoding='utf-8')
    saved = [json.loads(p.read_text(encoding='utf-8')) for p in run_dir.glob('SEL-*.json')]
    assert len(saved) == 3 and all(s['raw_response']['content'] == ABSTAIN and s['seconds'] >= 0 for s in saved)
    time.sleep(1.1)  # the next run gets its own UTC-second folder
    second = FakeGroq()
    run(['--live', '--max-calls', '10'], inputs, tmp_path, second, repository)
    assert second.calls == 7  # the 3 stored requests are skipped: no duplicate calls
    statuses = [r['status'] for r in summary_of(sorted((tmp_path / 'eval').glob('live_*'))[-1])['records']]
    assert statuses.count('skipped_existing_valid_result') == 3 and statuses.count('valid_stored') == 7


@pytest.mark.integration
@pytest.mark.parametrize('error', [RATE_LIMIT, AUTH])
def test_live_stops_on_429_or_401_without_retry(inputs, tmp_path, monkeypatch, error):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    adapter = FakeGroq(fail_on=2, error=error)
    run(['--live', '--max-calls', '10'], inputs, tmp_path, adapter, RecommendationRepository(tmp_path / 'e.sqlite3'))
    assert adapter.calls == 2
    summary = summary_of(next((tmp_path / 'eval').glob('live_*')))
    statuses = [r['status'] for r in summary['records']]
    assert statuses[:2] == ['valid_stored', 'provider_error'] and set(statuses[2:]) == {'not_sent_stopped'}
    assert summary['stopped_reason'] == error


def test_run_live_rejects_more_than_ten_calls(tmp_path):
    with pytest.raises(ValueError):
        runner.run_live([], adapter=FakeGroq(), config=groq_config('x'), repository=None, max_calls=11, out_dir=tmp_path / 'x')


# --- Exactly-once attempt ledger --------------------------------------------------------------------------------

def ledger_of(tmp_path):
    return runner.AttemptLedger(tmp_path / 'eval.sqlite3')


def live(argv, inputs, tmp_path, adapter, sleep=None):
    time.sleep(1.1)  # each run gets its own UTC-second folder
    return run(['--live'] + argv, inputs, tmp_path, adapter, RecommendationRepository(tmp_path / 'eval.sqlite3'), sleep)


@pytest.mark.integration
def test_invalid_output_is_recorded_and_never_resent(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    first = FakeGroq(content=NEITHER)
    live(['--max-calls', '10'], inputs, tmp_path, first)
    assert first.calls == 10
    attempts = ledger_of(tmp_path).attempts()
    assert len(attempts) == 10
    assert {(a['status'], a['role'], a['attempt_number']) for a in attempts} == {('invalid_output', 'primary', 1)}
    assert all(a['failure_reasons'][0].startswith('validator: Return proposals or an abstention') for a in attempts)
    assert all(a['input_tokens'] == 100 and a['output_tokens'] == 50 and a['latency_seconds'] >= 0 for a in attempts)
    assert all(Path(a['raw_response_path']).exists() for a in attempts)  # tmp paths are outside ROOT: absolute
    second = FakeGroq()
    code, lines = live(['--max-calls', '10'], inputs, tmp_path, second)
    assert second.calls == 0 and len(ledger_of(tmp_path).attempts()) == 10
    assert sum('[skipped_existing_invalid_result]' in line for line in lines) == 10
    manifest = json.loads((tmp_path / f'eval/attempts_manifest_v{PROMPT_VERSION}.json').read_text(encoding='utf-8'))
    assert {r['primary_status'] for r in manifest['requests']} == {'invalid_output'} and len(manifest['attempts']) == 10


@pytest.mark.integration
def test_retry_invalid_creates_attempt_2_reported_separately_and_only_once(inputs, tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    live(['--max-calls', '2'], inputs, tmp_path, FakeGroq(content=NEITHER))
    retry = FakeGroq()
    code, lines = live(['--max-calls', '10', '--retry-invalid'], inputs, tmp_path, retry)
    # the 2 invalid requests get one retry each; the 8 unanswered ones are sent as their primary attempt
    assert retry.calls == 10
    attempts = ledger_of(tmp_path).attempts()
    retries = [a for a in attempts if a['role'] == 'retry']
    assert len(retries) == 2 and all(a['attempt_number'] == 2 and a['status'] == 'valid_stored' for a in retries)
    retried_keys = {a['request_key'] for a in retries}
    firsts = [a for a in attempts if a['request_key'] in retried_keys and a['attempt_number'] == 1]
    assert [a['status'] for a in firsts] == ['invalid_output'] * 2 and {a['role'] for a in firsts} == {'primary'}
    assert sum('excluded from the primary comparison' in line for line in lines) == 2
    manifest = json.loads((tmp_path / f'eval/attempts_manifest_v{PROMPT_VERSION}.json').read_text(encoding='utf-8'))
    retried = [r for r in manifest['requests'] if r['retries']]
    assert len(retried) == 2
    assert all(r['primary_status'] == 'invalid_output' and r['retries'] == ['valid_stored'] for r in retried)
    third = FakeGroq()
    live(['--max-calls', '10', '--retry-invalid'], inputs, tmp_path, third)
    assert third.calls == 0  # every request answered; a valid retry is final
    db = sqlite3.connect(tmp_path / 'eval.sqlite3')
    try:
        for statement in ("UPDATE eval_attempts SET status='valid_stored' WHERE attempt_number=1",
                          'DELETE FROM eval_attempts'):
            with pytest.raises(sqlite3.DatabaseError, match='immutable'):
                db.execute(statement)
    finally:
        db.close()


@pytest.mark.integration
def test_no_third_attempt_after_two_invalid(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    live(['--max-calls', '1'], inputs, tmp_path, FakeGroq(content=NEITHER))
    live(['--max-calls', '1', '--retry-invalid'], inputs, tmp_path, FakeGroq(content=NEITHER))
    again = FakeGroq()
    code, lines = live(['--max-calls', '1', '--retry-invalid'], inputs, tmp_path, again)
    first_key = ledger_of(tmp_path).attempts()[0]['request_key']
    assert [a['attempt_number'] for a in ledger_of(tmp_path).attempts(first_key)] == [1, 2]
    assert lines[0] == '[skipped_existing_invalid_result] SEL-A-payment-end / groq_only'
    assert again.calls == 1  # the cap went to the next unanswered request instead


@pytest.mark.integration
def test_delay_is_applied_between_calls_only(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    waits = []
    adapter = FakeGroq()
    code, lines = live(['--max-calls', '3', '--delay-seconds', '70'], inputs, tmp_path, adapter, sleep=waits.append)
    assert adapter.calls == 3 and waits == [70, 70]  # before calls 2 and 3; never before the first or after the last
    assert sum(line == 'waiting 70 s before the next call' for line in lines) == 2
    assert summary_of(next((tmp_path / 'eval').glob('live_*')))['delay_seconds'] == 70


@pytest.mark.integration
def test_cap_counts_retries_and_primaries_together(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    live(['--max-calls', '4'], inputs, tmp_path, FakeGroq(content=NEITHER))
    adapter = FakeGroq()
    live(['--max-calls', '5', '--retry-invalid'], inputs, tmp_path, adapter)
    assert adapter.calls == 5 and len(ledger_of(tmp_path).attempts()) == 9
    statuses = [r['status'] for r in summary_of(sorted((tmp_path / 'eval').glob('live_*'))[-1])['records']]
    assert statuses.count('not_sent_call_cap') == 5


@pytest.mark.integration
def test_provider_error_is_logged_but_is_not_the_answer(inputs, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    live(['--max-calls', '10'], inputs, tmp_path, FakeGroq(fail_on=1))  # 429 on the first call: the run stops
    rows = ledger_of(tmp_path).attempts()
    assert [(r['status'], r['role'], r['attempt_number']) for r in rows] == [('provider_error', 'no_response', 1)]
    assert rows[0]['failure_reasons'] == [f'provider: {RATE_LIMIT}']
    adapter = FakeGroq()
    live(['--max-calls', '1'], inputs, tmp_path, adapter)
    rows = ledger_of(tmp_path).attempts(rows[0]['request_key'])
    assert adapter.calls == 1 and [(r['role'], r['attempt_number']) for r in rows] == [('no_response', 1), ('primary', 2)]


@pytest.mark.integration
def test_rebuilt_ledger_orders_native_and_legacy_files_chronologically(inputs, tmp_path, monkeypatch):
    """A ledger-native file sent before the backfill must not keep 'attempt 1' after a chronological rebuild."""
    import sqlite3
    package, knowledge, selections = inputs
    only = runner.build_requests(package, knowledge, selections, groq_config(''))[0]
    legacy = tmp_path / 'eval' / 'live_20261113T100000Z'
    legacy.mkdir(parents=True)
    (legacy / 'SEL-A-payment-end__groq_only.json').write_text(json.dumps(legacy_record(only, 'invalid_output', NEITHER)), encoding='utf-8')
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    live(['--max-calls', '1', '--retry-invalid'], inputs, tmp_path, FakeGroq(content=NEITHER))  # ledger still empty
    assert ledger_of(tmp_path).attempts()[0]['raw_response_path'].endswith('__attempt1.json')
    with sqlite3.connect(tmp_path / 'eval.sqlite3') as db:
        db.execute('DROP TABLE eval_attempts')  # repair path: the raw files are the ground truth
    runner.import_legacy_runs(ledger_of(tmp_path), [only], tmp_path / 'eval', out=lambda *_: None)
    rows = ledger_of(tmp_path).attempts()
    assert [(Path(r['raw_response_path']).parent.name == legacy.name, r['attempt_number'], r['role']) for r in rows] \
        == [(True, 1, 'primary'), (False, 2, 'retry')]
    assert 're-recorded from' in rows[1]['note'] and rows[1]['failure_reasons'][0].startswith('validator:')


def test_pause_file_blocks_live_before_the_key_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    (tmp_path / 'eval').mkdir()
    (tmp_path / 'eval' / runner.PAUSE_FILE).write_text('paused', encoding='utf-8')
    adapter = FakeGroq()
    code, lines = run(['--live', '--max-calls', '1'], ('unused', 'unused', 'unused'), tmp_path, adapter=adapter)
    assert code == 3 and 'paused' in lines[0] and 'Nothing was sent' in lines[0] and adapter.calls == 0


@pytest.mark.parametrize('argv,message', [
    (['--retry-invalid'], '--retry-invalid is only valid together with --live'),
    (['--delay-seconds', '70'], '--delay-seconds is only valid together with --live'),
    (['--live', '--max-calls', '3', '--delay-seconds', '3601'], '--delay-seconds must be between'),
    (['--live', '--max-calls', '3', '--delay-seconds', '-1'], '--delay-seconds must be between'),
])
def test_refuses_retry_or_delay_without_live(argv, message, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'TEST-ONLY-DO-NOT-USE')
    adapter = FakeGroq()
    code, lines = run(argv, ('unused', 'unused', 'unused'), tmp_path, adapter=adapter)
    assert code == 2 and message in lines[0] and 'Nothing was sent' in lines[0] and adapter.calls == 0


# --- Backfill of the pre-ledger runs and failure reasons --------------------------------------------------------

def legacy_record(request, status, content):
    return {'selection_id': request['selection_id'], 'arm': request['arm'], 'request_key': request['request_key'],
            'evidence_ids': request['evidence_ids'], 'passages': request['passages'], 'call_number': 1, 'status': status,
            'raw_response': {'content': content, 'finish_reason': 'stop', 'usage': {'input_tokens': 9, 'output_tokens': 8}},
            'seconds': 1.5}


@pytest.mark.integration
def test_import_legacy_runs_backfills_primary_then_retry_idempotently(inputs, tmp_path):
    package, knowledge, selections = inputs
    requests = {(r['selection_id'], r['arm']): r for r in runner.build_requests(package, knowledge, selections, groq_config(''))}
    only, rag = requests[('SEL-A-payment-end', 'groq_only')], requests[('SEL-A-payment-end', 'groq_rag')]
    calls = [('20261113T162258Z', only, 'invalid_output', NEITHER), ('20261113T162416Z', only, 'valid_stored', ABSTAIN),
             ('20261113T162532Z', rag, 'invalid_output', NEITHER), ('20261113T162651Z', rag, 'invalid_output', NEITHER)]
    for stamp, request, status, content in calls:
        folder = tmp_path / 'eval' / f'live_{stamp}'
        folder.mkdir(parents=True)
        (folder / f"{request['selection_id']}__{request['arm']}.json").write_text(
            json.dumps(legacy_record(request, status, content)), encoding='utf-8')
        (folder / 'summary.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'eval' / runner.PAUSE_FILE).write_text('paused', encoding='utf-8')  # must not be read as a run folder
    code, lines = run(['--import-legacy-runs'], inputs, tmp_path)
    assert code == 0 and lines[-1].startswith('4 legacy attempt(s) imported') and 'Nothing was sent' in lines[-1]
    ledger = runner.AttemptLedger(tmp_path / 'db.sqlite3')
    got = [(a['arm'], a['attempt_number'], a['role'], a['status']) for a in ledger.attempts()]
    assert got == [('groq_only', 1, 'primary', 'invalid_output'), ('groq_only', 2, 'retry', 'valid_stored'),
                   ('groq_rag', 1, 'primary', 'invalid_output'), ('groq_rag', 2, 'retry', 'invalid_output')]
    first = ledger.attempts()[0]
    assert first['created_at'] == '2026-11-13T16:22:58+00:00' and 'backfilled from pre-ledger run' in first['note']
    assert first['failure_reasons'][0].startswith('validator: Return proposals or an abstention reason')
    assert run(['--import-legacy-runs'], inputs, tmp_path)[1][-1].startswith('0 legacy attempt(s) imported')
    code, lines = run(['--dry-run'], inputs, tmp_path)
    ledger_line = next(line for line in lines if line.startswith('LEDGER'))
    assert ledger_line.startswith(f'LEDGER prompt v{PROMPT_VERSION}: 2/10 requests done') and '4 live call(s) recorded for these requests' in ledger_line
    assert lines[-2].startswith('TOTAL 10/10 valid requests') and lines[-1] == 'Dry run only: nothing was sent.'


@pytest.mark.integration
def test_failure_reasons_name_the_rule_and_the_triggering_text(inputs):
    from smartbpm.recommendation_validation import mock_response
    package, knowledge, selections = inputs
    request = runner.build_requests(package, knowledge, selections, groq_config(''))[0]  # SEL-A / groq_only
    gap = next(e for e in request['package']['evidence'] if e['kind'] == 'observed_gap')
    good = mock_response(dict(request['package'], evidence=[gap]))['recommendations'][0]

    def text(rec):
        return json.dumps({'recommendations': [rec], 'abstention_reason': ''})
    assert runner.failure_reasons(text(good), request['package']) == []
    bad = dict(good, suggested_change='Apply a proportional shortening, targeting a 20% reduction.',
               assumptions=['Assumes the gap is shortened.'], source_citations=[{'source_id': 'S1', 'passage_id': 'OFF-002'}])
    reasons = runner.failure_reasons(text(bad), request['package'])
    assert reasons[0].startswith('validator: ')
    assert any('citations' in r for r in reasons)
    assert any('number or % in prose in suggested_change' in r and '20%' in r for r in reasons)
    assert any('"hypothetical"' in r for r in reasons) and any('lacks investigate' in r for r in reasons)
    off_target = dict(good, affected_activities=['Request Payment', 'Invented activity'], target_activity='Invented activity')
    assert any('activities not in the cited evidence' in r and 'Invented activity' in r
               for r in runner.failure_reasons(text(off_target), request['package']))
    nested = runner.failure_reasons(json.dumps({'title': 'x', 'recommendations': [{'intervention_type': 'x'}],
                                                'abstention_reason': ''}), request['package'])
    assert any('malformed recommendation object' in r for r in nested)
    assert any('format' in r for r in runner.failure_reasons('Thinking... {"a": 1}', request['package']))
    assert any('truncated' in r for r in runner.failure_reasons('{"recommendations": [', request['package'],
                                                                finish_reason='length'))
