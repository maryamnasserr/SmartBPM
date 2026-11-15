"""Human-approved retrospective simulation and comparison workbench (repetition and observed-gap engines)."""
import sqlite3

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm.recommendation_evidence import canonical
from smartbpm.simulation import gap_scenario
from smartbpm.simulation.repeat_scenario import ENGINE, ASSUMPTIONS
from smartbpm.simulation_interventions import approved_specs
from smartbpm.scenario_service import run_approved_scenario
from smartbpm.ui_recommendations import repository_for, show_evidence


LABELS = {'mean_days':'Mean observed span (days; composition only)',
          'median_days':'Median observed span (days; composition only)',
          'p90_days':'P90 observed span (days; composition only)',
          'p95_days':'P95 observed span (days; composition only)',
          'share_above_threshold':'Share of cases above 11.105-day long-running threshold (fraction)',
          'average_events':'Recorded events per synthetic case',
          'target_repetition_rate':'Cases repeating the target activity (fraction)',
          'repetition_rate':'Cases repeating any activity (fraction)',
          'edge_gap_hours_mean':'Mean recorded gap on the selected transition (hours)'}
ENGINES = {'Repetition': ENGINE, 'Observed gap': gap_scenario.ENGINE}
WHAT_IF = 'Modelled what-if on recorded histories; not a forecast or proven saving.'
WARNINGS = {
    ENGINE: 'Retrospective sensitivity analysis. Duration differences reflect sampling different historical histories; '
            'they do not estimate time saved by preventing repetition in the same case.',
    gap_scenario.ENGINE: 'Retrospective what-if. Every recorded elapsed gap on ONE transition is shortened by the '
                         'approved relative change; routing and all other gaps stay as recorded. Recorded gaps include '
                         'waiting and unobserved work, so this is not time saved by any specific measure.'}


def label_for(metric):
    return LABELS.get(metric, metric.replace('_', ' '))


VIEWS = ('Approved AI recommendation scenarios', 'What-if analysis (analyst runs)')


