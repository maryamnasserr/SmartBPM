"""Small baseline fixtures, leakage guards, probability/timing and workflow contracts."""
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smartbpm.dashboard import C
from smartbpm.simulation.common import digest
from smartbpm.simulation.data import Partition, chronological_split, load_permitted
from smartbpm.simulation.model import fit_model, validate_model
from smartbpm.simulation.engine import simulate
from smartbpm.simulation.evaluation import profile, distances, total_variation, evaluate, CRITERIA
from smartbpm.simulation.workflow import run_baseline, load_bundle

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def events():
    rows = []
    for i in range(50):
        start = pd.Timestamp('2020-01-01',tz='UTC')+pd.Timedelta(days=i*4)
        sequence = ['Submit','Review','Review','End'] if i%4 == 0 else ['Submit','Review','End']
        if i == 1:
            sequence = ['Rare start','End']
        if i == 2:
            sequence = ['Single']
        for j,activity in enumerate(sequence):
            # A zero gap is deliberate. Some cases have a repeated activity.
            rows.append((f'C{i:03}',activity,start+pd.Timedelta(hours=max(0,j-1)),len(rows)))
    return pd.DataFrame(rows,columns=[C.case,C.activity,C.timestamp,'_source_order'])


def test_probability_normalization_and_observation_conservation(events):
    for order in (1,2):
        model = fit_model(Partition('train',events),order)
        assert sum(x['count'] for x in model['start_probabilities']) == 50
        assert sum(x['probability'] for x in model['start_probabilities']) == pytest.approx(1)
        for state in model['fallback_states'].values():
            assert sum(x['probability'] for x in state['outcomes']) == pytest.approx(1)
        assert any(0 in pool for pool in model['timing_pools_ns'].values())
        assert any(x['activity'] == 'Rare start' for x in model['start_probabilities'])
        assert model['training_events'] == len(events)
        validate_model(model)


def test_seed_reproducibility_valid_paths_and_durations(events):
    model = fit_model(Partition('train',events),2)
    first,cases = simulate(model,100,42)
    second,again = simulate(model,100,42)
    pd.testing.assert_frame_equal(first,second)
    pd.testing.assert_frame_equal(cases,again)
    assert first.synthetic.all()
    assert first.elapsed_ns.ge(0).all()
    assert first[C.timestamp].dt.tz is not None
    assert cases.termination_reason.eq('observed_terminal_sampled').all()
    assert set(first.groupby(C.case)[C.activity].last()) <= {'End','Single'}
    assert set(first[C.activity]) <= set(events[C.activity])
    for _,group in first.groupby(C.case):
        assert group.elapsed_ns.is_monotonic_increasing
    p = profile(first,cases)
    assert p['metrics']['mean_days'] == pytest.approx(cases.duration_days.mean())
    assert p['metrics']['repetition_rate'] == pytest.approx((cases.event_count == 4).mean())


def test_timestamp_unit_and_long_tail_retention():
    origin = pd.Timestamp('2020-01-01',tz='UTC')
    e = pd.DataFrame({C.case:['a','a'],C.activity:['A','B'],
        C.timestamp:pd.Series([origin,origin+pd.Timedelta(days=300)]).dt.as_unit('us'),'_source_order':[0,1]})
    model = fit_model(Partition('train',e))
    assert max(max(x) for x in model['timing_pools_ns'].values()) == pd.Timedelta(days=300).value
    _,cases = simulate(model,2,1)
    assert cases.duration_days.tolist() == [300.,300.]


def test_maximum_event_guard_and_zero_time():
    e = pd.DataFrame({C.case:['a']*80,C.activity:['Loop']*80,
        C.timestamp:pd.to_datetime(['2020-01-01']*80,utc=True),'_source_order':range(80)})
    model = fit_model(Partition('train',e))
    output,cases = simulate(model,100,1,max_events=5)
    assert cases.event_count.max() <= 5
    assert cases.termination_reason.eq('maximum_event_guard').any()
    assert cases.duration_days.eq(0).all()
    assert profile(output,cases)['metrics']['forced_truncation_rate'] > 0


