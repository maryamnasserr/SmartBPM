"""Trace baseline conservation, leakage, reproducibility, artifacts and real UI runs."""
from copy import deepcopy
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from smartbpm.dashboard import C
from smartbpm.simulation.data import Partition,load_permitted
from smartbpm.simulation.common import digest
from smartbpm.simulation.evaluation import profile,evaluate
from smartbpm.simulation.trace_bootstrap import fit_trace_model,simulate_traces,validate_trace_model,expected_profile
from smartbpm.simulation.trace_workflow import run_trace_validation,prepare_trace_baseline,load_trace_bundle
ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def events():
    rows=[]
    for case,seq,days in [('a',['A','B','B','End'],[0,0,2,10]),('b',['A','C','End'],[0,4,20]),('c',['Single'],[0])]:
        for act,day in zip(seq,days):
            rows.append((case,act,pd.Timestamp('2020-01-01',tz='UTC')+pd.Timedelta(days=day),len(rows)))
    return pd.DataFrame(rows,columns=[C.case,C.activity,C.timestamp,'_source_order'])


def test_expected_training_counts_and_joint_histories(events):
    model=fit_trace_model(Partition('train',events))
    expected=expected_profile(model);actual=profile(events)
    for key in ['activity_counts','transition_counts','variant_counts','final_activity_counts']:
        assert expected[key]==actual[key]
    assert expected['mean_days']==pytest.approx(actual['metrics']['mean_days'])
    generated,cases=simulate_traces(model,300,42)
    allowed={(tuple(t['activities']),tuple(t['gaps_ns'])) for t in model['templates']}
    for _,g in generated.groupby(C.case):
        assert (tuple(g[C.activity]),tuple(g.elapsed_ns.diff().dropna().astype('int64'))) in allowed
    assert cases.termination_reason.eq('observed_terminal_sampled').all()
    assert profile(generated,cases)['metrics']['forced_truncation_rate']==0
    assert generated.synthetic.all()
    assert not {'a','b','c'} & set(generated[C.case])


def test_reproducibility_zero_gaps_and_singletons(events):
    model=fit_trace_model(Partition('train',events))
    a,ac=simulate_traces(model,100,42);b,bc=simulate_traces(model,100,42)
    pd.testing.assert_frame_equal(a,b);pd.testing.assert_frame_equal(ac,bc)
    assert ac.event_count.eq(1).any()
    assert a.groupby(C.case).elapsed_ns.diff().eq(0).any()
    assert ac.duration_days.eq(20).any()


@pytest.mark.parametrize('name',['validation','holdout','test'])
def test_only_training_can_fit(events,name):
    with pytest.raises(ValueError,match='train only'):
        fit_trace_model(Partition(name,events))


@pytest.mark.parametrize('number,seed',[(0,42),(5001,42),(True,42),(1.5,42),(10,-1),(10,2**32),(10,42.5),(10,True)])
def test_invalid_run_inputs(events,number,seed):
    with pytest.raises(ValueError):simulate_traces(fit_trace_model(Partition('train',events)),number,seed)


def test_integrity_and_explicit_invalid_template(events):
    model=fit_trace_model(Partition('train',events));bad=deepcopy(model)
    bad['templates'][0]['gaps_ns']=[-1]
    with pytest.raises(ValueError,match='integrity'):validate_trace_model(bad)
    bad['model_id']=digest({k:v for k,v in bad.items() if k!='model_id'})
    with pytest.raises(ValueError,match='gap vector'):validate_trace_model(bad)


def test_no_new_holdout_or_intervention_claim(events):
    model=fit_trace_model(Partition('train',events))
    with pytest.raises(ValueError,match='development validation only'):
        run_trace_validation(model,Partition('holdout',events))
    with pytest.raises(ValueError,match='Baseline only'):
        run_trace_validation(model,Partition('validation',events),approved_intervention={'review_status':'approved'})
    report,generated=run_trace_validation(model,Partition('validation',events),100,(10,11))
    assert report['revised_after_legacy_holdout']
    assert report['scenario']['approved_intervention'] is None
    assert generated[C.case].nunique()==100
    with pytest.raises(ValueError,match='seeds'):
        evaluate(model,Partition('validation',events),100,(1.5,2),simulator=simulate_traces)


