"""Baseline-only Streamlit workbench; custom runs never evaluate final holdout."""
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm.dashboard import C
from smartbpm.simulation.common import canonical
from smartbpm.simulation.evaluation import evaluate
from smartbpm.simulation.workflow import load_bundle


def comparison_bars(reference,simulated,title,key,top=None,labels=('Historical reference','Synthetic first replication')):
    keys = sorted(set(reference)|set(simulated),key=lambda k:(-reference.get(k,0),str(k)))
    if top:
        keys = keys[:top]
    def shares(counts):
        total = sum(counts.values())
        return [counts.get(k,0)/total if total else 0 for k in keys]
    display = [str(k) if len(str(k)) < 90 else str(k)[:87]+'...' for k in keys]
    fig = go.Figure()
    for label,counts in [(labels[0],reference),(labels[1],simulated)]:
        fig.add_bar(name=label,y=display,x=shares(counts),orientation='h',customdata=[str(k) for k in keys],
                    hovertemplate='%{customdata}<br>Share %{x:.2%}<extra>%{fullData.name}</extra>')
    fig.update_layout(title=title,barmode='group',height=max(350,len(keys)*48),
                      xaxis_tickformat='.0%',yaxis_autorange='reversed',legend_orientation='h')
    st.plotly_chart(fig,width='stretch',key=key)


def render_legacy_simulation(root):
    root = Path(root)
    st.subheader('Process Simulation')
    st.caption('BASELINE ONLY · EVENT-LOG-CALIBRATED STOCHASTIC PROCESS SIMULATION')
    st.warning('Improvement scenario comparison is not available: the implemented model supports baseline validation only. No intervention effect has been established.')
    st.info('Observed inter-event elapsed times are not verified service times, queue waits or employee working times. This is not an operational digital twin.')
    try:
        bundle = load_bundle(root)
    except (OSError,ValueError,KeyError,TypeError):
        st.warning('Frozen baseline artifacts are missing or inconsistent. Prepare them using the command below; No LLM provider or API key is needed.')
        st.code('.\\.venv\\Scripts\\python.exe scripts/run_baseline_simulation.py',language='powershell')
        return
    model,holdout = bundle['model'],bundle['holdout']
    st.write(f"Empirical semi-Markov model, order {model['order']}; calibrated on {model['training_cases']:,} simulation-training cases. Starts, next/terminal probabilities and empirical gap distributions come from training only.")
    st.caption(f"Population: {model['provenance']['permitted_cases']:,} mature frozen ML-training cases from DomesticDeclarations.xes. Later ML cohorts and the locked ML test are excluded. Sidebar cohort filters do not change this frozen model.")
    with st.expander('Calibration, split policy and limitations'):
        st.write(bundle['frozen']['split'])
        st.write(model['provenance']['limitations'])
        st.write(model['assumptions'])
        st.caption('Final simulation holdout is read-only. Custom runs compare with simulation validation only; no improved scenario or recommendation is applied.')
    with st.form('baseline_controls'):
        columns = st.columns(3)
        number = columns[0].number_input('Synthetic cases',min_value=100,max_value=5000,value=1000,step=100)
        seed = columns[1].number_input('Simulation seed',min_value=0,max_value=2**32-11,value=42,step=1)
        replications = columns[2].number_input('Replications',min_value=2,max_value=10,value=3,step=1)
        run = st.form_submit_button('Run baseline simulation')
    current = st.session_state.get('baseline_current')
    if current and current['model_id'] != model['model_id']:
        st.session_state.pop('baseline_current',None)
        current = None
    if run:
        try:
            with st.spinner('Sampling baseline cases and comparing against simulation validation...'):
                report,events = evaluate(model,bundle['validation'],int(number),[int(seed)+i for i in range(int(replications))])
            current = {'model_id':model['model_id'],'report':report,'events':events}
            st.session_state['baseline_current'] = current
            st.session_state['baseline_display'] = 'Latest validation-only run'
        except (OSError,ValueError,KeyError):
            st.error('Baseline run failed validation; no partial run is presented.')
    options = ['Frozen final simulation holdout'] + (['Latest validation-only run'] if current else [])
    selected = st.selectbox('Results displayed',options,key='baseline_display')
    if selected == 'Latest validation-only run':
        report,events = current['report'],current['events']
    else:
        report = holdout
        events = pd.read_parquet(root/'outputs/simulations/baseline/synthetic_events.parquet')
    st.caption(f"Reference: simulation {report['reference_partition']} · {report['replications']} replications · {report['cases_per_replication']:,} synthetic cases per replication. Chart/export event log uses the first replication; KPI values average the replications.")
    if report['all_criteria_met']:
        st.info('All predefined exploratory criteria met for this comparison. This does not validate interventions or real-world causality.')
    else:
        st.warning('Predefined baseline acceptance criteria are NOT all met. Important discrepancies remain; this result does not support validated scenario experimentation.')
    render_results(report,events)
    st.download_button('Export model configuration and provenance (JSON)',canonical({'model':model,'frozen_selection':bundle['frozen']}),
        file_name='smartbpm_baseline_model.json',mime='application/json')
    st.caption('Baseline only. Approved recommendation scenarios are not imported or applied. See docs/archive/DAY16_17_BASELINE_SIMULATION.md.')


