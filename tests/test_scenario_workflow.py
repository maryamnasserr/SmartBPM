"""Analytical answers, paired design, approval gates and scenario UI regressions."""
from copy import deepcopy
from pathlib import Path
import pandas as pd
import numpy as np
import pytest
from test_recommendations import package, FakeAdapter, adapter_config, completion
from smartbpm.dashboard import C
from smartbpm.recommendation_repository import RecommendationRepository
from smartbpm.recommendation_service import generate_recommendations
from smartbpm.recommendation_llm import LLMClient
from smartbpm.simulation.repeat_scenario import (ENGINE,fit_mixture,draw_histories,sampled_profile,
    synthetic_events,baseline_check,compare,validate_mixture)
from smartbpm.simulation.evaluation import profile
from smartbpm.simulation_interventions import approved_specs,intervention_for_simulation
from smartbpm.scenario_service import run_approved_scenario
ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def events():
    rows=[]
    for case in range(10):
        seq=['Review']*(3 if case==0 else 2 if case<3 else 1)+['End']
        for position,act in enumerate(seq):
            rows.append((str(case),act,pd.Timestamp('2020-01-01',tz='UTC')+pd.Timedelta(days=case*30)+pd.Timedelta(hours=position*(96/(len(seq)-1) if case<3 else 24)),len(rows)))
    return pd.DataFrame(rows,columns=[C.case,C.activity,C.timestamp,'_source_order'])


@pytest.fixture
def model(events,package):
    return fit_mixture(events,'Review',{'dataset_sha256':package['dataset_sha256'],'scope':'full_log'})


@pytest.fixture
def repository(package,tmp_path):
    repo=RecommendationRepository(tmp_path/'scenario.sqlite3')
    generate_recommendations(package,LLMClient(adapter_config(),FakeAdapter([completion(package)])),repo)
    return repo


def test_probability_relative_not_percentage_points_and_crn(model):
    original=deepcopy(model)
    assert model['baseline_probability']==.3
    result,a,b=compare(model,-.3,5000,(1,2,3))
    assert result['proposed_value']==pytest.approx(.21)
    assert model==original
    assert result['causal_duration_benefit_estimated'] is False
    for seed in (1,2,3):
        before=draw_histories(model,5000,seed,.3); after=draw_histories(model,5000,seed,.21)
        templates=model['trace']['templates']
        mb=np.array([templates[i]['activities'].count('Review')>1 for i in before])
        ma=np.array([templates[i]['activities'].count('Review')>1 for i in after])
        assert np.all(~ma|mb)
        assert np.array_equal(before[mb==ma],after[mb==ma])
        assert abs(ma.mean()-.21)<.03
    pd.testing.assert_frame_equal(a,compare(model,-.3,5000,(1,2,3))[1])
    assert a.synthetic.all() and b.synthetic.all()
    assert len(a)==profile(a)['metrics']['events']


def test_exact_calibration_and_sampled_profiles(model,events):
    check=baseline_check(model,profile(events))
    assert check['reconstruction_ok'] and check['all_sampling_criteria_met']
    assert 'no predictive' in check['validation_scope']
    draws=draw_histories(model,100,42,.3)
    synthetic=synthetic_events(model,draws)
    sampled=sampled_profile(model,draws)
    measured=profile(synthetic)
    for column in ['activity_counts','transition_counts','variant_counts','event_counts','initial_activity_counts','final_activity_counts']:
        assert sampled[column]==measured[column]
    for metric in measured['metrics']:
        assert sampled['metrics'][metric]==pytest.approx(measured['metrics'][metric])


@pytest.mark.parametrize('change',[-.51,0,True,float('nan'),float('inf'),'-.3'])
def test_invalid_relative_change(model,change):
    with pytest.raises(ValueError):compare(model,change,100,(1,2))


@pytest.mark.parametrize('number,seeds',[(99,(1,2)),(5001,(1,2)),(100,(1,1)),(100,(True,2)),(100,(1,)),(True,(1,2))])
def test_invalid_design(model,number,seeds):
    with pytest.raises(ValueError):compare(model,-.3,number,seeds)


def test_model_integrity_and_missing_stratum(model,events):
    damaged=deepcopy(model);damaged['baseline_probability']=.2
    with pytest.raises(ValueError,match='integrity'):validate_mixture(damaged)
    with pytest.raises(ValueError,match='absent'):fit_mixture(events,'Missing',{})
    with pytest.raises(ValueError,match='Both'):fit_mixture(events.loc[events[C.case].eq('0')],'Review',{})


