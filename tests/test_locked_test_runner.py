"""Locked-test preparation: bootstrap CIs and scripts/run_locked_test.py. The TEST partition is never read here.

Everything runs on synthetic data or the VALIDATION partition. Refusal tests make any parquet/model read fail the
test immediately, proving that refusals happen before data is touched.
"""
import importlib.util
import json
from pathlib import Path
import re

import numpy as np
import pytest

from smartbpm.ml_bootstrap import METRICS, bootstrap_ci

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('run_locked_test', ROOT / 'scripts/run_locked_test.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
BLANK = 'Authorised by: ____________________  Date: ____________'


# --- bootstrap ------------------------------------------------------------------------------------------------

def synthetic(n=400, seed=1):
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < 0.3).astype(int)
    p = np.clip(0.3 * y + rng.random(n) * 0.7, 0, 1)
    return y, p


def test_bootstrap_is_reproducible_and_contains_the_point_estimate():
    y, p = synthetic()
    first, second = bootstrap_ci(y, p, 0.5, n_resamples=300, seed=42), bootstrap_ci(y, p, 0.5, n_resamples=300, seed=42)
    assert first == second
    assert bootstrap_ci(y, p, 0.5, n_resamples=300, seed=7)['intervals'] != first['intervals']
    for name in METRICS:
        ci = first['intervals'][name]
        assert ci['low'] <= ci['point'] <= ci['high'] and 0 <= ci['low'] < ci['high'] <= 1
    assert first['used_resamples'] + first['skipped_single_class_resamples'] == 300


def test_bootstrap_perfect_separation_gives_degenerate_intervals():
    y = np.array([0] * 50 + [1] * 50)
    p = np.array([0.1] * 50 + [0.9] * 50)
    result = bootstrap_ci(y, p, 0.5, n_resamples=200)
    for name in METRICS:
        assert result['intervals'][name] == {'point': 1.0, 'low': 1.0, 'high': 1.0}


def test_bootstrap_counts_single_class_resamples_and_rejects_bad_input():
    y = np.array([1] + [0] * 9)
    p = np.linspace(0.1, 0.9, 10)
    result = bootstrap_ci(y, p, 0.5, n_resamples=200, seed=3)
    assert result['skipped_single_class_resamples'] > 0 and result['used_resamples'] < 200
    with pytest.raises(ValueError, match='Both classes'):
        bootstrap_ci(np.zeros(10, int), p, 0.5, n_resamples=200)
    with pytest.raises(ValueError, match='resamples'):
        bootstrap_ci(*synthetic(), 0.5, n_resamples=10)


# --- refusals: no data or model may be read --------------------------------------------------------------------

@pytest.fixture
def no_reads(monkeypatch):
    import joblib
    import pandas as pd
    monkeypatch.setattr(pd, 'read_parquet', lambda *a, **k: pytest.fail('Data was read during a refusal'))
    monkeypatch.setattr(joblib, 'load', lambda *a, **k: pytest.fail('A model was loaded during a refusal'))


def protocol(tmp_path, line):
    text = (ROOT / 'docs/LOCKED_TEST_PROTOCOL.md').read_text(encoding='utf-8')
    assert BLANK in text
    path = tmp_path / 'PROTOCOL.md'
    path.write_text(text.replace(BLANK, line), encoding='utf-8')
    return path


def run(argv, tmp_path):
    lines = []
    code = runner.main(argv + ['--output', str(tmp_path / 'result.json')], out=lines.append)
    return code, lines


def test_real_protocol_is_not_authorised_yet():
    with pytest.raises(runner.Refused, match='not filled in'):
        runner.authorisation(ROOT / 'docs/LOCKED_TEST_PROTOCOL.md')
    assert not runner.OUTPUT.exists()  # the locked test has never been run


@pytest.mark.parametrize('line,flag,message', [
    ('Authorised by: Jane Doe  Date: 2026-11-14', False, '--i-am-authorised is required'),
    (BLANK, True, '"Authorised by" field is not filled in'),
    ('Authorised by: Jane Doe  Date: ____________', True, '"Date" field must be a date'),
    ('Authorised by: Jane Doe  Date: 14/11/2026', True, '"Date" field must be a date'),
    ('Authorised by: ___  Date: 2026-11-14', True, 'not filled in'),
])
def test_refuses_without_full_authorisation(tmp_path, no_reads, line, flag, message):
    argv = ['--confirm-protocol', str(protocol(tmp_path, line))] + (['--i-am-authorised'] if flag else [])
    code, lines = run(argv, tmp_path)
    assert code == 2 and lines[0].startswith('REFUSED') and message in lines[0]
    assert 'Nothing was read from the test partition' in lines[0] and not (tmp_path / 'result.json').exists()


