"""scripts/reproduce_results.py on a small fixture log (never the real dataset)."""
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('reproduce_results', ROOT / 'scripts/reproduce_results.py')
reproduce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reproduce)

T0 = pd.Timestamp('2021-03-01T08:00:00Z')
CASES = {'1': [('Submit', 0), ('Approve', 24), ('Pay', 48)],
         '2': [('Submit', 0), ('Approve', 2), ('Pay', 26)],
         '3': [('Submit', 0), ('Reject', 5)],
         '4': [('Submit', 0)]}


@pytest.fixture
def fixture_root(tmp_path):
    rows, order = [], 0
    for case, events in CASES.items():
        for activity, hours in events:
            rows.append({'case:concept:name': case, 'concept:name': activity,
                         'time:timestamp': T0 + pd.Timedelta(hours=hours), 'org:resource': 'STAFF MEMBER',
                         '_source_order': order})
            order += 1
    frame = pd.DataFrame(rows)
    frame['_source_order'] = frame['_source_order'].astype('int64')
    (tmp_path / 'data/processed').mkdir(parents=True)
    frame.to_parquet(tmp_path / reproduce.PROCESSED, index=False)
    return tmp_path


def lines(stage, root, **kwargs):
    out = []
    return reproduce.run_stage(stage, root, out=out.append, **kwargs), out


def test_data_stage_statistics_on_fixture(fixture_root):
    stats = reproduce.data_statistics(fixture_root)['statistics']
    assert (stats['cases'], stats['events'], stats['activity_types'], stats['variants']) == (4, 9, 4, 3)  # cases 1 and 2 share a path
    # Submit->Approve, Approve->Pay, Submit->Reject; 9 events - 4 cases = 5 transition occurrences.
    assert (stats['dfg_edges'], stats['transition_occurrences']) == (3, 5)
    assert stats['first_timestamp_utc'] == '2021-03-01T08:00:00+00:00'
    assert stats['last_timestamp_utc'] == '2021-03-03T08:00:00+00:00'
    spans = pd.Series([2, 26 / 24, 5 / 24, 0.0])
    assert stats['duration_mean_days'] == pytest.approx(spans.mean())
    assert stats['duration_median_days'] == pytest.approx(spans.median())
    assert stats['duration_p90_days'] == pytest.approx(spans.quantile(.9))


def test_data_stage_passes_against_its_own_expected_file(fixture_root):
    code, out = lines('data', fixture_root, write_expected=True)
    assert code == 0 and (fixture_root / 'outputs/reports/final/expected_data.json').is_file()
    code, out = lines('data', fixture_root)
    assert code == 0 and out[-1].endswith(' 0 FAIL')
    assert all(' PASS ' in line for line in out[:-1])


def test_deliberate_mismatch_fails_and_exits_nonzero(fixture_root):
    lines('data', fixture_root, write_expected=True)
    path = fixture_root / 'outputs/reports/final/expected_data.json'
    expected = json.loads(path.read_text(encoding='utf-8'))
    expected['statistics']['events'] = 10
    expected['statistics']['duration_mean_days'] *= 1.01
    path.write_text(json.dumps(expected), encoding='utf-8')
    code, out = lines('data', fixture_root)
    assert code == 1
    failed = [line for line in out if ' FAIL ' in line and 'PASS,' not in line]
    assert any('statistics.events: 9 (expected 10)' in line for line in failed)
    assert any('statistics.duration_mean_days' in line for line in failed)
    assert out[-1].endswith(' 2 FAIL')


def test_changed_processed_file_hash_fails(fixture_root):
    lines('data', fixture_root, write_expected=True)
    (fixture_root / 'data/processed/extra.parquet').write_bytes(b'not the same artifact set')
    code, out = lines('data', fixture_root)
    assert code == 1 and any('extra.parquet' in line and '<not expected>' in line for line in out)


def test_missing_expected_file_fails(fixture_root):
    code, out = lines('data', fixture_root)
    assert code == 1 and 'expected file missing' in out[0]


@pytest.mark.parametrize('stage', ['recommendations'])  # scenarios: implemented in Block 7 (tests below)
def test_unimplemented_stages_exit_zero(stage, fixture_root):
    code, out = lines(stage, fixture_root)
    assert code == 0 and out == [f'[{stage}] not implemented yet']


def test_cli_rejects_unknown_stage():
    with pytest.raises(SystemExit):
        reproduce.main(['--stage', 'everything'])


def test_process_stage_on_fixture(fixture_root):
    result = reproduce.process_statistics(fixture_root, min_frequency=1)
    rows = result['high_delay_transitions']
    # Approve -> Pay: 24 + 24 h = 48 h; Submit -> Approve: 24 + 2 = 26 h; Submit -> Reject: 5 h (total 79 h).
    assert [r['transition'] for r in rows] == ['Approve → Pay', 'Submit → Approve', 'Submit → Reject']
    assert [r['total_delay_hours'] for r in rows] == pytest.approx([48, 26, 5])
    assert rows[0]['delay_share_pct'] == pytest.approx(100 * 48 / 79)
    assert result['parameters'] == {'scope': 'full_log', 'ranking': 'total_delay_hours', 'top_n': 10, 'min_frequency': 1}