def test_artifact_roundtrip_and_tamper(events,tmp_path,monkeypatch):
    from smartbpm.simulation import trace_workflow
    parts={n:Partition(n,events.copy()) for n in ['train','validation','holdout']}
    monkeypatch.setattr(trace_workflow,'load_permitted',lambda root:(parts,{'test':'fixture'},{}))
    prepare_trace_baseline(tmp_path,100,(1,2))
    assert load_trace_bundle(tmp_path)['report']['replications']==2
    manifest=tmp_path/'outputs/simulations/trace_baseline/manifest.json'
    before=manifest.read_bytes()
    with pytest.raises(ValueError):prepare_trace_baseline(tmp_path,0,(1,2))
    assert manifest.read_bytes()==before
    assert load_trace_bundle(tmp_path)['report']['replications']==2
    model=tmp_path/'outputs/simulations/trace_baseline/model.json'
    model.write_text(model.read_text()+' ')
    with pytest.raises(ValueError,match='integrity'):load_trace_bundle(tmp_path)


@pytest.mark.integration
def test_actual_training_expectation_matches_real_records():
    parts,_,provenance=load_permitted(ROOT)
    model=fit_trace_model(parts['train'],provenance)
    actual=profile(parts['train'].events);expected=expected_profile(model)
    for key in ['activity_counts','transition_counts','variant_counts','final_activity_counts']:
        assert actual[key]==expected[key]
    assert expected['mean_days']==pytest.approx(actual['metrics']['mean_days'])
    assert model['provenance']['policy'].startswith('Only frozen ML train')


@pytest.mark.integration
def test_real_ui_runs_replays_and_switches_to_legacy():
    from streamlit.testing.v1 import AppTest
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Process Simulation').run()
    assert not app.exception
    assert app.radio(key='simulation_method').value=='Complete-history baseline'
    assert app.radio(key='simulation_method').options==['Complete-history baseline','Legacy (for comparison only)']
    assert len(app.metric)==7 and len(app.get('plotly_chart'))>=6
    app.number_input(key='trace_number').set_value(100)
    app.number_input(key='trace_seed').set_value(123)
    next(b for b in app.button if b.label=='Run baseline simulation').click().run()
    assert not app.exception and app.metric[0].value=='100'
    first=app.session_state['trace_current']['events'].copy()
    next(b for b in app.button if b.label=='Run baseline simulation').click().run()
    pd.testing.assert_frame_equal(first,app.session_state['trace_current']['events'])
    app.radio(key='simulation_method').set_value('Legacy (for comparison only)').run()
    assert not app.exception and len(app.metric)==7
    app.radio(key='simulation_method').set_value('Complete-history baseline').run()
    assert not app.exception and app.metric[0].value=='100'


@pytest.mark.integration
def test_missing_trace_artifacts_have_no_substitute_results(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from smartbpm.simulation import trace_workflow
    def missing(root):raise FileNotFoundError('Isolated test: missing model')
    monkeypatch.setattr(trace_workflow,'load_trace_bundle',missing)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Process Simulation').run()
    assert not app.exception
    assert any('missing or inconsistent' in x.value for x in app.error)
    assert len(app.metric)==0


def test_zero_duration_reference_reports_undefined_errors_without_crash(events):
    singleton=events.loc[events[C.case].eq('c')].copy()
    model=fit_trace_model(Partition('train',singleton))
    report,generated=run_trace_validation(model,Partition('validation',singleton),10,(1,2))
    assert report['metrics']['mean_days']['simulated']==0
    assert report['metrics']['mean_days']['relative_error'] is None
    assert not report['acceptance']['mean_days_relative_error']['passed']
    assert np.isfinite(report['selection_score'])
    assert generated[C.case].nunique()==10