def test_live_approval_model_binding_and_revocation(repository,model,package):
    rid=repository.recommendations()[0]['recommendation_id']
    kwargs=dict(engine=ENGINE,dataset_sha256=package['dataset_sha256'],model=model,scenario_name='conservative')
    with pytest.raises(ValueError,match='approval'):intervention_for_simulation(repository,rid,**kwargs)
    repository.review(rid,'approved','Isolated test review only; hypothesis and constraints inspected.','Test reviewer')
    spec=intervention_for_simulation(repository,rid,**kwargs)
    assert spec['simulation_ready'] and spec['proposed_value']==pytest.approx(.27)
    with pytest.raises(ValueError,match='Select a scenario'):
        intervention_for_simulation(repository,rid,**{**kwargs,'scenario_name':'invented'})
    with pytest.raises(ValueError,match='dataset'):
        intervention_for_simulation(repository,rid,**{**kwargs,'dataset_sha256':'stale'})
    repository.review(rid,'rejected','Test revocation')
    with pytest.raises(ValueError,match='approval'):intervention_for_simulation(repository,rid,**kwargs)


def test_service_blocks_pending_and_gates_failed_baseline(repository,model,events,monkeypatch):
    import smartbpm.scenario_service as service
    rid=repository.recommendations()[0]['recommendation_id']
    with pytest.raises(ValueError,match='currently approved'):run_approved_scenario(ROOT,repository,rid,'conservative',100,(1,2))
    repository.review(rid,'approved','Isolated test approval','Test reviewer')
    monkeypatch.setattr(service,'calibrate',lambda *a:(model,profile(events)))
    result,a,b=run_approved_scenario(ROOT,repository,rid,'conservative',100,(1,2))
    assert result['intervention']['approval_status']=='approved'
    assert result['baseline_validation']['reconstruction_ok']
    monkeypatch.setattr(service,'baseline_check',lambda *a:{'reconstruction_ok':True,'all_sampling_criteria_met':False})
    with pytest.raises(ValueError,match='fidelity checks failed'):run_approved_scenario(ROOT,repository,rid,'conservative',100,(1,2))


