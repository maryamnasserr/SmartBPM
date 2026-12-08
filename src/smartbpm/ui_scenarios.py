"""Simulation & Comparison page, main view: what might happen if we make an approved change?

PRESENTATION ONLY. Every number comes from ``scenario_service.run_approved_scenario``
(paired Monte Carlo replications plus the engines' closed-form expectation) or from the
saved, hash-checked baseline validation reports. Nothing here changes simulation logic,
criteria, seeds or scenarios.

Main view: which approved recommendation is tested, before/after KPI cards, one plain
sentence built from the results, a "what this is and isn't" box and an honest trust
indicator. Analyst section: both engines' technical details, validation, Monte Carlo
versus closed form, routing comparisons and exports.

Pure helpers (``duration_parts``, ``signed_duration``, ``change_phrase``, ``effect_sentence``,
``change_description``, ``kpi_cards``, ``trust_status``, ``saved_baseline_checks``, ``fidelity_counts``) are testable
without a running app.
"""
import json
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.business_view import activity_label
from smartbpm.io_utils import file_hash
from smartbpm.recommendation_evidence import canonical
from smartbpm.simulation import gap_scenario
from smartbpm.simulation.repeat_scenario import ENGINE, ASSUMPTIONS
from smartbpm.simulation_interventions import approved_specs
from smartbpm.scenario_service import run_approved_scenario
from smartbpm.ui_recommendations import repository_for, show_evidence
from smartbpm.ui_decision_trail import render_decision_trail


PAGE_QUESTION = 'What might happen if we make the change?'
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
# Plain-language caveat per engine, shown in the main "what this is and isn't" box.
ENGINE_NOTES = {
    ENGINE: 'Faster times come from replaying more of the past declarations that had no repeat. It does not '
            'measure time saved by removing a repeat inside the same declaration.',
    gap_scenario.ENGINE: 'Only the recorded wait between the two steps is shortened. That wait includes queueing and '
                         'unrecorded work, so it is not the time any specific measure would save.'}
# Saved baseline-model reports used by the trust indicator: (description, report, manifest, manifest hash lookup).
BASELINE_REPORTS = (
    ('First baseline model, checked once on held-back declarations',
     'outputs/reports/day16_17/holdout.json', 'outputs/reports/day16_17/manifest.json',
     lambda manifest: manifest['holdout_sha256']),
    ('Complete-history model, checked on later development declarations',
     'outputs/simulations/trace_baseline/validation.json', 'outputs/simulations/trace_baseline/manifest.json',
     lambda manifest: manifest['files']['validation.json']),
)
KPI_METRICS = (
    ('mean_days', 'Average time to finish',
     'Average time from first to last recorded step, before → after the change. Simulated from past declarations.'),
    ('median_days', 'Typical (median) time to finish',
     'Half of declarations finish faster than this, before → after the change. Simulated from past declarations.'),
    ('share_above_threshold', 'Share of slow declarations',
     'Share of declarations taking longer than the slow cut-off ({threshold}), before → after the change.'),
)


def label_for(metric):
    return LABELS.get(metric, metric.replace('_', ' '))


def step_label(activity):
    """Business label for a recorded activity, falling back to the raw name (e.g. synthetic test logs)."""
    try:
        return activity_label(activity)
    except (KeyError, ValueError):
        return str(activity)


def _number(value):
    value = abs(value)
    return f'{value:.1f}' if value < 10 else f'{value:,.0f}'


def duration_parts(days, hours=None):
    """(number text, unit) for a non-negative-looking duration; hours below one day unless ``hours`` is given."""
    use_hours = abs(days) < 1 if hours is None else hours
    value = days * 24 if use_hours else days
    unit = ('hour' if use_hours else 'day') + ('' if round(abs(value), 1) == 1 else 's')
    return _number(value), unit


def signed_duration(days):
    """'-5.2 hours' / '+1.3 days' — a difference in days, in hours when under one day."""
    text, unit = duration_parts(days)
    sign = '-' if days < 0 else '+'
    return f'{sign}{text} {unit}'


def signed_number(value):
    """'+1.3' / '-0.04': two decimals for small non-zero values, so they never read as '-0.0'."""
    sign = '-' if value < 0 else '+'
    return sign + (f'{abs(value):.2f}' if 0 < abs(value) < 0.1 else _number(value))