def test_terminal_start_singletons():
    e = pd.DataFrame({C.case:['a','b'],C.activity:['Terminal','Terminal'],
        C.timestamp:pd.to_datetime(['2020-01-01','2020-01-02'],utc=True),'_source_order':[0,1]})
    output,cases = simulate(fit_model(Partition('train',e)),10,0,max_events=1)
    assert cases.event_count.eq(1).all() and cases.duration_days.eq(0).all()
    assert cases.termination_reason.eq('observed_terminal_sampled').all()


def test_partition_isolation_endpoint_purging_and_no_fit_on_holdout(events):
    parts,audit = chronological_split(events)
    membership = [set(audit['membership'][n]) for n in ('train','validation','holdout')]
    assert not (membership[0]&membership[1] or membership[0]&membership[2] or membership[1]&membership[2])
    for name,boundary in [('train','validation_start'),('validation','holdout_start')]:
        assert parts[name].events[C.timestamp].max() < pd.Timestamp(audit[boundary])
    for name in ('validation','holdout'):
        with pytest.raises(ValueError,match='train only'):
            fit_model(parts[name])
    before = fit_model(parts['train'])
    parts['holdout'].events.loc[:,C.activity] = 'Changed holdout must not calibrate'
    assert fit_model(parts['train']) == before
    e = events.copy()
    first = e[C.case].eq('C000')
    e.loc[first,C.timestamp] += pd.to_timedelta([0,0,150,150],unit='D')
    _,purged = chronological_split(e)
    assert 'C000' in purged['membership']['purged_overlap']


def test_missing_invalid_and_tied_records(events):
    broken = events.copy()
    broken.loc[0,C.activity] = None
    with pytest.raises(ValueError):
        fit_model(Partition('train',broken))
    with pytest.raises(ValueError):
        fit_model(Partition('train',events.drop(columns='_source_order')))
    with pytest.raises(ValueError):
        fit_model(Partition('train',events.iloc[:0]))
    with pytest.raises(ValueError):
        chronological_split(events.assign(**{C.timestamp:pd.Timestamp('2020-01-01',tz='UTC')}))


@pytest.mark.parametrize('kwargs', [{'number_cases':0},{'number_cases':5001},{'seed':-1},{'seed':True},{'max_events':0}])
def test_sampling_limits(events,kwargs):
    with pytest.raises(ValueError):
        simulate(fit_model(Partition('train',events)),**kwargs)


def test_metrics_distances_and_replication_intervals(events):
    p = profile(events)
    d = distances(p,p)
    assert all(x == 0 for x in d.values())
    assert total_variation({'a':1},{'b':1}) == 1
    assert total_variation({},{}) == 0
    model = fit_model(Partition('train',events))
    report,_ = evaluate(model,Partition('validation',events),100,[1,2,3])
    assert report['replications'] == 3
    assert set(report['acceptance']) == set(CRITERIA)
    assert report['metrics']['mean_days']['mc_mean_ci95'][0] <= report['metrics']['mean_days']['simulated'] <= report['metrics']['mean_days']['mc_mean_ci95'][1]
    with pytest.raises(ValueError):
        evaluate(model,Partition('train',events),100,[1,2])
    with pytest.raises(ValueError):
        evaluate(model,Partition('validation',events),100,[1,1])


def test_frozen_workflow_exports_and_holdout_order(events,tmp_path,monkeypatch):
    import smartbpm.simulation.workflow as workflow
    parts,split = chronological_split(events)
    provenance = {'synthetic_test_only':True}
    monkeypatch.setattr(workflow,'load_permitted',lambda root:(parts,split,provenance))
    monkeypatch.setattr(workflow,'protected_hashes',lambda root:{'test':'unchanged'})
    original = workflow.evaluate
    calls = []
    def guarded(model,part,*args,**kwargs):
        if part.name == 'holdout':
            assert (tmp_path/'outputs/reports/day16_17/frozen_model.json').is_file()
            assert model['training_id_sha256'] == digest(split['membership']['train'])
        calls.append(part.name)
        return original(model,part,*args,**kwargs)
    monkeypatch.setattr(workflow,'evaluate',guarded)
    result = run_baseline(tmp_path,100,2,1000)
    assert calls == ['validation','validation','holdout']
    assert run_baseline(tmp_path,100,2,1000) == result
    assert len(calls) == 3
    with pytest.raises(ValueError,match='different design'):
        run_baseline(tmp_path,200,2,1000)
    assert load_bundle(tmp_path)['model']['model_id'] == result['model_id']
    exported = pd.read_parquet(tmp_path/'outputs/simulations/baseline/synthetic_events.parquet')
    assert exported.synthetic.all() and exported[C.case].nunique() == 100
    csv = exported.to_csv(index=False)
    assert 'elapsed_ns' in csv and 'SYN-' in csv
    path = tmp_path/'outputs/simulations/baseline/model.json'
    path.write_text('{}')
    with pytest.raises(ValueError,match='integrity'):
        load_bundle(tmp_path)