@pytest.mark.integration
def test_actual_ui_approval_comparison_export_and_rejection(repository,model,events,monkeypatch):
    from streamlit.testing.v1 import AppTest
    import smartbpm.scenario_service as service
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB',str(repository.path))
    monkeypatch.setattr(service,'calibrate',lambda *a:(model,profile(events)))
    monkeypatch.setattr('requests.post',lambda *a,**k:pytest.fail('Scenario must never call Groq'))
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception and any('No approved supported' in x.value for x in app.info)
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    next(t for t in app.text_input if t.label=='Reviewer name').set_value('Test reviewer')
    next(t for t in app.text_area if t.label=='Review notes').set_value('Automated isolated review; not production human approval.')
    next(s for s in app.selectbox if s.label=='Review decision').set_value('approved')
    next(c for c in app.checkbox if c.label.startswith('I reviewed')).check()
    next(b for b in app.button if b.label=='Save review').click().run()
    assert not app.exception
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    next(i for i in app.number_input if i.label=='Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label=='Scenario replications').set_value(2)
    next(b for b in app.button if b.label=='Run baseline and approved scenario').click().run()
    assert not app.exception and len(app.get('plotly_chart'))==3
    assert app.session_state['scenario_result']['report']['cases_per_replication']==100
    first=app.session_state['scenario_result']['report']
    next(b for b in app.button if b.label=='Run baseline and approved scenario').click().run()
    assert app.session_state['scenario_result']['report']==first
    app.sidebar.radio[0].set_value('AI Recommendations').run()
    next(s for s in app.selectbox if s.label=='Review decision').set_value('rejected')
    next(b for b in app.button if b.label=='Save review').click().run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception and any('No approved supported' in x.value for x in app.info)

def test_unsupported_approval_and_single_stratum_rejected(package,tmp_path):
    from smartbpm.recommendation_evidence import evidence_id,fingerprint,canonical
    from smartbpm.recommendation_validation import mock_response
    for mode in ['all_repeat','gap']:
        changed=deepcopy(package)
        item=changed['evidence'][0];item.pop('evidence_id')
        if mode=='all_repeat':
            item['facts']['cases']=item['facts']['cohort_cases']
        else:
            item['kind']='observed_gap';item['activities']=['Start','Review']
            item['facts']={'source':'Start','target':'Review','median_hours':1.}
            changed['activities']=['Start','Review']
        item['evidence_id']=evidence_id(item)
        changed['package_id']=fingerprint({k:v for k,v in changed.items() if k!='package_id'})
        response={'content':canonical(mock_response(changed)),'finish_reason':'stop','usage':{}}
        repo=RecommendationRepository(tmp_path/(mode+'.sqlite3'))
        generate_recommendations(changed,LLMClient(adapter_config(),FakeAdapter([response])),repo)
        rid=repo.recommendations()[0]['recommendation_id']
        with pytest.raises(ValueError,match='unsupported|both repeated'):
            repo.review(rid,'approved','Test should not approve unsupported scenarios')
        assert repo.recommendations()[0]['review_status']=='pending'

def test_standalone_demo_import_never_calls_provider(monkeypatch,capsys):
    import runpy
    monkeypatch.setenv('GROQ_API_KEY','TEST-ONLY-DO-NOT-USE')
    runpy.run_path(str(ROOT/'scripts/manual/groq_smoke.py'),run_name='import_verification')
    assert capsys.readouterr().out==''


def test_analytic_expectation_matches_hand_computation_and_monte_carlo(model):
    from smartbpm.simulation.repeat_scenario import analytic_expectation, SCENARIO_METRICS
    # Fixture: 3 of 10 cases repeat Review with 4-day spans; 7 others last 1 day.
    exact = analytic_expectation(model, -.3)
    assert exact['group_mean_days'] == pytest.approx({'repeated_target': 4., 'not_repeated_target': 1.})
    assert exact['closed_form_mean_difference'] == pytest.approx(.3*-.3*(4-1))
    m = exact['metrics']
    assert m['mean_days']['baseline'] == pytest.approx(.3*4+.7*1)
    assert m['mean_days']['difference'] == pytest.approx(exact['closed_form_mean_difference'])
    assert m['target_repetition_rate']['scenario'] == pytest.approx(.21)
    assert m['share_above_threshold']['baseline'] == 0
    result, _, _ = compare(model, -.3, 5000, (1, 2, 3, 4, 5))
    assert [row['metric'] for row in result['comparison']] == SCENARIO_METRICS
    mean = next(row for row in result['comparison'] if row['metric'] == 'mean_days')
    assert mean['analytic_difference'] == pytest.approx(-.27)
    assert mean['analytic_difference_within_mc_ci95'] is True
    assert abs(mean['absolute_difference'] - mean['analytic_difference']) < .02
    assert result['analytic_expectation'] == exact


def test_exact_profile_quantiles_and_threshold_share():
    from smartbpm.simulation.repeat_scenario import exact_profile, weighted_quantile, LONG_RUNNING_THRESHOLD_DAYS
    day = 86_400_000_000_000
    templates = [{'activities': ['A', 'B'], 'gaps_ns': [d*day], 'count': 1} for d in (1, 5, 12, 30)]
    result = exact_profile(templates, [4, 3, 2, 1])
    assert result['mean_days'] == pytest.approx((4*1+3*5+2*12+30)/10)
    assert result['median_days'] == 5 and result['p90_days'] == 12 and result['p95_days'] == 30
    assert result['share_above_threshold'] == pytest.approx(.3)
    assert LONG_RUNNING_THRESHOLD_DAYS == 11.105428240740741
    assert weighted_quantile([3, 1, 2], [1, 1, 1], .5) == 2
    with pytest.raises(ValueError): exact_profile(templates, [0, 0, 0, 0])


@pytest.mark.integration
def test_real_closed_form_matches_audit_value():
    import json
    from smartbpm.simulation.repeat_scenario import calibrate, analytic_expectation
    design = json.loads((ROOT/'outputs/reports/day7_8_split_summary.json').read_text())
    from smartbpm.simulation.repeat_scenario import LONG_RUNNING_THRESHOLD_DAYS
    assert design['threshold_days'] == LONG_RUNNING_THRESHOLD_DAYS
    sha = json.loads((ROOT/'outputs/reports/preprocessing_report.json').read_text())['output_sha256']
    model, _ = calibrate(ROOT, 'Declaration SUBMITTED by EMPLOYEE', 'full_log', sha)
    exact = analytic_expectation(model, -.3)
    assert model['repeated_cases'] == 1019 and model['cohort_cases'] == 10500
    assert exact['closed_form_mean_difference'] == pytest.approx(-.3712, abs=1e-4)
    assert exact['metrics']['mean_days']['baseline'] == pytest.approx(11.525722, abs=1e-6)