def render_results(report,events):
    metrics = report['metrics']
    for columns,names in [(st.columns(4),['cases','mean_days','median_days','p90_days']),
                          (st.columns(3),['p95_days','average_events','repetition_rate'])]:
        labels = {'cases':'Synthetic cases / replication','mean_days':'Simulated mean span (days)',
            'median_days':'Simulated median span (days)','p90_days':'Simulated P90 span (days)','p95_days':'Simulated P95 span (days)',
            'average_events':'Average events / case','repetition_rate':'Cases with repeated activities'}
        for column,name in zip(columns,names):
            value = metrics[name]['simulated']
            column.metric(labels[name],f'{value:.1%}' if name == 'repetition_rate' else (f'{value:,.0f}' if name == 'cases' else f'{value:.3f}'))
    st.markdown('### E. Historical versus simulated comparison')
    historical,synthetic = report['reference_profile'],report['first_replication_profile']
    tabs = st.tabs(['Duration','Event counts','Activities','Transitions','Variants','Repetition and endpoints'])
    with tabs[0]:
        fig = go.Figure()
        for label,p in [('Historical reference',historical),('Synthetic first replication',synthetic)]:
            values = np.sort(p['duration_days'])
            fig.add_scatter(x=values,y=np.arange(1,len(values)+1)/len(values),mode='lines',line_shape='hv',name=label)
        fig.update_layout(xaxis_title='First-to-last recorded span (days); synthetic series is simulated',yaxis_title='Empirical cumulative fraction')
        st.plotly_chart(fig,width='stretch',key='baseline_duration')
    with tabs[1]:
        from collections import Counter
        comparison_bars(Counter(historical['event_counts']),Counter(synthetic['event_counts']),'Case event-count distribution','baseline_counts')
    with tabs[2]:
        comparison_bars(historical['activity_counts'],synthetic['activity_counts'],'Activity share of all events','baseline_activities')
    with tabs[3]:
        comparison_bars(historical['transition_counts'],synthetic['transition_counts'],'Most common observed transitions (display subset)','baseline_transitions',12)
    with tabs[4]:
        comparison_bars(historical['variant_counts'],synthetic['variant_counts'],'Common exact variants (display subset)','baseline_variants',8)
        st.caption('Evaluation includes every observed/generated variant, including variants absent from the historical reference. Display is limited to the most common historical variants.')
    with tabs[5]:
        fig = go.Figure(go.Bar(x=['Historical reference','Synthetic first replication'],
            y=[historical['metrics']['repetition_rate'],synthetic['metrics']['repetition_rate']]))
        fig.update_layout(title='Cases containing any repeated activity',yaxis_title='Fraction of cases in each population',yaxis_tickformat='.0%')
        st.plotly_chart(fig,width='stretch',key='baseline_repeat')
        comparison_bars(historical['final_activity_counts'],synthetic['final_activity_counts'],'Last recorded activity, not verified completion','baseline_endpoints')
    st.markdown('### Validation errors and uncertainty')
    st.dataframe([{'metric':name,'historical':row['historical'],'synthetic_mean':row['simulated'],
        'absolute_error':row['absolute_error'],'relative_error':row['relative_error'],
        'Monte_Carlo_mean_CI95_low':row['mc_mean_ci95'][0],'Monte_Carlo_mean_CI95_high':row['mc_mean_ci95'][1]}
        for name,row in metrics.items() if name not in ('cases','events')],hide_index=True,width='stretch')
    st.dataframe([{'criterion':name,**row} for name,row in report['acceptance'].items()],hide_index=True,width='stretch')
    st.caption(report['uncertainty_scope'])
    st.caption('Distribution distances and replication-by-replication values are included in the JSON export. Sampling variability is different from model error.')
    st.markdown('### Example synthetic cases')
    identifier = st.selectbox('Synthetic case',events[C.case].unique().tolist()[:20])
    case = events.loc[events[C.case].eq(identifier)]
    st.write(' → '.join(case[C.activity]))
    st.caption(f"Synthetic observed duration: {(case[C.timestamp].iloc[-1]-case[C.timestamp].iloc[0]).total_seconds()/86400:.6f} days. All timestamps use an illustrative fixed origin, not modeled arrivals.")
    st.dataframe(case[[C.case,C.activity,C.timestamp,'elapsed_ns','synthetic']],hide_index=True,width='stretch')
    st.markdown('### Export baseline artifacts')
    st.download_button('Export synthetic event log (CSV)',events.to_csv(index=False).encode(),
        file_name='smartbpm_baseline_SYNTHETIC_events.csv',mime='text/csv')
    st.download_button('Export simulation summary and validation (JSON)',canonical(report),
        file_name='smartbpm_baseline_validation.json',mime='application/json')


