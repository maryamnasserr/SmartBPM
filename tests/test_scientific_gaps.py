"""Scientific invariants and provenance; no causal efficacy assertion."""
from copy import deepcopy

import pandas as pd
import pytest

from test_scenario_workflow import events, model, package, repository, ROOT
from smartbpm.dashboard import C
from smartbpm.simulation.common import digest
from smartbpm.simulation.data import Partition
from smartbpm.simulation.evaluation import profile
from smartbpm.simulation.structural_repeat import fit_operator, apply_operator, validate_operator, VERSION
from smartbpm.research_traceability import validate_research_trace, build_traceability
from smartbpm.scenario_service import run_approved_scenario
from smartbpm.simulation_interventions import intervention_for_simulation


@pytest.fixture
def structural_events():
    rows=[]
    sequences={'a':['Submit','Review','Submit','Approve','End'],
               'b':['Submit','X','Submit','Submit','End'],
               'c':['Submit','X','Submit'], 'd':['Submit','End'],'e':['Other']}
    for case,sequence in sequences.items():
        for i,activity in enumerate(sequence):
            rows.append((case,activity,pd.Timestamp('2020-01-01',tz='UTC')+pd.Timedelta(hours=i),len(rows)))
    return pd.DataFrame(rows,columns=[C.case,C.activity,C.timestamp,'_source_order'])


def test_structural_probability_endpoint_eligibility_and_pairing(structural_events):
    before=structural_events.copy(deep=True)
    operator=fit_operator(Partition('train',structural_events),'Submit',-.3)
    assert operator['repeated_cases']==3 and operator['eligible_cases']==2
    assert operator['baseline_repeat_probability']==.6
    assert operator['case_selection_probability']==pytest.approx(.45)
    # Expected change: selecting .45 of the two eligible repeated cases reduces
    # the fraction by .45*2/5=.18, i.e. .6*.30, not thirty percentage points.
    assert .6-operator['case_selection_probability']*2/5==pytest.approx(.42)
    frozen=deepcopy(operator)
    changed,result=apply_operator(structural_events,operator,0)
    assert result['selected_cases']==1 and result['removed_events']==2
    assert result['duration_effect_estimate'] is None
    assert result['bypasses_unseen_in_training']
    assert changed.hypothetical_structural_copy.all()
    for _,g in changed.groupby(C.case):
        original=before.loc[before[C.case].eq(g[C.case].iloc[0])]
        assert g[C.timestamp].iloc[0]==original[C.timestamp].iloc[0]
        assert g[C.timestamp].iloc[-1]==original[C.timestamp].iloc[-1]
    pd.testing.assert_frame_equal(before,structural_events)
    pd.testing.assert_frame_equal(changed,apply_operator(structural_events,operator,0)[0])
    assert operator==frozen
    assert changed.loc[changed[C.case].eq('c'),C.activity].tolist()==['Submit','X','Submit']
    assert profile(changed)['duration_days']==profile(before)['duration_days']
    with pytest.raises(ValueError,match='compound'):apply_operator(changed,operator,0)


@pytest.mark.parametrize('partition',['validation','holdout','test'])
def test_structural_fit_rejects_evaluation(partition,structural_events):
    with pytest.raises(ValueError,match='training only'):
        fit_operator(Partition(partition,structural_events),'Submit')


@pytest.mark.parametrize('change',[0,-.51,True,float('nan'),float('inf'),'-.3'])
def test_structural_invalid_changes(structural_events,change):
    with pytest.raises(ValueError):fit_operator(Partition('train',structural_events),'Submit',change)


