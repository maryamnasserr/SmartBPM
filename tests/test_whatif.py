"""Block 7 analyst what-if runs: exact answers, CRN, reproducibility, monotonicity and labels (toy logs, no network).

Toy log (hours since case start):
  C1: A 0, B 10, C 30 ; C2: A 0, B 4, C 10 ; C3: A 0, C 5 ; C4: A 0, B 1, B 3, C 8 (B repeated)
"""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from test_high_delay import toy_log
from smartbpm import whatif
from smartbpm.simulation.data import Partition
from smartbpm.simulation.trace_bootstrap import fit_trace_model

ROOT = Path(__file__).resolve().parents[1]
TOY = {'C1': [('A', 0), ('B', 10), ('C', 30)], 'C2': [('A', 0), ('B', 4), ('C', 10)], 'C3': [('A', 0), ('C', 5)],
       'C4': [('A', 0), ('B', 1), ('B', 3), ('C', 8)]}
SEEDS = (1, 2, 3, 4, 5, 6, 7, 8)


@pytest.fixture
def templates():
    return fit_trace_model(Partition('train', toy_log(TOY)), {'scope': 'toy'})['templates']


def by_span(templates, spans):
    return sorted(round(float(s) * 24, 6) for s in spans)


def test_spans_known_answer_and_upper_bound(templates):
    assert by_span(templates, whatif.spans_days(templates)) == [5, 8, 10, 30]
    assert by_span(templates, whatif.spans_days(templates, 'A', 'B', 0.5)) == [5, 7.5, 8, 25]
    assert by_span(templates, whatif.spans_days(templates, 'A', 'B', 1.0)) == [5, 6, 7, 20]  # A->B wait removed
    assert whatif.repetitions(templates).tolist().count(1) == 1


def test_zero_reduction_reproduces_the_baseline_exactly(templates):
    base = whatif.baseline(templates, SEEDS, 200)
    point = whatif.gap_point(templates, 'A', 'B', 0.0, SEEDS, 200)
    assert point['per_seed'] == base['per_seed'] and point['summary'] == base['summary']
    assert all(point['difference'][m]['mean'] == 0 and point['difference'][m]['replication_sd'] == 0 for m in whatif.METRICS)


def test_reductions_never_increase_durations_and_are_monotone(templates):
    sweep = whatif.gap_sweep(templates, transitions=(('A', 'B'),), seeds=SEEDS, cases=300)
    previous = None
    for point in sweep:
        for m in ('mean_days', 'median_days', 'p90_days', 'share_above_threshold'):
            assert all(d <= 1e-12 for d in [r[m] - b[m] for r, b in zip(point['per_seed'], sweep[0]['per_seed'])])
            if previous is not None:
                assert all(r[m] <= p[m] + 1e-12 for r, p in zip(point['per_seed'], previous['per_seed']))
        assert point['summary']['mean_repetitions_per_case'] == sweep[0]['summary']['mean_repetitions_per_case']
        previous = point
    assert [p['upper_bound'] for p in sweep] == [False] * 5 + [True]


def test_common_random_numbers_reduce_variance_of_differences(templates):
    crn = whatif.gap_point(templates, 'A', 'B', 0.5, SEEDS, 200)
    base = whatif.baseline(templates, SEEDS, 200)['per_seed']
    independent_draws = whatif.baseline_draws(templates, tuple(s + 1000 for s in SEEDS), 200)
    spans, reps = whatif.spans_days(templates, 'A', 'B', 0.5), whatif.repetitions(templates)
    independent = [whatif.metrics(spans, reps, d)['mean_days'] - b['mean_days'] for d, b in zip(independent_draws, base)]
    assert crn['difference']['mean_days']['replication_sd'] < np.std(independent, ddof=1)


def test_results_are_reproducible_with_the_same_seeds(templates):
    first = whatif.gap_sweep(templates, transitions=(('A', 'B'),), seeds=SEEDS, cases=200)
    again = whatif.gap_sweep(templates, transitions=(('A', 'B'),), seeds=SEEDS, cases=200)
    other = whatif.gap_sweep(templates, transitions=(('A', 'B'),), seeds=tuple(s + 1 for s in SEEDS), cases=200)
    assert first == again and first != other


def test_transition_that_does_not_occur_is_refused(templates):
    with pytest.raises(ValueError, match='does not occur'):
        whatif.gap_point(templates, 'C', 'A', 0.5, SEEDS, 200)
    with pytest.raises(ValueError, match='fraction from 0 to 1'):
        whatif.spans_days(templates, 'A', 'B', 1.5)


def test_rework_sweep_zero_is_its_own_baseline_and_fewer_repeats_never_add_repetitions(templates):
    result = whatif.repetition_sweep(templates, 'B', (0.0, 0.25, 0.5, 1.0), SEEDS, 400)
    assert result['baseline_repeat_probability'] == pytest.approx(1 / 4)
    levels = result['levels']
    assert all(levels[0]['difference'][m]['mean'] == 0 for m in whatif.METRICS)
    assert levels[-1]['repeat_probability'] == 0
    assert all(r['mean_repetitions_per_case'] == 0 for r in levels[-1]['per_seed'])
    means = [lv['summary']['mean_repetitions_per_case']['mean'] for lv in levels]
    assert means == sorted(means, reverse=True)


def test_top3_comparison_names_the_largest_drop(templates):
    sweep = whatif.gap_sweep(templates, transitions=(('A', 'B'), ('B', 'C')), reductions=(0.0, 0.25, 0.5),
                             seeds=SEEDS, cases=300)
    table = whatif.top3_comparison(sweep)
    assert [e['reduction'] for e in table] == [0.25, 0.5]
    for entry in table:
        for m, winner in entry['largest_drop'].items():
            best = min(entry['transitions'], key=lambda row: row[m]['mean'])
            assert winner == best['transition']


def test_every_metric_has_a_label_and_outputs_carry_the_disclaimer(templates, tmp_path):
    assert set(whatif.METRICS) == set(whatif.LABELS)
    spec = importlib.util.spec_from_file_location('run_whatif', ROOT / 'scripts/run_whatif.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    toy_sweep = whatif.gap_sweep(templates, transitions=(('A', 'B'),), seeds=SEEDS, cases=200)
    base = whatif.baseline(templates, SEEDS, 200)
    rework = whatif.repetition_sweep(templates, 'B', (0.0, 0.5), SEEDS, 200)
    top3 = whatif.top3_comparison(toy_sweep, reductions=(0.25, 0.5))
    documents, tables = runner.outputs(base, toy_sweep, top3, rework, {'dataset_sha256': 'x', 'scope': 'toy'}, SEEDS, 200)
    assert all(d['disclaimer'] == whatif.DISCLAIMER for d in documents.values())
    runner.save(documents, tables, tmp_path)
    assert all((tmp_path / name).read_text(encoding='utf-8').startswith('# ' + whatif.DISCLAIMER)
               for name in tables)
    with pytest.raises(FileExistsError, match='already exist'):
        runner.save(documents, tables, tmp_path)