def duration_with_range(difference, low, high):
    """'-1.3 hours (range -3.1 to +0.4 hours)': difference and its 95% range in one unit (hours below one day)."""
    use_hours = max(abs(difference), abs(low), abs(high)) < 1
    scale, unit = (24, 'hours') if use_hours else (1, 'days')
    return (f'{signed_number(difference * scale)} {unit} '
            f'(range {signed_number(low * scale)} to {signed_number(high * scale)} {unit})')


def interval_contains_zero(row):
    low, high = row['paired_difference_ci95']
    return low is None or high is None or low <= 0 <= high


def change_phrase(engine, spec, relative_change):
    """'If repeats of “X” dropped by 30%' / 'If the wait between “A” and “B” were 30% shorter'."""
    percent = round(abs(relative_change) * 100)
    if engine == gap_scenario.ENGINE:
        return (f'If the wait between “{step_label(spec["source_activity"])}” and '
                f'“{step_label(spec["target_activity"])}” were {percent}% shorter')
    return f'If repeats of “{step_label(spec["target_activity"])}” dropped by {percent}%'


def change_description(engine, spec, relative_change):
    """The approved change itself, for the 'Testing' box."""
    percent = round(abs(relative_change) * 100)
    if engine == gap_scenario.ENGINE:
        return (f'the recorded wait between “{step_label(spec["source_activity"])}” and '
                f'“{step_label(spec["target_activity"])}” is {percent}% shorter')
    return f'{percent}% fewer declarations repeat “{step_label(spec["target_activity"])}”'


def effect_sentence(phrase, row):
    """Plain sentence about the average time to finish, from the paired difference and its 95% interval."""
    if interval_contains_zero(row):
        low, high = row['paired_difference_ci95']
        if low is None or high is None:
            return (f'{phrase}, there would be no clear effect on how long the average declaration takes '
                    '(the likely range includes no change).')
        use_hours = max(abs(low), abs(high)) < 1
        scale, unit = (24, 'hours') if use_hours else (1, 'days')
        return (f'{phrase}, there would be no clear effect on how long the average declaration takes '
                f'(likely range: {signed_number(low * scale)} to {signed_number(high * scale)} {unit}, '
                'which includes no change).')
    difference = row['absolute_difference']
    use_hours = abs(difference) < 1
    amount, unit = duration_parts(difference, use_hours)
    low, high = sorted(abs(bound) for bound in row['paired_difference_ci95'])
    (low_text, _), (high_text, range_unit) = duration_parts(low, use_hours), duration_parts(high, use_hours)
    direction = 'sooner' if difference < 0 else 'later'
    return (f'{phrase}, the average declaration would finish about {amount} {unit} {direction} '
            f'(likely range: {low_text}–{high_text} {range_unit}).')


def kpi_cards(report):
    """(label, value, delta, delta_color, help) before → after cards; absent metrics are skipped."""
    rows = {row['metric']: row for row in report['comparison']}
    threshold = (report.get('analytic_expectation') or {}).get('long_running_threshold_days')
    threshold_text = f'about {threshold:.1f} days' if threshold else 'the research cut-off'
    cards = []
    for metric, label, help_text in KPI_METRICS:
        row = rows.get(metric)
        if row is None:
            continue
        before, after, difference = row['baseline'], row['scenario'], row['absolute_difference']
        low, high = row['paired_difference_ci95']
        if metric == 'share_above_threshold':
            value = f'{before:.1%} → {after:.1%}'
            delta = f'{difference * 100:+.1f} percentage points'
            if low is not None and high is not None:
                delta += f' (range {low * 100:+.1f} to {high * 100:+.1f})'
        else:
            # Always one decimal, so a small change stays visible (12.0 → 11.8, not 12 → 12).
            scale, unit = (24, 'hours') if max(abs(before), abs(after)) < 1 else (1, 'days')
            value = f'{before * scale:,.1f} → {after * scale:,.1f} {unit}'
            delta = (duration_with_range(difference, low, high) if low is not None and high is not None
                     else signed_duration(difference))
        # Grey when the likely range includes no change; otherwise lower is better.
        color = 'off' if interval_contains_zero(row) else 'inverse'
        cards.append((label, value, delta, color, help_text.format(threshold=threshold_text)))
    return cards


