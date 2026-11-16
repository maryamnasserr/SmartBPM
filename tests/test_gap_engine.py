"""Observed-gap engine: exact known answers on a toy log, a no-op transition, labels, and a run from the page.

Toy log (hours since case start):
  C1: A 0, B 10, C 30  -> A->B 10 h, B->C 20 h, span 30 h
  C2: A 0, B 4,  C 10  -> A->B  4 h, B->C  6 h, span 10 h
  C3: A 0, C 5         -> A->C  5 h,            span  5 h   (no A->B edge)
Halving A->B (relative change -0.5) gives spans 25, 8 and 5 h; -0.2 gives 28, 9.2 and 5 h.
"""
from pathlib import Path

import pytest

from test_high_delay import toy_log
from smartbpm.simulation import gap_scenario
from smartbpm.simulation.evaluation import profile
from smartbpm.simulation.repeat_scenario import SCENARIO_METRICS
from smartbpm.simulation.trace_bootstrap import DAY_NS

ROOT = Path(__file__).resolve().parents[1]
HOUR = gap_scenario.HOUR_NS
TOY = {'C1': [('A', 0), ('B', 10), ('C', 30)], 'C2': [('A', 0), ('B', 4), ('C', 10)], 'C3': [('A', 0), ('C', 5)]}
PROVENANCE = {'dataset_sha256': 'b' * 64, 'scope': 'full_log'}


@pytest.fixture
def events():
    return toy_log(TOY)


@pytest.fixture
def model(events):
    return gap_scenario.fit_gap_model(events, 'A', 'B', PROVENANCE)


def spans_hours(templates):
    return sorted(sum(t['gaps_ns']) / HOUR for t in templates)


@pytest.mark.parametrize('change,expected', [(-0.5, [5, 8, 25]), (-0.2, [5, 9.2, 28])])
def test_known_answer_case_spans_after_gap_reduction(model, change, expected):
    assert (model['affected_cases'], model['edge_occurrences'], model['cohort_cases']) == (2, 2, 3)
    assert model['baseline_mean_gap_hours'] == 7 and model['baseline_median_gap_hours'] == 7
    assert spans_hours(model['trace']['templates']) == [5, 10, 30]
    assert spans_hours(gap_scenario.scaled_templates(model, change)) == pytest.approx(expected)


def test_known_answer_closed_form_and_metrics(model):
    exact = gap_scenario.analytic_expectation(model, -0.5)
    assert exact['closed_form_mean_difference'] == pytest.approx((-5 - 2 + 0) / 3 / 24)
    assert exact['affected_case_share'] == pytest.approx(2 / 3)
    metrics = exact['metrics']
    assert metrics['mean_days']['baseline'] == pytest.approx(45 / 3 / 24)
    assert metrics['mean_days']['scenario'] == pytest.approx(38 / 3 / 24)
    assert metrics['edge_gap_hours_mean'] == {'baseline': pytest.approx(7), 'scenario': pytest.approx(3.5),
                                              'difference': pytest.approx(-3.5)}
    assert metrics['average_events']['difference'] == 0  # routing and event counts are untouched


def test_monte_carlo_arms_differ_only_on_the_cited_transition(model):
    report, baseline_events, scenario_events = gap_scenario.compare(model, -0.5, 200, (1, 2))
    for replication in report['per_replication']:
        assert replication['scenario']['edge_gap_hours_mean'] == pytest.approx(replication['baseline']['edge_gap_hours_mean'] / 2)
        assert replication['scenario']['average_events'] == replication['baseline']['average_events']
        assert -5 / 24 <= replication['scenario']['mean_days'] - replication['baseline']['mean_days'] <= 0
    assert len(baseline_events) == len(scenario_events)
    assert list(baseline_events['concept:name']) == list(scenario_events['concept:name'])  # identical routing (CRN)
    assert report['causal_duration_benefit_estimated'] is False