def test_structural_no_feasible_endpoint_preserving_pool(structural_events):
    with pytest.raises(ValueError,match='No endpoint'):
        fit_operator(Partition('train',structural_events.loc[structural_events[C.case].eq('c')]),'Submit')
    # One eligible and three terminal repeated cases make a 50% case reduction
    # impossible without breaking the endpoint constraint.
    copies=[]
    for case in ['c','f','g']:
        copy=structural_events.loc[structural_events[C.case].eq('c')].copy();copy[C.case]=case;copies.append(copy)
    copies.append(structural_events.loc[structural_events[C.case].eq('a')].copy())
    combined=pd.concat(copies,ignore_index=True);combined['_source_order']=range(len(combined))
    with pytest.raises(ValueError,match='cannot preserve'):
        fit_operator(Partition('train',combined),'Submit',-.5)


def test_structural_fixed_calibration_and_tampering(structural_events):
    operator=fit_operator(Partition('train',structural_events),'Submit')
    evaluation=structural_events.loc[structural_events[C.case].isin(['a','d'])].copy()
    _,summary=apply_operator(evaluation,operator,9)
    assert operator['case_selection_probability']==pytest.approx(.45)
    assert summary['baseline_repeat_probability']==.5  # q was not refitted here.
    damaged=deepcopy(operator);damaged['case_selection_probability']=.9
    with pytest.raises(ValueError,match='integrity'):validate_operator(damaged)
    damaged['operator_id']=digest({k:v for k,v in damaged.items() if k!='operator_id'})
    with pytest.raises(ValueError,match='mismatch'):validate_operator(damaged)
    for seed in [True,-1,2**32,1.5]:
        with pytest.raises(ValueError,match='seed'):apply_operator(evaluation,operator,seed)


def test_traceability_no_fabricated_ml_link_or_retroactive_llm_input(repository,model,events,monkeypatch):
    import smartbpm.scenario_service as service
    repository.review(repository.recommendations()[0]['recommendation_id'],'approved','Isolated test review','Test reviewer')
    rid=repository.recommendations()[0]['recommendation_id']
    monkeypatch.setattr(service,'calibrate',lambda *args:(model,profile(events)))
    report,_,_=run_approved_scenario(ROOT,repository,rid,'conservative',100,(1,2))
    assert validate_research_trace(report)
    trace=report['research_trace']
    assert trace['ML_relationship']['cited_evidence_ids']==[]
    assert trace['ML_relationship']['causal_parameter_link'] is None
    assert trace['performance_context']['provided_to_original_llm'] is False
    assert trace['performance_context']['groups']['repeated']['cases']==3
    assert trace['performance_context']['groups']['not_repeated']['cases']==7
    assert trace['evaluation_distinctions']['real_world_feasibility']=='unverified'
    assert trace['approval']['status']=='approved' and trace['code_sha256']
    for field in ['comparison','configuration','trace']:
        damaged=deepcopy(report)
        if field=='comparison':damaged['comparison'][0]['baseline']+=1
        elif field=='configuration':damaged['seeds']=[99,100]
        else:damaged['research_trace']['performance_context']['groups']['repeated']['cases']+=1
        with pytest.raises(ValueError,match='trace'):validate_research_trace(damaged)
    record=repository.recommendations()[0];record['review_status']='pending'
    with pytest.raises(ValueError,match='approved'):build_traceability(record,model,report)
    with pytest.raises(ValueError,match='do not implement'):
        intervention_for_simulation(repository,rid,engine=VERSION,dataset_sha256=model['provenance']['dataset_sha256'],model=model,scenario_name='conservative')


def test_repeat_context_counts_and_elapsed_units(structural_events):
    import importlib.util
    spec=importlib.util.spec_from_file_location('repeat_context_audit',ROOT/'scripts/analyze_repeat_context.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.repeat_context(structural_events,'Submit')
    assert result['repeated_cases']==3 and result['repeat_occurrences']==4
    assert result['immediate_predecessor_counts']=={'Review':1,'X':2,'Submit':1}
    assert result['terminal_repeat_occurrences']==1
    assert result['predecessor_to_repeat_elapsed']['mean_hours']==1
    assert result['previous_target_to_repeat_elapsed']['mean_hours']==1.75