def trust_status(passed, total):
    if total <= 0:
        return 'Not available'
    if passed == total:
        return 'Passed'
    return 'Did not pass' if passed == 0 else 'Partly passed'


def saved_baseline_checks(root):
    """Checks passed by each saved baseline-model report; hash-verified against its manifest, else skipped."""
    root = Path(root)
    results = []
    for description, report_path, manifest_path, expected in BASELINE_REPORTS:
        try:
            manifest = json.loads((root / manifest_path).read_text())
            if file_hash(root / report_path) != expected(manifest):
                continue
            acceptance = json.loads((root / report_path).read_text())['acceptance']
        except (OSError, ValueError, KeyError, TypeError):
            continue
        results.append({'description': description, 'acceptance': acceptance, 'total': len(acceptance),
                        'passed': sum(bool(check['passed']) for check in acceptance.values())})
    return results


def fidelity_counts(report):
    """(passed, total) over every replication of the scenario's own in-sample reconstruction checks."""
    checks = [check for replication in report['baseline_validation']['per_replication']
              for check in replication['acceptance'].values()]
    return sum(bool(check['passed']) for check in checks), len(checks)


def render_trust(checks, report=None, numbers='the numbers above'):
    st.markdown('#### How far can we trust the starting point?')
    if not checks:
        st.warning('The saved baseline-model checks are unavailable, so the starting point cannot be rated.')
    else:
        passed, total = sum(c['passed'] for c in checks), sum(c['total'] for c in checks)
        status = trust_status(passed, total)
        counts = ' / '.join(f"{c['passed']} of {c['total']}" for c in checks)
        lines = [f'**{status}: {counts}** checks of how well the baseline model matches later, real declarations.']
        lines += [f"- {c['description']}: {c['passed']} of {c['total']} checks passed." for c in checks]
        if status != 'Passed':
            lines.append(f'Some differences from real declarations remain, so treat {numbers} as rough.')
        (st.success if status == 'Passed' else st.warning)('\n'.join(lines), icon='✅' if status == 'Passed' else '⚠️')
    if report is not None:
        passed, total = fidelity_counts(report)
        st.caption(f'The replay used for this what-if reproduced its own past declarations ({passed} of {total} '
                   'checks across runs). That shows it copies the past faithfully, not that it predicts the future.')


def render_box(engine):
    st.info('**What this is and isn\'t**\n\n'
            '- **It is** a what-if estimate: past declarations are replayed with the approved change applied. '
            + WHAT_IF + '\n'
            '- **It is not** a forecast of future declarations.\n'
            '- **It is not** proof of real savings. Real savings have to be measured after the change.\n'
            '- **It does not** cover throughput, staff workload or utilisation, only how long declarations take.\n'
            '- The likely range only reflects variation between repeated simulation runs.\n'
            '- ' + ui.WAITING_NOTE + '\n'
            '- ' + ui.NO_BOTTLENECK_NOTE + '\n'
            '- ' + ENGINE_NOTES[engine], icon='🧪')


VIEWS = ('Approved AI recommendation scenarios', 'What-if analysis (analyst runs)')