def test_recommendation_handoff_stays_baseline_only(events):
    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT/'src/smartbpm/schemas/simulation-handoff-v1.json').read_text())
    export = {'schema_version':'1.0','purpose':'Future interventions are not executed','simulation_implemented':False,
              'contains_mock':False,'recommendations':[]}
    Draft202012Validator(schema).validate(export)
    model = fit_model(Partition('train',events))
    assert not {'interventions','relative_change','approved_recommendations'} & model.keys()


@pytest.mark.integration
def test_real_simulation_reader_never_loads_ml_test(monkeypatch):
    original = pd.read_parquet
    reads = []
    def guard(path,*args,**kwargs):
        path = str(path)
        if path.endswith('domestic_declarations_ml_audit.parquet'):
            assert kwargs['filters'] == [('split','==','train')]
            assert set(kwargs['columns']) == {C.case,'split','start_timestamp','end_timestamp'}
        elif path.endswith('domestic_declarations_cleaned.parquet'):
            assert kwargs['filters'][0][:2] == (C.case,'in')
            assert 'target_long_observed' not in kwargs.get('columns',[])
        else:
            pytest.fail('Unexpected parquet access in simulation: ' + Path(path).name)
        reads.append(path)
        return original(path,*args,**kwargs)
    monkeypatch.setattr(pd,'read_parquet',guard)
    parts,split,provenance = load_permitted(ROOT)
    assert len(reads) == 2 and provenance['permitted_cases'] == sum(split['counts'].values())
    assert fit_model(parts['train'])['training_cases'] == split['counts']['train']


@pytest.mark.integration
def test_simulation_page_missing_artifacts_and_full_workflow(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from smartbpm import ui_simulation
    original = ui_simulation.load_bundle
    def missing(root):
        raise FileNotFoundError('Isolated missing-artifact test')
    monkeypatch.setattr(ui_simulation,'load_bundle',missing)
    app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Process Simulation').run()
    app.radio(key='simulation_method').set_value('Legacy (for comparison only)').run()
    assert not app.exception and any('missing or inconsistent' in x.value for x in app.warning)
    monkeypatch.setattr(ui_simulation,'load_bundle',original)
    if not (ROOT/'outputs/reports/day16_17/manifest.json').exists():
        pytest.skip('Final baseline artifacts not yet calibrated')
    app.run()
    assert not app.exception
    assert len(app.metric) == 7
    assert len(app.get('plotly_chart')) >= 6
    next(x for x in app.number_input if x.label == 'Synthetic cases').set_value(100)
    next(x for x in app.number_input if x.label == 'Replications').set_value(2)
    next(x for x in app.button if x.label == 'Run baseline simulation').click().run()
    assert not app.exception
    assert app.session_state['baseline_current']['report']['reference_partition'] == 'validation'
    assert next(x for x in app.selectbox if x.label == 'Results displayed').value == 'Latest validation-only run'
    assert app.metric[0].value == '100'
    next(x for x in app.selectbox if x.label == 'Synthetic case').set_value('SYN-000002').run()
    assert not app.exception
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    assert not app.exception
    app.sidebar.radio[0].set_value('Performance & Machine Learning').run()
    app.toggle(key='perf_ml_technical').set_value(True).run()
    assert not app.exception