TRACE_METHOD='Complete-history baseline'
LEGACY_METHOD='Legacy (for comparison only)'


def render_simulation(root):
    from smartbpm import ui_components as ui
    from smartbpm.ui_scenarios import render_trust, saved_baseline_checks
    ui.evidence_badge('whatif')
    st.info(ui.WHAT_IF_NOTE, icon='🧪')
    ui.scope_note('fixed training declarations to build the baseline model and later development-validation '
                  'declarations to check it')
    render_trust(saved_baseline_checks(root), numbers='the simulated numbers below')
    # The complete-history baseline is the default (index 0); the legacy transition model is kept
    # only so its frozen, failed validation can be compared. No model logic differs by label.
    method=st.radio('Baseline method', [TRACE_METHOD,LEGACY_METHOD],index=0,
        horizontal=True,key='simulation_method',
        help='The complete-history baseline preserves recorded path/timing relationships. The legacy transition model and its frozen results remain available for comparison only.')
    if method==LEGACY_METHOD:
        render_legacy_simulation(root)
        return
    render_trace_simulation(Path(root))


def render_trace_simulation(root):
    from smartbpm.simulation.trace_workflow import load_trace_bundle,run_trace_validation
    st.subheader('Process Simulation')
    st.markdown('### A. Baseline process')
    st.write('Generate synthetic declaration histories by sampling complete training histories with replacement. Each sampled path keeps its recorded elapsed-gap pattern. This is a limited statistical replay baseline, not a staffing or queue simulation.')
    st.info('Observed gaps include waiting and unrecorded work. They are not measured service times. No real-world improvement or causal effect is simulated.')
    try:
        bundle=load_trace_bundle(root)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        st.error('Complete-history baseline artifacts are missing or inconsistent. No substitute results are shown.')
        st.code('.\\.venv\\Scripts\\python.exe scripts/run_trace_baseline.py',language='powershell')
        with st.expander('Diagnostic details'):
            st.write(type(exc).__name__+': '+str(exc))
        return
    model=bundle['model']
    st.caption(f"Calibration: {model['training_cases']:,} training declarations and {model['training_events']:,} recorded events. Reference: {bundle['report']['reference_profile']['metrics']['cases']:,} later development-validation declarations. Sidebar historical filters do not alter these populations.")
    st.warning('This model was introduced after examining the legacy baseline. Comparisons reuse development validation and are exploratory; no fresh independent holdout claim is made. Later ML validation/test histories are excluded.')
    st.markdown('### B. Simulation configuration')
    st.caption('Case count is per replication. Seeds determine reproducible sampling; replications estimate Monte Carlo variability conditional on this fixed model.')
    settings=st.session_state.get('trace_settings',{'trace_number':1000,'trace_seed':42,'trace_replications':3})
    for key,value in settings.items():
        if key not in st.session_state:
            st.session_state[key]=value
    with st.form('trace_controls'):
        a,b,c=st.columns(3)
        number=a.number_input('Synthetic cases',min_value=100,max_value=5000,step=100,key='trace_number')
        seed=b.number_input('Simulation seed',min_value=0,max_value=2**32-11,step=1,key='trace_seed')
        replications=c.number_input('Replications',min_value=2,max_value=10,step=1,key='trace_replications')
        st.markdown('### C. Run simulation')
        run=st.form_submit_button('Run baseline simulation')
    current=st.session_state.get('trace_current')
    if current and current['model_id']!=model['model_id']:
        st.session_state.pop('trace_current',None);current=None
    if run:
        st.session_state['trace_settings']={'trace_number':int(number),'trace_seed':int(seed),'trace_replications':int(replications)}
        st.session_state.pop('trace_current',None)
        current=None
        try:
            with st.spinner('Sampling complete training histories and comparing with development validation...'):
                report,events=run_trace_validation(model,bundle['validation'],int(number),tuple(int(seed)+i for i in range(int(replications))))
            current={'model_id':model['model_id'],'report':report,'events':events}
            st.session_state['trace_current']=current
            st.session_state['trace_display']='Latest custom validation run'
            st.session_state['trace_selected_result']='Latest custom validation run'
        except (OSError,ValueError,KeyError,TypeError) as exc:
            st.error('Simulation failed; no partial result was saved. '+str(exc))
            return
    options=['Prepared development-validation run']+(['Latest custom validation run'] if current else [])
    if st.session_state.get('trace_display') not in options:
        stored=st.session_state.get('trace_selected_result',options[-1])
        st.session_state['trace_display']=stored if stored in options else options[0]
    selected=st.selectbox('Results displayed',options,key='trace_display')
    st.session_state['trace_selected_result']=selected
    if selected=='Latest custom validation run':
        report,events=current['report'],current['events']
    else:
        report=bundle['report']
        events=pd.read_parquet(bundle['folder']/'synthetic_events.parquet')
    st.markdown('### D. Simulation results')
    st.caption(f"SIMULATED: {report['cases_per_replication']:,} cases per replication, {report['replications']} replications. KPI values average replications; charts and event export use the first replication. Reference: simulation development validation, not full-log or ML test performance.")
    if report['all_criteria_met']:
        st.info('All existing exploratory tolerances are met for this run. This does not validate interventions, future performance or causality.')
    else:
        st.warning('Some exploratory tolerances are not met. Inspect the errors below; execution success does not imply an accepted process model.')
    render_results(report,events)
    st.markdown('### F. Assumptions and limitations')
    st.write('Estimated: empirical frequencies of whole recorded histories. Assumed: future samples resemble the restricted training population. Simulated: new synthetic case IDs and sampled histories. Observed: the separate validation reference.')
    with st.expander('Model assumptions, population and calculation details'):
        for limitation in model['assumptions']+model['provenance']['limitations']:
            st.write('- '+limitation)
        st.write(bundle['design'])
        st.caption('The bootstrap can only replay training path/gap combinations. It cannot estimate intervention effects, unseen behavior, workforce capacity, true completion rates, calendar response or arrivals. Equal-time events preserve recorded source order without proving causality.')
    st.download_button('Export model configuration and provenance (JSON)',canonical(model),
        file_name='smartbpm_trace_baseline_model.json',mime='application/json')
    st.caption('Future approved intervention payloads retain their existing handoff schema. This baseline rejects interventions until a separately tested scenario engine is implemented. No LLM is required.')