def render_scenarios(root):
    ui.page_header(PAGE_QUESTION, 'Test a human-approved recommendation on past declarations before changing the real '
                                  'process. No AI provider is called on this page.')
    ui.scope_note('all recorded declarations (full event log), replayed by the simulation')
    view = st.radio('Scenario Comparison view', VIEWS, horizontal=True, key='scenario_view')
    if view == VIEWS[1]:
        from smartbpm.ui_whatif import render_whatif
        render_whatif(root)
        return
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

    # 1. Which approved recommendation is being tested.
    names = list(ENGINES)
    default = next(i for i, name in enumerate(names) if by_engine[name])
    engine_name = st.radio('Scenario engine', names, index=default, horizontal=True, key='scenario_engine',
                           format_func=lambda name: f'{name} ({len(by_engine[name])} approved)',
                           help='Repetition: fewer declarations repeat a step. Observed gap: a recorded wait between '
                                'two steps is shorter.')
    engine = ENGINES[engine_name]
    specs = by_engine[engine_name]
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
    deltas = {s['name']: s['relative_change'] for s in spec['scenarios']}
    scenario = st.selectbox('Size of the change (approved scenario)', list(deltas), key='scenario_name',
                            format_func=lambda name: f'{name} ({deltas[name]:+.0%})')
    delta = deltas[scenario]
    phrase = change_phrase(engine, spec, delta)
    with st.container(border=True):
        st.markdown(f"**Testing:** {record['content']['title']}")
        st.markdown(f'**The change:** {change_description(engine, spec, delta)}.')
        reviewer = f" by {record['reviewer']}" if record.get('reviewer') else ''
        st.caption(f'✅ Approved{reviewer} · ' + 'Approved intervention: ' + rid + ' · ' + target)
        if not gap:  # repetition change: repeats can be legitimate under the official process
            ui.resubmission_rule()

    with st.form('scenario_controls'):
        with st.expander('Run settings (analysts)'):
            a,b,c = st.columns(3)
            number = a.number_input('Scenario cases per replication', min_value=100,max_value=5000,value=2000,step=100)
            seed = b.number_input('Scenario random seed', min_value=0,max_value=2**32-21,value=31001,step=1)
            reps = c.number_input('Scenario replications', min_value=2,max_value=20,value=5,step=1)
        run = st.form_submit_button('Run baseline and approved scenario', type='primary')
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
    report = current['report'] if current else None

    # 2-3. Before/after cards and the plain sentence.
    st.markdown('#### Before and after the change')
    ui.evidence_badge('whatif')
    if report is None:
        st.info('Run the what-if above to see results. Nothing is precomputed or hardcoded.')
    else:
        cards = kpi_cards(report)
        for column, (label, value, change, color, help_text) in zip(st.columns(len(cards)), cards):
            column.metric(label, value, change, delta_color=color, help=help_text, border=True)
        mean_row = next(row for row in report['comparison'] if row['metric'] == 'mean_days')
        ui.what_this_means(effect_sentence(phrase, mean_row))

    # 4-5. What this is and isn't; honest trust indicator.
    render_box(engine)
    checks = saved_baseline_checks(root)
    render_trust(checks, report)

    with ui.analyst_section():
        render_analyst(engine, spec, record, target, delta, current, checks)

    # 6. Decision trail (read-only view of report['research_trace']), always last on the page.
    st.divider()
    render_decision_trail(report)


def render_analyst(engine, spec, record, target, delta, current, checks):
    gap = engine == gap_scenario.ENGINE
    st.markdown('### Scenario engine')
    st.write(f"Engine: `{engine}`. Both engines replay recorded histories; they differ only in what the approved "
             'change modifies.')
    st.warning(WARNINGS[engine])
    st.caption('Historical observations calibrate this model. ML predictions and LLM suggestions are separate evidence. '
               'Only explicit human approval authorizes a scenario; no AI provider request is made here.')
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
    st.markdown('### Supporting evidence and human review')
    for evidence in record['evidence_provenance']:
        show_evidence(evidence)
    st.write('Approval notes: '+record['review_notes'])
    if record.get('reviewer'):
        st.write('Reviewed by: '+record['reviewer'])
    for field in ('suggested_change','expected_mechanism','assumptions','risks','uncertainty'):
        st.write(field.replace('_',' ').title()+':')
        st.write(record['content'][field])
    st.markdown('### Saved baseline-model checks')
    for check in checks:
        st.write(f"{check['description']}: {check['passed']} of {check['total']} criteria met.")
        st.dataframe([{'criterion': name, **row} for name, row in check['acceptance'].items()],
                     hide_index=True, width='stretch')
    if not current:
        st.info('Run the paired experiment to calculate results. No scenario results are hardcoded.')
        return
    report = current['report']
    st.success('Retrospective reconstruction and sampling fidelity checks passed. This is not independent predictive validation.')
    st.markdown('### Baseline versus proposed scenario (Monte Carlo and closed form)')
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
    st.caption('The main view shows the Monte Carlo paired means and intervals. Differences are scenario minus baseline. '
               'Intervals use paired replications with common random numbers; they exclude model and intervention '
               'uncertainty. A fraction difference is not a percentage-point count unless multiplied by one hundred.')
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
    st.markdown('### Exports')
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
