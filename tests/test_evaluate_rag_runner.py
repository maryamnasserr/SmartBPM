"""scripts/evaluate_rag.py: dry-run by default, live only with --live + cap; all transport mocked."""
import importlib.util
import json
from pathlib import Path
import time

import pytest

from smartbpm.recommendation_llm import ProviderError, groq_config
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


class FakeGroq:
    def __init__(self, fail_on=None, error=RATE_LIMIT):
        self.calls, self.fail_on, self.error = 0, fail_on, error

    def complete(self, **kwargs):
        self.calls += 1
        if self.calls == self.fail_on:
            raise ProviderError(self.error)
        return {'content': ABSTAIN, 'finish_reason': 'stop', 'usage': {'input_tokens': 100, 'output_tokens': 50}}


def run(argv, inputs, tmp_path, adapter=None, repository=None):
    lines = []
    code = runner.main(argv + ['--out-root', str(tmp_path / 'eval')], inputs=inputs, adapter=adapter,
                       repository=repository, out=lines.append)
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