def render_scenarios(root):
    st.subheader('Approved Scenario & Comparison')
    view = st.radio('Scenario Comparison view', VIEWS, horizontal=True, key='scenario_view')
    if view == VIEWS[1]:
        from smartbpm.ui_whatif import render_whatif
        render_whatif(root)
        return
    st.caption('Historical observations calibrate this model. ML predictions and LLM suggestions are separate evidence. Only explicit human approval authorizes a scenario; no Groq request is made here.')
    try:
        repository = repository_for(root)
        by_engine = {name: [s for s in approved_specs(repository, engine=engine) if s['simulation_ready']]
                     for name, engine in ENGINES.items()}
        records = {r['recommendation_id']:r for r in repository.recommendations()}
        blocked = {s['recommendation_id']: s for engine in ENGINES.values()
                   for s in approved_specs(repository, engine=engine) if s['support_status'] == 'legacy_blocked'}
    except (ValueError, OSError, sqlite3.Error):
        st.error('Recommendation storage or validation is unavailable.')
        return
    for rid_blocked, spec_blocked in blocked.items():
        st.warning(records[rid_blocked]['content']['title'] + ' · ' + rid_blocked + ' — ' + spec_blocked['support_reason'])
    if not any(by_engine.values()):
        st.session_state.pop('scenario_result', None)
        st.info('No approved supported real-model recommendation. Review a repetition or observed-gap recommendation '
                'on AI Recommendations first. Pending, rejected, invalid and mock recommendations cannot run.')
        return
    names = list(ENGINES)
    default = next(i for i, name in enumerate(names) if by_engine[name])
    engine_name = st.radio('Scenario engine', names, index=default, horizontal=True, key='scenario_engine',
                           format_func=lambda name: f'{name} ({len(by_engine[name])} approved)')
    engine = ENGINES[engine_name]
    specs = by_engine[engine_name]
    st.warning(WARNINGS[engine])
    st.info(WHAT_IF)
    if not specs:
        st.session_state.pop('scenario_result', None)
        st.info(f'No approved supported real-model recommendation for the {engine_name.lower()} engine. '
                'Choose the other engine or approve a matching recommendation first.')
        return
    lookup = {s['recommendation_id']:s for s in specs}
    rid = st.selectbox('Approved recommendation', list(lookup),
        format_func=lambda key: records[key]['content']['title']+' · '+key, key='scenario_recommendation_'+engine_name)
    spec = lookup[rid]; record = records[rid]
    gap = engine == gap_scenario.ENGINE
    target = (spec['source_activity'] + ' → ' + spec['target_activity']) if gap else spec['target_activity']
    st.caption('Approved intervention: '+rid+' · '+target)
    with st.expander('Supporting evidence and human review', expanded=True):
        for evidence in record['evidence_provenance']:
            show_evidence(evidence)
        st.write('Approval notes: '+record['review_notes'])
        if record.get('reviewer'):
            st.write('Reviewed by: '+record['reviewer'])
        for field in ('suggested_change','expected_mechanism','assumptions','risks','uncertainty'):
            st.write(field.replace('_',' ').title()+':')
            st.write(record['content'][field])
    scenario = st.selectbox('Approved scenario name', [s['name'] for s in spec['scenarios']], key='scenario_name')
    delta = next(s['relative_change'] for s in spec['scenarios'] if s['name'] == scenario)
    if gap:
        base = spec['baseline_median_gap_hours']
        st.dataframe([{'transition': target, 'intervention': spec['intervention_type'], 'parameter': spec['parameter'],
                       'baseline_median_gap_hours': base, 'relative_change': delta,
                       'scaled_median_gap_hours': base * (1 + delta) if base is not None else None}],
                     hide_index=True, width='stretch')
        st.caption('Every recorded gap on this transition is multiplied by (1 + relative change); the table shows the '
                   'effect on the median. Other transitions, routing and event counts are unchanged.')
    else:
        p = spec['baseline_repeated_cases']/spec['baseline_cohort_cases']
        st.dataframe([{'target':spec['target_activity'],'intervention':spec['intervention_type'],
                       'parameter':spec['parameter'],'original_probability':p,
                       'relative_change':delta,'proposed_probability':p*(1+delta)}], hide_index=True, width='stretch')
        st.caption('Relative multiplier: new probability = historical probability × (1 + relative change). This changes a case fraction, not percentage points. Both conditional history distributions remain fixed.')
    with st.form('scenario_controls'):
        a,b,c = st.columns(3)
        number = a.number_input('Scenario cases per replication', min_value=100,max_value=5000,value=2000,step=100)
        seed = b.number_input('Scenario random seed', min_value=0,max_value=2**32-21,value=31001,step=1)
        reps = c.number_input('Scenario replications', min_value=2,max_value=20,value=5,step=1)
        run = st.form_submit_button('Run baseline and approved scenario')
    signature = (engine, rid, scenario, spec['evidence_package_id'], delta, record['review_history'], number, seed, reps)
    current = st.session_state.get('scenario_result')
    if current and current['signature'] != signature:
        st.session_state.pop('scenario_result', None); current = None
    if run:
        st.session_state.pop('scenario_result', None); current = None
        try:
            with st.spinner('Verifying evidence and approval, checking baseline fidelity, then running paired scenarios...'):
                report,a,b = run_approved_scenario(root,repository,rid,scenario,int(number),tuple(int(seed)+i for i in range(int(reps))))
            current = {'signature':signature,'report':report,'baseline_events':a,'scenario_events':b}
            st.session_state['scenario_result'] = current
        except (ValueError,OSError,KeyError,TypeError,sqlite3.Error) as exc:
            st.error('Scenario was not published: '+str(exc))
            return
    if not current:
        st.info('Run the paired experiment to calculate results. No scenario results are hardcoded.')
        return
    report = current['report']
    st.success('Retrospective reconstruction and sampling fidelity checks passed. This is not independent predictive validation.')
    st.markdown('### Baseline versus proposed scenario')
    rows = []
    for row in report['comparison']:
        rows.append({'outcome':label_for(row['metric']), 'baseline':row['baseline'], 'scenario':row['scenario'],
                     'absolute_difference':row['absolute_difference'], 'percentage_difference':row['percentage_difference'],
                     'paired_MC_CI95_low':row['paired_difference_ci95'][0], 'paired_MC_CI95_high':row['paired_difference_ci95'][1],
                     'paired_replication_SD':row['paired_difference_sd'],
                     'analytic_baseline':row.get('analytic_baseline'), 'analytic_scenario':row.get('analytic_scenario'),
                     'analytic_difference':row.get('analytic_difference'),
                     'analytic_inside_MC_CI95':row.get('analytic_difference_within_mc_ci95')})
    st.dataframe(rows,hide_index=True,width='stretch')
    analytic = report.get('analytic_expectation')
    if analytic:
        st.info('Closed-form expectation: this is a deterministic transformation or reweighting of historical cases, so '
                'the exact answer can be calculated without simulation. Expected change in mean span = '
                f"{analytic['closed_form_mean_difference']:+.3f} days. The Monte Carlo columns only estimate the analytic columns.")
        st.caption(analytic['quantile_definition']+' Long-running threshold: '
                   f"{analytic['long_running_threshold_days']} days (frozen ML research cutoff, used here as a descriptive KPI only).")
    st.caption('Differences are scenario minus baseline. Intervals use paired replications with common random numbers; they exclude model and intervention uncertainty. A fraction difference is not a percentage-point count unless multiplied by one hundred.')
    if gap:
        render_gap_tabs(report)
    else:
        render_repetition_tabs(report)
    st.markdown('### Interpretation and limitations')
    for row in report['comparison']:
        lo,hi = row['paired_difference_ci95']
        direction = 'inconclusive at this Monte Carlo precision' if lo <= 0 <= hi else ('higher' if row['absolute_difference'] > 0 else 'lower')
        st.write(label_for(row['metric'])+': '+direction+' in this conditional experiment.')
    st.write('- '+WHAT_IF)
    for assumption in (gap_scenario.ASSUMPTIONS if gap else ASSUMPTIONS):
        st.write('- '+assumption)
    st.download_button('Export scenario comparison (JSON)',canonical(report),file_name='smartbpm_scenario_comparison.json',mime='application/json')
    st.download_button('Export comparison table (CSV)',pd.DataFrame(rows).to_csv(index=False).encode(),file_name='smartbpm_scenario_comparison.csv',mime='text/csv')
    for arm in ('baseline','scenario'):
        st.download_button('Export '+arm+' synthetic events (first replication)',current[arm+'_events'].to_csv(index=False).encode(),
                           file_name='smartbpm_'+arm+'_SYNTHETIC.csv',mime='text/csv')


