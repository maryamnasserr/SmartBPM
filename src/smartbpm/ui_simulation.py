"""Baseline-only Streamlit workbench; custom runs never evaluate final holdout."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm.dashboard import C
from smartbpm.simulation.common import canonical
from smartbpm.simulation.evaluation import evaluate
from smartbpm.simulation.workflow import load_bundle


def comparison_bars(reference,simulated,title,key,top=None):
    keys = sorted(set(reference)|set(simulated),key=lambda k:(-reference.get(k,0),str(k)))
    if top:
        keys = keys[:top]
    def shares(counts):
        total = sum(counts.values())
        return [counts.get(k,0)/total if total else 0 for k in keys]
    display = [str(k) if len(str(k)) < 90 else str(k)[:87]+'...' for k in keys]
    fig = go.Figure()
    for label,counts in [('Historical reference',reference),('Synthetic first replication',simulated)]:
        fig.add_bar(name=label,y=display,x=shares(counts),orientation='h',customdata=[str(k) for k in keys],
                    hovertemplate='%{customdata}<br>Share %{x:.2%}<extra>%{fullData.name}</extra>')
    fig.update_layout(title=title,barmode='group',height=max(350,len(keys)*48),
                      xaxis_tickformat='.0%',yaxis_autorange='reversed',legend_orientation='h')
    st.plotly_chart(fig,width='stretch',key=key)


def render_simulation(root):
    root = Path(root)
    st.subheader('Process Simulation')
    st.caption('BASELINE ONLY · EVENT-LOG-CALIBRATED STOCHASTIC PROCESS SIMULATION')
    st.info('Observed inter-event elapsed times are not verified service times, queue waits or employee working times. This is not an operational digital twin.')
    try:
        bundle = load_bundle(root)
    except (OSError,ValueError,KeyError,TypeError):
        st.warning('Frozen baseline artifacts are missing or inconsistent. Prepare them using the command below; Ollama and API keys are not needed.')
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
    metrics = report['metrics']
    for columns,names in [(st.columns(4),['cases','mean_days','median_days','p90_days']),
                          (st.columns(3),['p95_days','average_events','repetition_rate'])]:
        labels = {'cases':'Synthetic cases / replication','mean_days':'Mean observed duration (days)',
            'median_days':'Median duration (days)','p90_days':'P90 duration (days)','p95_days':'P95 duration (days)',
            'average_events':'Average events / case','repetition_rate':'Cases with repeated activities'}
        for column,name in zip(columns,names):
            value = metrics[name]['simulated']
            column.metric(labels[name],f'{value:.1%}' if name == 'repetition_rate' else (f'{value:,.0f}' if name == 'cases' else f'{value:.3f}'))
    st.markdown('### Historical versus synthetic behavior')
    historical,synthetic = report['reference_profile'],report['first_replication_profile']
    tabs = st.tabs(['Duration','Event counts','Activities','Transitions','Variants','Repetition and endpoints'])
    with tabs[0]:
        fig = go.Figure()
        for label,p in [('Historical reference',historical),('Synthetic first replication',synthetic)]:
            values = np.sort(p['duration_days'])
            fig.add_scatter(x=values,y=np.arange(1,len(values)+1)/len(values),mode='lines',line_shape='hv',name=label)
        fig.update_layout(xaxis_title='Observed first-to-last duration (days)',yaxis_title='Empirical cumulative fraction')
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
        fig.update_layout(title='Cases containing any repeated activity',yaxis_tickformat='.0%')
        st.plotly_chart(fig,width='stretch',key='baseline_repeat')
        comparison_bars(historical['final_activity_counts'],synthetic['final_activity_counts'],'Last recorded activity, not verified completion','baseline_endpoints')
    st.markdown('### Baseline validation and uncertainty')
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
    st.download_button('Export model configuration and provenance (JSON)',canonical({'model':model,'frozen_selection':bundle['frozen']}),
        file_name='smartbpm_baseline_model.json',mime='application/json')
    st.caption('Baseline only. Approved recommendation scenarios are not imported or applied. See docs/DAY16_17_BASELINE_SIMULATION.md.')