def test_process_stage_passes_then_fails_on_changed_ranking(fixture_root, monkeypatch):
    monkeypatch.setitem(reproduce.COMPUTE, 'process', lambda root: reproduce.process_statistics(root, min_frequency=1))
    assert lines('process', fixture_root, write_expected=True)[0] == 0
    code, out = lines('process', fixture_root)
    assert code == 0 and out[-1].endswith(' 0 FAIL')
    path = fixture_root / 'outputs/reports/final/expected_process.json'
    expected = json.loads(path.read_text(encoding='utf-8'))
    expected['high_delay_transitions'][0], expected['high_delay_transitions'][1] = expected['high_delay_transitions'][1], expected['high_delay_transitions'][0]
    path.write_text(json.dumps(expected), encoding='utf-8')
    code, out = lines('process', fixture_root)
    assert code == 1 and any('high_delay_transitions[0].transition: Approve → Pay' in line for line in out)


def test_ml_stage_is_listed_and_documented():
    assert 'ml' in reproduce.COMPUTE and '--stage ml' in (ROOT / 'README.md').read_text(encoding='utf-8')


def test_ml_stage_refuses_a_loader_that_reads_test_rows(monkeypatch):
    """forbid_test_reads(): a loader reading the ML file without a train/validation filter must fail."""
    import pandas
    from smartbpm import ml_advanced

    def leaky_loader(root):
        return pandas.read_parquet(Path(root) / 'data/processed/domestic_declarations_ml_ready.parquet')
    monkeypatch.setattr(ml_advanced, 'load_advanced_bundle', leaky_loader)
    with pytest.raises(PermissionError, match='locked test'):
        reproduce.ml_statistics(ROOT)


def test_forbid_test_reads_restores_pandas():
    import pandas
    from smartbpm.ml_training import forbid_test_reads
    original = pandas.read_parquet
    with forbid_test_reads():
        assert pandas.read_parquet is not original
    assert pandas.read_parquet is original


@pytest.mark.integration
def test_ml_stage_never_loads_locked_test_rows(monkeypatch):
    import pandas
    if not (ROOT / 'outputs/models/day11_12/manifest.json').exists():
        pytest.skip('Saved models unavailable')
    original, reads = pandas.read_parquet, []

    def spy(path, *args, **kwargs):
        frame = original(path, *args, **kwargs)
        reads.append((Path(str(path)).name, kwargs.get('filters'),
                      sorted(set(frame['split'])) if 'split' in frame else None))
        return frame
    monkeypatch.setattr(pandas, 'read_parquet', spy)
    result = reproduce.ml_statistics(ROOT)
    ml_reads = [r for r in reads if r[0].startswith('domestic_declarations_ml_')]
    assert ml_reads, 'expected filtered ML reads'
    for name, filters, splits in ml_reads:
        assert filters and any(f[0] == 'split' for f in filters), (name, filters)
        assert splits is None or 'test' not in splits, (name, splits)
    assert result['split_sizes'] == {'train': 5783, 'validation': 1752, 'test_from_manifest_only': 2001,
                                     'unresolved_total': 9536}
    assert result['outcome_threshold_days'] == 11.105428240740741 and result['test_evaluated'] is False
    assert all(m['matches_stored_report'] for m in result['validation_metrics'].values())
    assert round(result['validation_metrics']['forest']['average_precision'], 3) == 0.484


# --- --stage scenarios (Block 7 what-if runs) ---------------------------------------------------------------------

def needs_whatif_results():
    if not (ROOT / 'outputs/reports/final/whatif_baseline.json').exists() or \
            not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Saved what-if results or local dataset unavailable')


@pytest.mark.integration
def test_scenarios_stage_reproduces_the_saved_what_if_results():
    needs_whatif_results()
    code, out = lines('scenarios', ROOT)
    assert code == 0 and out[-1].endswith(' PASS, 0 FAIL')
    assert any('baseline.median_days.mean' in line for line in out)
    assert sum('sweep_50pct.' in line and '.median_days.diff_mean' in line for line in out) == 3


@pytest.mark.integration
def test_scenarios_stage_fails_when_saved_results_differ(monkeypatch):
    needs_whatif_results()
    tampered = reproduce.saved_scenarios(ROOT)
    tampered['baseline']['median_days']['mean'] += 0.01
    monkeypatch.setitem(reproduce.EXPECTED_FROM, 'scenarios', lambda root: tampered)
    code, out = lines('scenarios', ROOT)
    assert code == 1 and out[-1].endswith(' PASS, 1 FAIL') and any('FAIL baseline.median_days.mean' in l for l in out)


def test_scenarios_stage_refuses_write_expected_and_reports_missing_results(tmp_path):
    messages = []
    assert reproduce.run_stage('scenarios', tmp_path, write_expected=True, out=messages.append) == 2
    assert 'regenerate them with scripts/run_whatif.py' in messages[0]
    messages = []
    assert reproduce.run_stage('scenarios', tmp_path, out=messages.append) == 1
    assert 'saved results missing' in messages[0]