def test_refuses_a_second_run_and_non_registered_resamples(tmp_path, no_reads):
    path = protocol(tmp_path, 'Authorised by: Jane Doe  Date: 2026-11-14')
    (tmp_path / 'result.json').write_text('{}', encoding='utf-8')
    code, lines = run(['--confirm-protocol', str(path), '--i-am-authorised'], tmp_path)
    assert code == 2 and 'runs exactly once' in lines[0]
    (tmp_path / 'result.json').unlink()
    code, lines = run(['--confirm-protocol', str(path), '--i-am-authorised', '--resamples', '500'], tmp_path)
    assert code == 2 and 'pre-registered 2000' in lines[0]


def test_authorised_gate_opens_writes_once_and_records_who(tmp_path, monkeypatch):
    """The scorer is replaced by a stub: the gate logic is tested without ever touching the test partition."""
    path = protocol(tmp_path, 'Authorised by: Jane Doe  Date: 2026-11-14')
    calls = []

    def stub(root, partition, n_resamples):
        calls.append((partition, n_resamples))
        metrics = {'cases': 3, 'class_prevalence': 0.5, 'confusion_matrix': [[1, 0], [0, 2]],
                   **{name: 0.5 for name in METRICS}}
        return {'partition': partition, 'metrics': metrics, 'report': {},
                'bootstrap': {'intervals': {name: {'point': 0.5, 'low': 0.4, 'high': 0.6} for name in METRICS}}}
    monkeypatch.setattr(runner, 'score', stub)
    code, lines = run(['--confirm-protocol', str(path), '--i-am-authorised'], tmp_path)
    assert code == 0 and calls == [('test', 2000)]
    record = json.loads((tmp_path / 'result.json').read_text(encoding='utf-8'))
    assert record['test_evaluated'] is True and (record['authorised_by'], record['authorised_date']) == ('Jane Doe', '2026-11-14')
    code, lines = run(['--confirm-protocol', str(path), '--i-am-authorised'], tmp_path)
    assert code == 2 and 'runs exactly once' in lines[0] and calls == [('test', 2000)]


def test_frozen_hash_mismatch_refuses(tmp_path, monkeypatch):
    monkeypatch.setitem(runner.FROZEN_SHA256, runner.DATASET, '0' * 64)
    import pandas as pd
    monkeypatch.setattr(pd, 'read_parquet', lambda *a, **k: pytest.fail('Data was read despite a hash mismatch'))
    code, lines = run(['--partition', 'validation', '--resamples', '200'], tmp_path)
    assert code == 2 and 'hash mismatch' in lines[0]


# --- rehearsal on VALIDATION: identical code path, must reproduce the stored metrics -----------------------------

@pytest.mark.integration
def test_validation_rehearsal_reproduces_stored_metrics_and_prints_no_rows(tmp_path, monkeypatch):
    if not (ROOT / runner.DATASET).exists():
        pytest.skip('Local dataset unavailable')
    import pandas as pd
    original, filters = pd.read_parquet, []

    def spy(path, *args, **kwargs):
        filters.append((Path(str(path)).name, kwargs.get('filters')))
        return original(path, *args, **kwargs)
    monkeypatch.setattr(pd, 'read_parquet', spy)
    code, lines = run(['--partition', 'validation', '--resamples', '200'], tmp_path)
    assert code == 0, lines
    assert lines[-1] == 'Matches the stored validation metrics: True'
    assert filters and all(f == [('split', '==', 'validation')] for name, f in filters if name.endswith('ml_ready.parquet'))
    text = '\n'.join(lines)
    assert not re.search(r'declaration \d+', text, re.I)  # aggregates only, never a case
    record = json.loads((tmp_path / 'result.json').read_text(encoding='utf-8'))
    assert record['test_evaluated'] is False and record['metrics']['cases'] == 1752
    assert record['metrics']['average_precision'] == pytest.approx(0.483776, abs=1e-6)
    assert record['metrics']['f1'] == pytest.approx(0.498251, abs=1e-6)
    ci = record['bootstrap']['intervals']['average_precision']
    assert ci['low'] < 0.483776 < ci['high']
    assert set(record['references_threshold_free']) >= {'forest', 'boosting'}