def render_baseline_validation(report):
    validation = report['baseline_validation']
    st.write(validation['validation_scope'])
    st.dataframe([{'seed':r['seed'],'mean_span_days':r['metrics']['mean_days'],
                   'duration_KS':r['distances']['duration_ks'],'transition_TV':r['distances']['transition_tv'],
                   'all_criteria_met':all(c['passed'] for c in r['acceptance'].values())}
                  for r in validation['per_replication']],hide_index=True,width='stretch')
    st.write('Historical calibration metrics:',validation['historical_metrics'])
    st.warning('The earlier temporal baselines still fail later-period validation. Same-population reconstruction does not resolve or supersede that failure.')


def span_chart(report, key):
    fig = go.Figure()
    for arm,label in [('baseline','Baseline'),('scenario','Proposed scenario')]:
        fig.add_box(y=[r[arm]['mean_days'] for r in report['per_replication']],name=label,boxpoints='all')
    fig.update_layout(yaxis_title='Mean recorded span (days); noncausal sensitivity')
    st.plotly_chart(fig,width='stretch',key=key)


def render_repetition_tabs(report):
    tabs = st.tabs(['Repetition','Case span','Routing','Baseline validation'])
    with tabs[0]:
        fig = go.Figure()
        for arm,label in [('baseline','Baseline'),('scenario','Proposed scenario')]:
            fig.add_scatter(x=report['seeds'],y=[r[arm]['target_repetition_rate'] for r in report['per_replication']],name=label,mode='lines+markers')
        fig.update_layout(xaxis_title='Replication seed',yaxis_title='Fraction repeating target',yaxis_tickformat='.1%')
        st.plotly_chart(fig,width='stretch',key='scenario_repetition_chart')
    with tabs[1]:
        span_chart(report, 'scenario_duration_chart')
    with tabs[2]:
        from smartbpm.ui_simulation import comparison_bars
        profiles = report['first_replication_profiles']
        comparison_bars(profiles['baseline']['transition_counts'],profiles['scenario']['transition_counts'],
                        'Transition share: baseline versus scenario (first replication)','scenario_routing',12,
                        labels=('Simulated baseline','Simulated proposed scenario'))
        st.caption('Marginal routing changes are induced by reweighting historical groups. No individual transition parameter was changed.')
    with tabs[3]:
        render_baseline_validation(report)


def render_gap_tabs(report):
    tabs = st.tabs(['Transition gap','Case span','Baseline validation'])
    with tabs[0]:
        fig = go.Figure()
        for arm,label in [('baseline','Baseline'),('scenario','Proposed scenario')]:
            fig.add_scatter(x=report['seeds'],y=[r[arm]['edge_gap_hours_mean'] for r in report['per_replication']],name=label,mode='lines+markers')
        fig.update_layout(xaxis_title='Replication seed',
                          yaxis_title='Mean recorded gap on '+report['source_activity']+' → '+report['target_activity']+' (hours)')
        st.plotly_chart(fig,width='stretch',key='scenario_gap_chart')
        st.caption('Only gaps on this transition change. Routing and event counts are identical in both arms.')
    with tabs[1]:
        span_chart(report, 'scenario_gap_duration_chart')
    with tabs[2]:
        render_baseline_validation(report)