def test_transition_that_does_not_occur_leaves_results_unchanged(model, events):
    absent = {**model, 'source_activity': 'C', 'target_activity': 'B'}  # C -> B never occurs
    assert gap_scenario.scaled_templates(absent, -0.5) == model['trace']['templates']
    assert spans_hours(gap_scenario.scaled_templates(absent, -0.5)) == [5, 10, 30]
    with pytest.raises(ValueError, match='does not occur'):
        gap_scenario.fit_gap_model(events, 'C', 'B', PROVENANCE)  # and calibration refuses it outright


def test_every_metric_the_engines_produce_has_a_label(model):
    from smartbpm.ui_scenarios import LABELS
    assert set(SCENARIO_METRICS) <= set(LABELS) and set(gap_scenario.GAP_METRICS) <= set(LABELS)
    report, _, _ = gap_scenario.compare(model, -0.2, 100, (1, 2))
    assert {row['metric'] for row in report['comparison']} <= set(LABELS)
    assert set(report['analytic_expectation']['metrics']) <= set(LABELS)


@pytest.fixture
def gap_repository(tmp_path):
    """A real (non-mock) approved observed-gap proposal on A -> B, bound to a finding that matches the toy log."""
    from smartbpm.recommendation_evidence import LIMITATIONS, evidence_id, fingerprint, validate_package
    from smartbpm.recommendation_llm import LLMClient
    from smartbpm.recommendation_repository import RecommendationRepository
    from smartbpm.recommendation_service import generate_recommendations
    from smartbpm.recommendation_validation import mock_response
    from test_recommendations import FakeAdapter, adapter_config
    from smartbpm.io_utils import canonical
    body = dict(kind='observed_gap', facts={'source': 'A', 'target': 'B', 'case_count': 2, 'frequency': 2,
                                            'median_hours': 7.0, 'mean_hours': 7.0},
                activities=['A', 'B'], method='Synthetic isolated test', source='synthetic-fixture',
                source_sha256='a' * 64, dataset_sha256='b' * 64, scope='full_log', analysis_version='test-v1',
                limitations=LIMITATIONS)
    package = dict(schema_version='1.1', analysis_version='test-v1', dataset_sha256='b' * 64,
                   dataset_identifier='SYNTHETIC TEST ONLY', scope='full_log', activities=['A', 'B', 'C'],
                   evidence=[dict(evidence_id=evidence_id(body), **body)], unavailable=[], limitations=LIMITATIONS)
    package['package_id'] = fingerprint(package)
    package = validate_package(package)
    response = {'content': canonical(mock_response(package)), 'finish_reason': 'stop', 'usage': {}}
    repository = RecommendationRepository(tmp_path / 'gap.sqlite3')
    generate_recommendations(package, LLMClient(adapter_config(), FakeAdapter([response])), repository)
    rid = repository.recommendations()[0]['recommendation_id']
    repository.review(rid, 'approved', 'Synthetic gap scenario reviewed for an isolated UI test.', 'Test reviewer')
    return repository


@pytest.mark.integration
def test_page_runs_a_tiny_gap_scenario(gap_repository, model, events, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(gap_repository.path))
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setattr(gap_scenario, 'calibrate', lambda *a: (model, profile(events)))
    monkeypatch.setattr('requests.post', lambda *a, **k: pytest.fail('Scenario must never call Groq'))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception
    engine = next(r for r in app.radio if r.label == 'Scenario engine')
    assert engine.value == 'Observed gap'  # the engine that has an approved proposal is preselected
    assert any('Modelled what-if on recorded histories; not a forecast or proven saving.' in i.value for i in app.info)
    assert any('A → B' in c.value for c in app.caption)
    next(i for i in app.number_input if i.label == 'Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label == 'Scenario replications').set_value(2)
    next(b for b in app.button if b.label == 'Run baseline and approved scenario').click().run()
    assert not app.exception and not app.error
    report = app.session_state['scenario_result']['report']
    assert report['engine'] == gap_scenario.ENGINE and (report['source_activity'], report['target_activity']) == ('A', 'B')
    assert report['relative_change'] == -0.1  # the approved conservative scenario, prefilled
    assert 'edge_gap_hours_mean' in {row['metric'] for row in report['comparison']}
    assert len(app.get('plotly_chart')) == 2
