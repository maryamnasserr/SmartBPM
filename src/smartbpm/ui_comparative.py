"""Simulation & Comparison landing page: current process vs AI-recommended process (comparative what-if).

PRESENTATION ONLY. Numbers come from `simulation.replay_evaluation` (via `scenario_service`, which applies the
approval gate), from results saved by `simulation.replay_store`, and from `simulation.replay_breakdown` (per-path
views of the same two replayed arms). Nothing here computes KPIs or changes operators.

Flow: 1 choose paths (variants) and cases · 2 current process, replayed as recorded · 3 AI-recommended process
(approved recommendations applied to the same cases) · 4 results (before/after + verdict, per path, weighted
estimate, path changes, example case, scope box) · 5 downloads and checks.

Pure helpers (`format_value`, `format_difference`, `status_text`, `intervention_text`, `reason_text`,
`comparison_frame`, `evaluation_lines`) are testable without a running app.
"""
import json
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm.business_view import activity_label
from smartbpm.dashboard import C
from smartbpm.scenario_service import replay_interventions, replay_units, run_recommended_replay
from smartbpm.simulation import replay_store as store
from smartbpm.simulation.replay_cohort import PRIMARY, SAMPLE_SEED, build_cohort, load_verified_events
from smartbpm.simulation import replay_parameters
from smartbpm.simulation.replay_evaluation import (BOOTSTRAP_REPLICATIONS, BOOTSTRAP_SEED, MATERIALITY_STATUS,
                                                   is_primary_cohort, run_baseline)
from smartbpm.simulation.replay_parameters import (MIN_AFFECTED_CASES, O2_ROBUSTNESS_SEEDS as ROBUSTNESS_SEEDS,
                                                  O2_SELECTION_SEED, SWEEP_O2_SEEDS, SWEEP_REPLICATIONS)
from smartbpm.simulation.replay_selection import (plain_path, select_cases, selected_case_table,
                                                  selection_table, variant_catalogue)
from smartbpm.simulation import replay_breakdown as breakdown
from smartbpm.simulation_interventions import approval_gate
from smartbpm.ui_recommendations import repository_for

PAGE_QUESTION = 'How would the AI-recommended process compare with the current one?'
SOURCE = 'data/processed/domestic_declarations_cleaned.parquet'
CURRENT, IMPROVED = 'Current process', 'AI-recommended process'
COLORS = {CURRENT: '#2a78d6', IMPROVED: '#eb6834'}   # dataviz reference categorical slots 1 and 2
SIZES = ('All cases on these paths', 'Sample up to N cases per path')
VERDICT_BOX = {'recommended': 'success', 'recommended_with_caution': 'warning', 'inconclusive': 'info',
               'not_recommended': 'error'}
VERDICT_ICON = {'recommended': '🟢', 'recommended_with_caution': '🟡', 'inconclusive': '⚪', 'not_recommended': '🔴'}
GATE_STATUS = {None: 'approved', 'pending': 'pending review', 'rejected': 'rejected',
               'legacy_blocked': 'approved without a reviewer name (legacy)', 'mock': 'test (mock) output',
               'unknown_provenance': 'incomplete generation record'}
SCOPE_BOX = (
    '**What this is**\n'
    '- A replay of **real recorded declarations**: first exactly as they happened, then the same declarations with '
    'the approved changes applied. Everything not changed stays as recorded.\n'
    '- A comparison of the two replays on the same cases, with 95% ranges from resampling those cases.\n\n'
    '**What this is not**\n'
    '- Not a forecast of future declarations and not proof that the change would work in practice.\n'
    '- Not a capacity or cost model: the log has no staff capacity, working calendars or costs, so queues, '
    'utilisation and money are not modelled.\n'
    '- The size of each change is the AI proposal approved by a person; it is assumed, not measured.')
STATUS = {'improved': '✅ Improved', 'deteriorated': '⚠️ Deteriorated', 'unchanged': '➖ Unchanged',
          'not_available': '— Not available'}
PRODUCTION_STORE = 'outputs/recommendations/recommendations.sqlite3'
EVAL_STORE = 'outputs/eval/eval_recommendations.sqlite3'
METHOD_NOTE = (
    'Both scenarios replay the **same recorded declarations**. The current process replays them exactly as '
    'recorded. The AI-recommended process applies only the explicit changes listed in section 3 to those same '
    'declarations; everything else stays as recorded. This is a deterministic replay, not a random simulation: '
    'the log has completion timestamps only and no staff capacities, so queues and resources are not modelled.')
LIMITATIONS = (
    'A what-if estimate on past declarations, not a forecast and not proof that the change would work.',
    'It assumes the change could be made and would have the size the AI proposed; neither is established.',
    'Recorded gaps between steps include waiting and working time; the log cannot separate them.',
    'Activity processing time and resource utilisation are not measurable (completion timestamps only, '
    'no capacities); they are not reported.',
    'The 95% range only reflects which declarations happen to be included (case-level bootstrap), not '
    'uncertainty about the change itself.',
    'A selection that over-samples some variants describes those cases only, not the whole log.',
    'No causal effect is claimed: shorter elapsed time does not mean less work.',
)
REASONS = {
    'no_operator': 'This kind of recommendation has no measurable simulation operator.',
    'target_absent': 'The step (or step pair) it targets does not occur in the selected cases. Select variants '
                     'that contain it.',
    'magnitude_out_of_range': 'The proposed size of the change is outside the allowed range '
                              '(gap: −50% to 0%; rework: a share up to 100%).',
    'pool_too_small': ('Only {pool} selected cases would be affected (provisional minimum '
                       f'{MIN_AFFECTED_CASES}), which is too few for a reliable estimate. Select more cases.'),
}
APPROVAL = {
    'pending': 'Needs a human review on AI Recommendations (currently pending).',
    'rejected': 'Rejected by the reviewer, so it is never simulated.',
    'legacy_blocked': 'Old approval without a reviewer name. Re-review it on AI Recommendations.',
    'mock': 'Test (mock) output, so it is never simulated.',
    'unknown_provenance': 'Its generation record is incomplete, so it cannot be trusted for simulation.',
}


# --- pure helpers -------------------------------------------------------------------------------------------------
def step(activity):
    try:
        return activity_label(activity)
    except (KeyError, ValueError):
        return str(activity)


def format_value(value, unit):
    if value is None:
        return '—'
    if unit == 'share':
        return f'{value:.1%}'
    if unit == 'days':
        return f'{value:,.2f} days'
    if unit == 'hours':
        return f'{value:,.1f} hours'
    return f'{value:,.2f}'


def format_difference(row):
    value, unit = row['difference'], row['unit']
    if value is None:
        return '—'
    if unit == 'share':
        return f'{value * 100:+.2f} pp'
    if unit == 'days':
        return f'{value:+,.3f} days ({value * 24:+,.1f} h)'
    if unit == 'hours':
        return f'{value:+,.2f} hours'
    return f'{value:+,.3f}'


def format_interval(row):
    if not row.get('ci95'):
        return 'not bootstrapped'
    low, high = row['ci95']
    scale, suffix = (100, ' pp') if row['unit'] == 'share' else (1, '')
    return f'{low * scale:+,.3f} to {high * scale:+,.3f}{suffix}'


def status_text(row):
    text = STATUS[row['status']]
    if row['interval_excludes_zero'] is False and row['status'] in ('improved', 'deteriorated'):
        text += ' (range includes no change)'
    return text


def comparison_frame(result):
    rows = [{'Metric': r['label'], CURRENT: format_value(r['baseline'], r['unit']),
             IMPROVED: format_value(r['improved'], r['unit']), 'Difference': format_difference(r),
             '% change (relative)': '—' if r['percent_change'] is None else f"{r['percent_change']:+.2f}%",
             '95% range of the difference': format_interval(r), 'Result': status_text(r),
             'Role': r['role'].replace('_', ' ')} for r in result['comparison']]
    rows += [{'Metric': name.replace('_', ' ').capitalize(), CURRENT: 'not measurable', IMPROVED: 'not measurable',
              'Difference': '—', '% change (relative)': '—', '95% range of the difference': '—', 'Result': text,
              'Role': 'not measurable'} for name, text in result['not_measurable'].items()]
    return pd.DataFrame(rows)


def intervention_text(unit):
    """Plain description of the explicit change an executable unit applies."""
    p = unit['params']
    pool = unit.get('pool_cases')
    if unit['operator'] == 'O2':
        return (f'In {p["s"]:.0%} of the {pool:,} selected declarations that record “{step(p["target"])}” more than '
                f'once, every step between its first and last occurrence is removed. Later steps keep their own '
                f'recorded gaps and move earlier by the removed time. Which declarations are changed is fixed by a '
                f'keyed random draw (seed {p["seed"]}), so the same ones are chosen every time.')
    return (f'The recorded elapsed time from “{step(p["source"])}” to the directly following “{step(p["target"])}” '
            f'is {abs(p["r"]):.0%} shorter in the {pool:,} selected declarations that contain this step pair. Later '
            'steps move earlier; routing and all other elapsed times stay as recorded.')


def reason_text(unit):
    reason = unit.get('reason')
    if reason == 'not_approved':
        return APPROVAL.get(unit.get('approval_status'), 'Not approved for simulation.')
    return REASONS.get(reason, 'Cannot be simulated.').format(pool=unit.get('pool_cases', 0))


def unit_rows(items):
    rows = []
    for item in items:
        content = item['record']['content']
        for unit in item['units'] or [{'scenario': None, 'executable': False, 'reason': 'no_operator'}]:
            change = unit.get('relative_change')
            rows.append({'Recommendation': content.get('title', ''), 'ID': item['record']['recommendation_id'],
                         'Type': content.get('intervention_type', ''),
                         'Targets': ' → '.join(step(a) for a in content.get('affected_activities') or []),
                         'Scenario': f"{unit.get('scenario')} ({change:+.0%})" if isinstance(change, (int, float))
                         else str(unit.get('scenario')),
                         'Review': item['record'].get('review_status') or 'pending',
                         'Can be simulated': '✅ yes' if unit['executable'] else '⛔ no',
                         'Simulation change / reason': intervention_text(unit) if unit['executable']
                         else reason_text(unit)})
    return pd.DataFrame(rows)


def approval_tables(items):
    """(approved, not applied) tables of the stored recommendations, with the existing approval gate's status.

    Approved = the gate lets it run (latest review approved, named reviewer, non-MOCK). Everything else is listed in
    the second table with its status and is never applied.
    """
    approved, other = [], []
    for item in items:
        record = item['record']
        metadata = (record.get('generation') or {}).get('metadata') or {}
        title = record['content'].get('title', '')
        rid = record['recommendation_id']
        blocked = approval_gate(record)
        if blocked is None:
            runnable = [u for u in item['units'] if u['executable']]
            approved.append({'Recommendation': title, 'ID': rid,
                             'Prompt version': str(metadata.get('prompt_version') or '—'),
                             'RAG': 'yes' if metadata.get('rag') else 'no', 'Reviewer': record.get('reviewer') or '—',
                             'Review note': record.get('review_notes') or '—',
                             'Can be applied to these cases': 'yes' if runnable else reason_text(
                                 (item['units'] or [{'reason': 'no_operator'}])[0])})
        else:
            other.append({'Recommendation': title, 'ID': rid, 'Status': GATE_STATUS.get(blocked, blocked),
                          'Reviewer': record.get('reviewer') or '—',
                          'Why it is not applied': APPROVAL.get(blocked, 'Not approved for simulation.')})
    return pd.DataFrame(approved), pd.DataFrame(other)


def evaluation_lines(result, items):
    """Plain-language evaluation bullets (section 5)."""
    rows = result['comparison']
    applied = {(i['recommendation_id'], i['scenario']) for i in result['interventions']}
    effect = result['combined_effect']
    lines = {'simulated': [f"{i['title'] or i['recommendation_id']} ({i['scenario']})" for i in result['interventions']],
             'not_simulated': [f"{item['record']['content'].get('title', '')} ({u.get('scenario')}): "
                               + (reason_text(u) if not u['executable'] else 'applicable, but not selected for this run.')
                               for item in items for u in item['units']
                               if (item['record']['recommendation_id'], u.get('scenario')) not in applied],
             'changed': (f"{effect['affected_cases']:,} of {result['cohort']['n_cases']:,} declarations changed; "
                         f"{effect['events_removed']:,} recorded steps removed; "
                         f"{effect['elapsed_days_removed']:,.1f} days of recorded elapsed time removed in total."),
             'affected': affected_text(effect, result['cohort']['n_cases']),
             **{status: [r['label'] + CLARITY[r['interval_excludes_zero']] for r in rows if r['status'] == status]
                for status in ('improved', 'deteriorated')},
             'unchanged': [r['label'] for r in rows if r['status'] == 'unchanged']}
    return lines


def affected_text(effect, n_cases):
    """Effect on the changed declarations only, next to the cohort average."""
    if not effect['affected_cases']:
        return 'No declaration was changed.'
    return (f"The {effect['affected_cases']:,} changed declarations finish on average "
            f"{effect['mean_days_saved_per_affected_case']:,.2f} days earlier (median "
            f"{effect['median_days_saved_per_affected_case']:,.2f} days). Spread over all {n_cases:,} declarations "
            f"this is {-effect['delta_cycle_time_mean_days'] * 24:,.1f} hours on the average completion time; the other "
            f"{n_cases - effect['affected_cases']:,} are unchanged.")


def comparison_config(cohort, interventions, replications, role, store_file):
    """Everything that determines a comparison result, recorded as experiment metadata (and hashed into its key)."""
    return {'labels': [f'{i.title} ({i.scenario})' for i in interventions],
            'recommendation_store': {'role': role, 'file': store_file},
            'applied_recommendations': [{'recommendation_id': i.recommendation_id, 'scenario': i.scenario,
                                         'review_status_at_run': i.provenance.get('review_status'),
                                         'reviewer_at_run': i.provenance.get('reviewer'),
                                         'review_history_sha256': i.provenance.get('review_history_sha256'),
                                         'evidence_scope': i.provenance.get('evidence_scope'),
                                         'operator': i.operator.describe()} for i in interventions],
            'seeds': {'sample': (cohort.manifest.sample or {}).get('seed'), 'bootstrap': BOOTSTRAP_SEED,
                      'o2_selection': sorted({i.operator.seed for i in interventions if hasattr(i.operator, 'seed')}),
                      'o2_robustness': list(ROBUSTNESS_SEEDS)},
            'replications': replications}


def store_role(root, repository):
    """('production' | 'exploratory', file name) for the recommendation store the page reads."""
    path = Path(getattr(repository, 'path', '') or '')
    try:
        production = path.resolve() == (Path(root) / PRODUCTION_STORE).resolve()
    except OSError:
        production = False
    return ('production' if production else 'exploratory'), path.name


CLARITY = {True: ' (clear: the 95% range excludes no change)', False: ' (not clear: the 95% range includes no change)',
           None: ' (single value; no range computed)'}


# --- cached data ----------------------------------------------------------------------------------------------------
@st.cache_resource(show_spinner='Loading and verifying the recorded event log…', max_entries=1)
def _population(root, modified_ns, size):
    events, provenance = load_verified_events(root)
    cohort = build_cohort(PRIMARY, events=events, provenance=provenance)
    return events, cohort, variant_catalogue(cohort)


@st.cache_resource(show_spinner=False, max_entries=8)
def _selection(root, modified_ns, size, variant_ids, per_variant, seed):
    _, cohort, _ = _population(root, modified_ns, size)
    return select_cases(cohort, list(variant_ids), per_variant, seed)


# --- page -------------------------------------------------------------------------------------------------------------
def render_comparative(root):
    root = Path(root)
    ui.page_header(PAGE_QUESTION, 'Replay past declarations as they happened, then replay the same declarations with '
                                  'the human-approved AI recommendations applied. No AI provider is called here.')
    ui.evidence_badge('whatif')
    ui.scope_note('recorded declarations of the hash-verified full event log, selected in section 1')
    st.info(METHOD_NOTE, icon='🧪')
    try:
        info = (root / SOURCE).stat()
        key = (str(root), info.st_mtime_ns, info.st_size)
        events, population, catalogue = _population(*key)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.error(f'The verified event log could not be loaded, so nothing can be simulated: {exc}')
        st.code('python scripts/run_day2.py')
        return
    cohort = render_configuration(key, population, catalogue)
    if cohort is None:
        return
    baseline = render_baseline(root, cohort, events)
    result, items, context = render_recommended(root, cohort, baseline)
    if result is not None:
        tables = render_results(result, cohort, population, catalogue, context)
        render_evaluation(result, items, tables)
        if context is not None:
            render_robustness(root, cohort, events, result, context)
    saved = store.list_experiments(root)
    if saved:
        with st.expander(f'Saved experiments ({len(saved)})'):
            st.caption(f'Stored as JSON/CSV under {store.STORE_DIR}, primary and exploratory experiments in separate '
                       'folders; every run has its own folder and is never overwritten. A run is reloaded '
                       'automatically when the same configuration is chosen again.')
            st.dataframe(pd.DataFrame(saved), hide_index=True, width='stretch')


def _pick(variant_ids):
    st.session_state['cmp_variants'] = list(variant_ids)


def render_configuration(key, population, catalogue):
    st.header('1. Choose process paths')
    st.write(f'The recorded log has **{population.manifest.n_cases:,} declarations** following '
             f'**{len(catalogue):,} different paths** (exact step sequences, ranked by how often they occur). Choose '
             'the paths to simulate, then which of their cases. Each case keeps its own recorded path.')
    st.dataframe(breakdown.path_table(catalogue), hide_index=True, width='stretch', height=300,
                 column_config={'Share of all cases (%)': st.column_config.NumberColumn(format='%.2f%%'),
                                'Mean days': st.column_config.NumberColumn(format='%.2f'),
                                'Median days': st.column_config.NumberColumn(format='%.2f')})
    options = list(catalogue.variant_id)
    picks = breakdown.quick_picks(catalogue)
    st.markdown('**Quick pick**')
    for column, (i, (label, ids)) in zip(st.columns(len(picks)), enumerate(picks.items())):
        column.button(f'{label} ({len(ids)})', key=f'cmp_pick_{i}', on_click=_pick, args=(ids,),
                      disabled=not ids, width='stretch')
    if 'cmp_variants' not in st.session_state:
        st.session_state['cmp_variants'] = options          # default: every path (the protocol primary cohort)
    counts = dict(zip(catalogue.variant_id, catalogue.case_count))
    sequences = dict(zip(catalogue.variant_id, catalogue.sequence))
    variants = tuple(st.multiselect(
        'Paths to simulate (add or remove paths by hand)', options, key='cmp_variants',
        format_func=lambda v: f'{v} · {counts[v]:,} cases · {plain_path(sequences[v], 6)}'))
    size = st.radio('Which cases on these paths?', SIZES, key='cmp_size', horizontal=True)
    per_variant, seed = None, SAMPLE_SEED
    if size == SIZES[1]:
        a, b = st.columns(2)
        per_variant = int(a.number_input('N: at most this many cases per path', min_value=1, max_value=10_000,
                                         value=100, step=10, key='cmp_per_variant'))
        seed = int(b.number_input('Sampling seed', min_value=0, max_value=2**32 - 1, value=SAMPLE_SEED,
                                  step=1, key='cmp_seed',
                                  help='The same seed always selects the same declarations.'))
    if not variants:
        st.warning('Select at least one path.')
        return None
    try:
        cohort = _selection(*key, tuple(sorted(variants)), per_variant, seed)
    except ValueError as exc:
        st.error(f'Invalid selection: {exc}')
        return None
    sample = cohort.manifest.sample
    cover = breakdown.coverage(cohort, population)
    ui.kpi_row([('Paths selected', f"{cover['paths']:,} of {len(catalogue):,}", None),
                ('Cases selected', f"{cover['cases']:,}", 'Distinct recorded cases, replayed in both scenarios.'),
                (f"Share of all {cover['population_cases']:,} cases", f"{cover['share_of_all_cases']:.1%}", None)])
    sampled = breakdown.is_sample(cohort)
    st.caption(f"Selection: {sample['method']}"
               + (f"; sampling seed **{sample['seed']}** (at most {per_variant:,} cases per path)" if sampled else '')
               + f". {sample['representativeness']} Case-id fingerprint {cohort.manifest.case_ids_sha256[:12]}….")
    with st.expander('Selected variants and declarations'):
        st.dataframe(selection_table(cohort), hide_index=True, width='stretch')
        cases = selected_case_table(cohort)
        st.dataframe(cases, hide_index=True, width='stretch', height=240)
        st.download_button('Download selected case ids (CSV)', cases.to_csv(index=False).encode(),
                           file_name='smartbpm_selected_cases.csv', mime='text/csv')
    return cohort


def _state_key(cohort):
    return 'cmp_baseline_' + cohort.manifest.case_ids_sha256


def render_baseline(root, cohort, events):
    st.header('2. Current process (replayed as recorded)')
    st.write('Every selected declaration is replayed with its recorded steps, order and timestamps. Durations come '
             'from the recorded completion timestamps; nothing is sampled or invented. This is the reference for '
             'judging the AI-recommended process.')
    state = _state_key(cohort)
    run = st.button('Run current-process simulation', type='primary', key='cmp_run_baseline')
    if run:
        try:
            with st.spinner('Replaying the recorded declarations and checking the replay…'):
                result = run_baseline(cohort, events)
                store.save_baseline(root, cohort, result)
            st.session_state[state] = store.jsonable(result)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            st.error(f'The baseline was not produced: {exc}')
            return None
    result = st.session_state.get(state)
    if result is None:
        saved = store.load_baseline(root, cohort)
        if saved:
            st.session_state[state] = result = saved
    if result is None:
        st.info('Run the current-process simulation to see its results. Nothing is precomputed.')
        return None
    if result.get('saved_at') and not run:
        st.caption(f"Loaded the saved result from {result['saved_at']} (same selection, not recomputed).")
    k = result['kpis']
    ui.kpi_row([('Mean duration', f"{k['cycle_time_mean_days']:.2f} days",
                 'First to last recorded step, including waiting.'),
                ('Median duration', f"{k['cycle_time_median_days']:.2f} days", None),
                ('90th percentile', f"{k['cycle_time_p90_days']:.2f} days", '9 in 10 cases finish within this time.'),
                (f"Share > {k['long_running_threshold_days']:.1f} days", f"{k['share_long_running']:.1%}",
                 f"Cases longer than {k['long_running_threshold_days']:.2f} days (long-running)."),
                ('Rework rate', f"{k['rework_rate']:.1%}", 'Cases that repeat at least one step.')])
    checks = pd.DataFrame(result['checks'])
    passed = checks.passed.eq(True).sum()
    (st.success if passed == checks.passed.notna().sum() else st.error)(
        f'Baseline validation: {passed} of {checks.passed.notna().sum()} checks passed.')
    with st.expander('Baseline validation checks and the historical parameters used'):
        st.dataframe(checks, hide_index=True, width='stretch')
        params = result['parameters']
        st.markdown('**Data quality of the selected cases**')
        st.json(params['data_quality'], expanded=False)
        st.markdown('**Recorded elapsed time between consecutive steps (historical measurement)**')
        relations = pd.DataFrame(params['relations'])
        if not relations.empty:
            relations['source'] = relations.source.map(step)
            relations['target'] = relations.target.map(step)
        st.dataframe(relations, hide_index=True, width='stretch', height=260)
        for name, text in params['definitions'].items():
            st.caption(f"{name.replace('_', ' ').capitalize()}: {text}")
    return result


def render_recommended(root, cohort, baseline):
    st.header('3. AI-recommended process')
    st.write('The same selected cases are replayed again with the human-approved AI recommendations applied. Only '
             'recommendations that passed the approval gate (latest review approved, reviewer named, real model '
             'output) and can be turned into an explicit change to these cases are applied.')
    try:
        repository = repository_for(root)
        items = replay_units(repository, cohort)
    except (ValueError, OSError, sqlite3.Error) as exc:
        st.error(f'Recommendation storage is unavailable: {exc}')
        return None, [], None
    role, store_file = store_role(root, repository)
    if role == 'production':
        st.caption(f'Recommendation store: {store_file} (production; the store the AI Recommendations page uses).')
    else:
        st.warning(f'**Exploratory recommendation store: {store_file}.** This is not the production store '
                   f'({PRODUCTION_STORE}). Every result on this page is labelled exploratory and is never the primary '
                   'result.', icon='🧭')
    if not items:
        st.info('No recommendations are stored yet. Generate and review one on AI Recommendations first.')
        return None, [], None
    approved, other = approval_tables(items)
    st.markdown(f'#### Approved recommendations ({len(approved)})')
    if approved.empty:
        st.caption('No recommendation in this store has passed the approval gate.')
    else:
        st.dataframe(approved, hide_index=True, width='stretch')
    st.markdown(f'#### Not applied: not approved ({len(other)})')
    if other.empty:
        st.caption('None.')
    else:
        st.dataframe(other, hide_index=True, width='stretch')
    with st.expander('Every proposed scenario and whether it can be simulated'):
        st.dataframe(unit_rows(items), hide_index=True, width='stretch')
    applicable = {}
    for item in items:
        units = [u for u in item['units'] if u['executable']]
        if units:
            applicable[item['record']['recommendation_id']] = (item['record'], units)
    if not applicable:
        st.info('No recommendation can be simulated for this selection: none is both approved and applicable. '
                'Review one on AI Recommendations, or select variants that contain its target.')
        return None, items, None
    st.markdown('#### Choose which approved recommendations to apply')
    selections = {}
    for rid, (record, units) in applicable.items():
        with st.container(border=True):
            use = st.checkbox(f"Apply: {record['content'].get('title', rid)}", value=True, key='cmp_use_' + rid)
            names = [u['scenario'] for u in units]
            name = names[0] if len(names) == 1 else st.selectbox(
                'Size of the change', names, key='cmp_scenario_' + rid)
            unit = next(u for u in units if u['scenario'] == name)
            st.markdown(f"**Change ({name}, {unit['relative_change']:+.0%}):** {intervention_text(unit)}")
            reviewer = f" by {record['reviewer']}" if record.get('reviewer') else ''
            st.caption(f"✅ Approved{reviewer} · {rid} · operator {unit['operator']} · AI suggestion: "
                       f"{record['content'].get('suggested_change', '')}")
            if unit['operator'] == 'O2':
                ui.resubmission_rule()
            if use:
                selections[rid] = name
    with st.expander('Run settings (analysts)'):
        replications = int(st.number_input('Bootstrap replications for the 95% ranges', min_value=200,
                                           max_value=5000, value=BOOTSTRAP_REPLICATIONS, step=100,
                                           key='cmp_replications'))
        st.caption(f'Bootstrap seed {BOOTSTRAP_SEED} (fixed). The same resampled declarations are used in both '
                   'scenarios. Rework-removal changes are also re-run with 9 other selection seeds to show how much '
                   'the result depends on which declarations are changed.')
    if not selections:
        st.info('Select at least one change to apply.')
        return None, items, None
    try:
        interventions = replay_interventions(repository, cohort, selections)
    except ValueError as exc:
        st.error(str(exc))
        return None, items, None
    category = 'primary' if role == 'production' and is_primary_cohort(cohort) else 'exploratory'
    config = comparison_config(cohort, interventions, replications, role, store_file)
    key = store.experiment_key('comparison', config)
    context = {'interventions': interventions, 'role': role, 'store_file': store_file,
               'records': [item['record'] for item in items], 'key': key, 'repository': repository,
               'selections': dict(selections), 'replications': replications}
    st.caption(f"This run is stored as a **{category}** experiment"
               + ('' if category == 'primary' else ' (not all recorded cases, or not the production store)') + '.')
    run = st.button('Run AI-recommended process simulation', type='primary', key='cmp_run_improved',
                    disabled=baseline is None,
                    help='Run the current-process simulation first.' if baseline is None else None)
    if baseline is None:
        st.caption('Run the current-process simulation (section 2) first.')
        return None, items, None
    if run:
        try:
            with st.spinner('Applying the approved changes to the same declarations and comparing…'):
                result = run_recommended_replay(repository, cohort, selections, replications=replications)
                result.update(recommendation_store={'role': role, 'file': store_file}, category=category)
                saved = store.save_experiment(root, category, 'comparison', key, cohort, config, result)
            st.session_state['cmp_result'] = {'key': key, 'result': store.jsonable(result), 'context': context}
            st.caption(f"Saved as {saved['experiment_id']}.")
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
            st.error(f'The AI-recommended simulation was not produced: {exc}')
            return None, items, None
    current = st.session_state.get('cmp_result')
    if current and current['key'] == key:
        return current['result'], items, context
    saved = store.load_experiment(root, category, 'comparison', key)
    if saved:
        st.caption(f"Loaded the saved result {saved['config']['experiment_id']} from {saved['config']['saved_at']} "
                   '(identical selection, changes, approval state and settings; not recomputed).')
        st.session_state['cmp_result'] = {'key': key, 'result': saved['result']}
        return saved['result'], items, context
    st.info('Run the AI-recommended process simulation to compare. Nothing is precomputed.')
    return None, items, None


def _bars(rows, keys, title, chart_key, percent=False):
    picked = [r for r in rows if r['metric'] in keys]
    fig = go.Figure()
    for arm, field in ((CURRENT, 'baseline'), (IMPROVED, 'improved')):
        fig.add_bar(name=arm, x=[r['label'] for r in picked], y=[r[field] for r in picked],
                    marker_color=COLORS[arm], marker_line_width=0,
                    hovertemplate='%{x}<br>' + arm + ': %{y' + (':.1%' if percent else ':.2f') + '}<extra></extra>')
    fig.update_layout(title=title, barmode='group', bargap=.35, bargroupgap=.08, legend_orientation='h',
                      yaxis_tickformat='.0%' if percent else None, height=360)
    st.plotly_chart(fig, width='stretch', key=chart_key)


def _arms(cohort, context):
    """Both replayed arms for the per-path views, recomputed with the engine (deterministic, cached per run)."""
    cached = st.session_state.get('cmp_arms')
    key = (context or {}).get('key')
    if cached and cached['key'] == key and cached['cohort'] == cohort.manifest.case_ids_sha256:
        return cached['baseline'], cached['improved']
    baseline, improved = breakdown.arm_traces(cohort, context['interventions'])
    st.session_state['cmp_arms'] = {'key': key, 'cohort': cohort.manifest.case_ids_sha256,
                                    'baseline': baseline, 'improved': improved}
    return baseline, improved


def full_log_key(population, context, seed):
    """Identity of a full-log result: all-case fingerprint, store, applied recommendations (with their review-history
    hash and operator), replications and seed. A new review or a different recommendation set gives a new key."""
    import hashlib
    payload = {'cases': population.manifest.case_ids_sha256, 'store': context.get('store_file'),
               'applied': [[i.recommendation_id, i.scenario, i.provenance.get('review_history_sha256'),
                            i.operator.describe()] for i in context['interventions']],
               'replications': context['replications'], 'seed': seed}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode('utf-8')).hexdigest()


@st.cache_resource(show_spinner='Computing the verdict on all recorded declarations (once per recommendation set)…',
                   max_entries=16)
def _full_log_result(key, _repository, _population, _catalogue, selections, replications, seed):
    """Cached by `key` (see `full_log_key`); the underscored arguments are not hashed."""
    return store.jsonable(breakdown.full_log_comparison(_repository, _population, _catalogue, dict(selections),
                                                        replications=replications, seed=seed))


def full_log_verdict(population, catalogue, context, seed):
    """Four-label verdict of the same recommendations on all recorded cases (cached), or raises ValueError."""
    key = full_log_key(population, context, seed)
    result = _full_log_result(key, context['repository'], population, catalogue,
                              tuple(sorted(context['selections'].items())), context['replications'], seed)
    return breakdown.recommendation_verdict(result['comparison']), result


def verdict_text(verdict):
    t = verdict['thresholds']
    return (f"{VERDICT_ICON[verdict['code']]} **{verdict['label']}.** {verdict['reason']}\n\n"
            f"Rules: material = mean duration at least {t['cycle_time_mean_days']} days shorter or the share "
            f"> {breakdown.LONG_RUNNING_THRESHOLD_DAYS:.1f} days at least {t['share_long_running'] * 100:.0f} percentage "
            'point lower, with the whole 95% range below zero; guardrails (90th percentile duration, rework rate) must '
            f'not worsen, otherwise "Recommended with caution". Thresholds: {MATERIALITY_STATUS}.')


def render_results(result, cohort, population, catalogue, context):
    st.header('4. Results')
    sampled = breakdown.is_sample(cohort)
    if (result.get('recommendation_store') or {}).get('role') == 'exploratory':
        st.warning('Exploratory result: the applied recommendations come from a non-production store '
                   f"({result['recommendation_store']['file']}).", icon='🧭')
    rows = result['comparison']
    by = {r['metric']: r for r in rows}

    st.subheader('a. Before vs after for the selected cases')
    st.caption(f"Same {result['cohort']['n_cases']:,} declarations in both scenarios. Difference = AI-recommended − "
               'current. The 95% range comes from a paired case-level bootstrap '
               f"({result['bootstrap']['replications']:,} replications, the same resampled declarations in both "
               'scenarios): it reflects which declarations are included, not uncertainty about the change itself.')
    cards = [('cycle_time_mean_days', 'Mean duration'), ('cycle_time_median_days', 'Median duration'),
             ('cycle_time_p90_days', '90th percentile'), ('share_long_running', 'Share > 11.1 days'),
             ('rework_rate', 'Rework rate')]
    for column, (metric, label) in zip(st.columns(len(cards)), cards):
        r = by[metric]
        column.metric(label, f"{format_value(r['improved'], r['unit'])}", format_difference(r),
                      delta_color='inverse' if r['interval_excludes_zero'] else 'off', border=True,
                      help=f"Current {format_value(r['baseline'], r['unit'])}; 95% range of the difference "
                           f"{format_interval(r)}. {status_text(r)}")
    kpis = breakdown.kpi_table(rows)
    st.dataframe(kpis, hide_index=True, width='stretch',
                 column_config={c: st.column_config.NumberColumn(format='%.3f') for c in kpis.columns[2:]})
    verdict = breakdown.recommendation_verdict(rows)
    full_verdict = None
    if is_primary_cohort(cohort):
        getattr(st, VERDICT_BOX[verdict['code']])(verdict_text(verdict))
    else:
        getattr(st, VERDICT_BOX[verdict['code']])(
            f"**Verdict on the selected {cohort.manifest.n_cases:,} declarations:** " + verdict_text(verdict))
        try:
            full_verdict, _ = full_log_verdict(population, catalogue, context, result['bootstrap']['seed'])
        except (ValueError, KeyError, TypeError) as exc:
            st.error(f'The verdict on all declarations could not be computed: {exc}')
        if full_verdict:
            st.markdown(f"{VERDICT_ICON[full_verdict['code']]} **Verdict on all "
                        f"{population.manifest.n_cases:,} declarations: {full_verdict['label']}** — "
                        f"{full_verdict['reason']}")
        st.caption(breakdown.FULL_LOG_NOTE)
    ui.what_this_means(affected_text(result['combined_effect'], result['cohort']['n_cases']))

    st.subheader('b. Improvement per path')
    paths = breakdown.per_path(result['per_variant'], catalogue)
    st.dataframe(paths, hide_index=True, width='stretch',
                 column_config={c: st.column_config.NumberColumn(format='%.2f')
                                for c in ('Mean before (days)', 'Mean after (days)', 'Δ days', 'Δ %',
                                          'Saved per changed case (days)')})
    st.caption(f'Paths with fewer than {breakdown.RARE_VARIANT_MIN_CASES} recorded cases in the whole log are pooled '
               f'as “{breakdown.RARE_LABEL}”. Δ = after − before; negative is faster. Paths not touched by the changes '
               'are identical in both scenarios (Δ = 0).')

    st.subheader('c. Overall estimate, weighted by real path shares')
    w = breakdown.weighted_estimate(result['per_variant'], catalogue, population.manifest.n_cases)
    ui.kpi_row([('Weighted mean before', f"{w['weighted_before_days']:.2f} days", None),
                ('Weighted mean after', f"{w['weighted_after_days']:.2f} days", None),
                ('Weighted change', f"{w['weighted_delta_days']:+.2f} days"
                 + ('' if w['weighted_delta_percent'] is None else f" ({w['weighted_delta_percent']:+.1f}%)"),
                 'After − before, per case on the selected paths, weighted by real path shares.'),
                ('Change on the whole log', f"{w['whole_log_delta_days']:+.3f} days",
                 'If only the selected paths changed and every other path stayed as recorded.')])
    st.markdown(f"Each selected path is weighted by its real share of all {w['population_cases']:,} recorded cases; "
                f"together the {w['paths']} selected paths cover **{w['share_of_log']:.1%}** of the log "
                f"({w['cases_on_selected_paths']:,} cases).")
    if sampled:
        st.warning(f"**This selection is a sample** ({w['selected_cases']:,} of {w['cases_on_selected_paths']:,} cases "
                   f"on these paths, seed {(cohort.manifest.sample or {}).get('seed')}). The weighting corrects for "
                   'the unequal sampling between paths; the unweighted mean change of the sampled cases is '
                   f"{w['unweighted_delta_days']:+.3f} days.", icon='⚖️')
    else:
        st.caption('Every case of each selected path is included, so the weighted and the unweighted estimates are '
                   f"the same ({w['unweighted_delta_days']:+.3f} days).")

    baseline, improved = _arms(cohort, context)
    st.subheader('d. Path changes')
    changes = breakdown.path_changes(baseline, improved, catalogue)
    if changes.empty:
        st.caption('No case changed its path (for example, a waiting-time change keeps every step).')
    else:
        st.dataframe(changes, hide_index=True, width='stretch')
        st.caption(f"{int(changes.Cases.sum()):,} cases follow a different path after the change (for example, a "
                   'rework loop removed).')

    st.subheader('e. Example case per path')
    chosen = sorted(set(baseline.variant_id))
    changed_ids = [v for v in paths['Path ID'] if v in chosen and
                   int(paths.loc[paths['Path ID'].eq(v), 'Cases changed'].iloc[0]) > 0]
    default = (changed_ids or chosen)[0]
    sequences = dict(zip(catalogue.variant_id, catalogue.sequence))
    variant = st.selectbox('Path', chosen, index=chosen.index(default), key='cmp_example_path',
                           format_func=lambda v: f'{v} · {plain_path(sequences[v], 6)}')
    example = breakdown.example_case(baseline, improved, variant, label=step)
    st.markdown(f"Case closest to this path's median duration ({example['median_days']:.1f} days): "
                f"**{example['case_id']}**.")
    st.dataframe(example['steps'], hide_index=True, width='stretch')
    ui.what_this_means(example['sentence'])

    st.subheader('f. What this is – and what it is not')
    st.info(SCOPE_BOX, icon='ℹ️')
    with st.expander('Charts and the full metric table'):
        with st.container(border=True):
            st.markdown(READING_GUIDE)
        st.dataframe(comparison_frame(result), hide_index=True, width='stretch')
        left, right = st.columns(2)
        with left:
            _bars(rows, ('cycle_time_mean_days', 'cycle_time_median_days', 'cycle_time_p90_days'),
                  'Completion time (days)', 'cmp_chart_days')
        with right:
            _bars(rows, ('share_long_running', 'rework_rate', 'completed_within_14d'), 'Shares of declarations',
                  'cmp_chart_shares', percent=True)
        fig = go.Figure()
        for arm, field in ((CURRENT, 'baseline'), (IMPROVED, 'improved')):
            values = sorted(result['cycle_days'][field])
            n = len(values)
            fig.add_scatter(x=values, y=[(i + 1) / n for i in range(n)], mode='lines', line_shape='hv',
                            line={'width': 2, 'color': COLORS[arm]}, name=arm,
                            hovertemplate=arm + '<br>%{y:.1%} finish within %{x:.2f} days<extra></extra>')
        fig.update_layout(title='Share of declarations finished within a given time', legend_orientation='h',
                          xaxis_title='Completion time (days)', yaxis_title='Share of declarations',
                          yaxis_tickformat='.0%', hovermode='x unified', height=380)
        st.plotly_chart(fig, width='stretch', key='cmp_chart_ecdf')
    kpis = kpis.assign(Verdict=verdict['label'],
                       **{'Verdict on all declarations': (full_verdict or verdict)['label']})
    return {'paths': paths, 'kpis': kpis, 'verdict': verdict, 'full_verdict': full_verdict, 'weighted': w}


def _bullets(items, empty):
    return '\n'.join(f'- {x}' for x in items) if items else f'- {empty}'


def render_evaluation(result, items, tables):
    st.header('5. Downloads and checks')
    a, b = st.columns(2)
    a.download_button('Download per-path table (CSV)', tables['paths'].to_csv(index=False).encode(),
                      file_name='smartbpm_per_path.csv', mime='text/csv', key='cmp_dl_paths', width='stretch')
    b.download_button('Download before/after KPIs (CSV)', tables['kpis'].to_csv(index=False).encode(),
                      file_name='smartbpm_before_after_kpis.csv', mime='text/csv', key='cmp_dl_kpis',
                      width='stretch')
    lines = evaluation_lines(result, items)
    verdict = result.get('verdict') or {}
    with st.expander('Detailed evaluation: what was simulated and what changed'):
        st.markdown('**Recommendations simulated**\n' + _bullets(lines['simulated'], 'none'))
        st.markdown('**Recommendations not simulated**\n' + _bullets(lines['not_simulated'], 'none'))
        st.markdown('**What changed between the scenarios**\n- ' + lines['changed'] + '\n- ' + lines['affected'])
        for item in result['isolated_effects']:
            st.caption(f"{item['title'] or item['recommendation_id']} ({item['scenario']}) alone: "
                       f"{item['affected_cases']:,} declarations changed, "
                       f"{item.get('mean_days_saved_per_affected_case', 0):,.2f} days earlier per changed declaration, "
                       f"average completion time {item['delta_cycle_time_mean_days'] * 24:+.1f} hours, long-running "
                       f"share {item['delta_share_long_running'] * 100:+.2f} pp.")
        st.markdown('**Metrics that improved**\n' + _bullets(lines['improved'], 'none'))
        st.markdown('**Metrics that deteriorated**\n' + _bullets(lines['deteriorated'], 'none'))
        st.markdown('**Metrics unchanged**\n' + _bullets(lines['unchanged'], 'none'))
    if verdict:
        st.caption(f"Protocol verdict (§9, also checks activities per case): {verdict['label']}. {verdict['reason']} "
                   f"Cohort: {verdict.get('cohort_scope', 'not recorded')}."
                   + (' Recommendation store: exploratory.' if (result.get('recommendation_store') or {}).get('role')
                      == 'exploratory' else ''))
    robust = result.get('seed_robustness')
    if robust:
        st.caption(f"Selection robustness: with {len(robust['seeds'])} other selection seeds the change in average "
                   f"completion time ranges from {robust['delta_mean_min'] * 24:+.1f} to "
                   f"{robust['delta_mean_max'] * 24:+.1f} hours.")
    checks = pd.DataFrame(result['checks'])
    passed = int(checks.passed.eq(True).sum())
    (st.success if passed == len(checks) else st.error)(f'Comparison validation: {passed} of {len(checks)} checks passed.')
    with st.expander('Validation checks'):
        st.dataframe(checks, hide_index=True, width='stretch')
    st.info('**Assumptions and limitations**\n' + _bullets(LIMITATIONS, ''), icon='ℹ️')
    params = result.get('provisional_parameters') or replay_parameters.metadata()
    with st.expander('Provisional parameters used (pending supervisor confirmation)'):
        st.dataframe(pd.DataFrame(params['parameters']).astype({'value': str}), hide_index=True, width='stretch')
        st.caption(f"Protocol {params['protocol_version']}. Defined once in simulation/replay_parameters.py and "
                   'saved with every result.')
    st.download_button('Export comparison table (CSV)', comparison_frame(result).to_csv(index=False).encode(),
                       file_name='smartbpm_current_vs_ai_comparison.csv', mime='text/csv')
    st.download_button('Export full comparison result (JSON)',
                       json.dumps(store.jsonable(result), indent=2, ensure_ascii=False).encode(),
                       file_name='smartbpm_current_vs_ai_comparison.json', mime='application/json')


# --- robustness & sensitivity (exploratory; stored separately from the primary result) ---------------------------------
READING_GUIDE = (
    '**Three different questions, answered separately**\n'
    '- **Statistical uncertainty** (95% range, section 4): how much the result could move if a different set of '
    'past declarations had been included. It is not simulation randomness (the replay is deterministic).\n'
    '- **Sensitivity** (below): how the result changes if the change were smaller or larger than the AI proposed, '
    'or if other declarations were chosen for it.\n'
    '- **Practical materiality** (verdict, section 5): whether a clear improvement is big enough to matter, judged '
    'against the provisional thresholds.')


def sweep_frame(sweep):
    return pd.DataFrame([{'Setting': f"{r['magnitude']:+.0%}" if sweep['operator'] == 'O1' else f"{r['magnitude']:.0%}",
                          'Seed': r['seed'] if r['seed'] is not None else '—',
                          'Recommended setting': '⭐' if r['recommended'] else '',
                          'Changed declarations': r['affected_cases'],
                          'Average completion time (hours)': r['delta_mean_days'] * 24,
                          'Per changed declaration (days earlier)': r['mean_days_saved_per_affected_case'],
                          'Long-running share (pp)': r['delta_share_long_running'] * 100,
                          'Provisional verdict': r['verdict']} for r in sweep['rows']])


def ranking_frame(ranking):
    return pd.DataFrame([{'Rank': r['rank'], 'Lever': r['lever'], 'Evidence status': r['evidence_status'],
                          'Recommendations': ', '.join(r['recommendation_ids']),
                          'Changed declarations': r['affected_cases'],
                          'Average completion time reduction (hours)': r['reduction_hours'],
                          'Relative reduction (%)': r['relative_reduction_percent'],
                          'Per changed declaration (days earlier)': r['mean_days_saved_per_affected_case'],
                          'Provisional verdict': r['verdict'],
                          'Stability across the sweep': r['stability'] or 'not run'} for r in ranking['rows']])


def lever_arms_frame(comparison):
    return pd.DataFrame([{'Scenario': name, 'Levers': '; '.join(arm['levers']),
                          'Changed declarations': arm['affected_cases'],
                          'Average completion time (hours)': arm['delta_mean_days'] * 24,
                          'Per changed declaration (days earlier)': arm['mean_days_saved_per_affected_case'],
                          'Provisional verdict': arm['verdict']} for name, arm in comparison['arms'].items()])


def robustness_seeds(count):
    """The verdict seed first, then the robustness seeds 52002, 52003, … (`count` in total)."""
    return (O2_SELECTION_SEED,) + tuple(ROBUSTNESS_SEEDS[:count - 1])


ROBUSTNESS_PARTS = ('sensitivity', 'lever_comparison', 'lever_ranking', 'later_period')


def render_robustness(root, cohort, events, result, context):
    from smartbpm.scenario_service import candidate_levers, read_only_records
    from smartbpm.simulation import replay_experiments as experiments
    with st.expander('Robustness & sensitivity (exploratory — never the primary result)'):
        st.markdown(READING_GUIDE)
        eval_store = Path(root) / EVAL_STORE
        stores = [(context['store_file'], context['role'], context['records'])]
        usable = eval_store.is_file() and context['role'] == 'production'
        include = st.checkbox(f'Include pending recommendations of the evaluation store ({EVAL_STORE}) as '
                              'exploratory levers', value=usable, key='cmp_rb_eval', disabled=not usable)
        if include and usable:
            stores.append((eval_store.name, 'exploratory', read_only_records(eval_store)))
        scenarios = {i.recommendation_id: i.scenario for i in context['interventions']}
        levers, excluded = candidate_levers(stores, cohort, scenarios)
        o1_options = [lever.name for lever in levers if lever.name.startswith('O1')]
        a, b = st.columns(2)
        seeds_n = int(a.number_input('O2 case-draw seeds in the sweep', 1, 10, len(SWEEP_O2_SEEDS), key='cmp_rb_seeds',
                                     help='52001 is the verdict seed; further seeds are 52002, 52003, …'))
        replications = int(b.number_input('Bootstrap replications per setting', 100, 1000, SWEEP_REPLICATIONS, 100,
                                          key='cmp_rb_reps'))
        o1_names = st.multiselect('O1 levers combined with the applied change', o1_options, default=o1_options,
                                  key='cmp_rb_o1', help='Pending recommendations: exploratory only.')
        seeds = robustness_seeds(seeds_n)
        payload = {'cohort': cohort.manifest.case_ids_sha256, 'sample': cohort.manifest.sample,
                   'applied': [i.describe() for i in context['interventions']],
                   'levers': [{'name': lever.name, 'status': lever.evidence_status,
                               'ids': list(lever.recommendation_ids)} for lever in levers],
                   'o1': sorted(o1_names), 'seeds': list(seeds), 'replications': replications}
        key = store.experiment_key('sensitivity', payload)
        if st.button('Run robustness & sensitivity analysis', key='cmp_rb_run'):
            try:
                with st.spinner('Replaying the same declarations under every setting (about a minute)…'):
                    window = (str(events[C.timestamp].min().date()), str(events[C.timestamp].max().date()))
                    suite = experiments.robustness_suite(cohort, context['interventions'], levers, o1_names, window,
                                                         o2_seeds=seeds, replications=replications)
                    results = {'sensitivity': {'sweeps': suite['sensitivity']},
                               'lever_comparison': suite['lever_comparison'],
                               'lever_ranking': {'primary': suite['ranking_primary'], 'all': suite['ranking_all']},
                               'later_period': suite['later_period']}
                    config = {'labels': [lever.name for lever in levers], 'payload': payload, 'excluded': excluded,
                              'primary_experiment': result.get('experiment_id')}
                    for kind in ROBUSTNESS_PARTS:
                        store.save_experiment(root, 'exploratory', kind, key, cohort, config,
                                              {'exploratory': True, **results[kind]})
                st.session_state['cmp_robustness'] = {'key': key, **store.jsonable(results)}
            except (ValueError, OSError, KeyError, TypeError) as exc:
                st.error(f'The robustness analysis was not produced: {exc}')
                return
        current = st.session_state.get('cmp_robustness')
        if not current or current['key'] != key:
            loaded = {kind: store.load_experiment(root, 'exploratory', kind, key) for kind in ROBUSTNESS_PARTS}
            if not all(loaded.values()):
                st.info('Run the robustness & sensitivity analysis to see these results. Nothing is precomputed.')
                if excluded:
                    st.caption('Not used as levers: ' + '; '.join(f"{e['recommendation_id']} ({e['reason']})"
                                                                  for e in excluded))
                return
            st.caption(f"Loaded the saved analysis from {loaded['sensitivity']['config']['saved_at']} "
                       '(not recomputed).')
            current = {'key': key, **{kind: loaded[kind]['result'] for kind in ROBUSTNESS_PARTS}}
            st.session_state['cmp_robustness'] = current
        render_robustness_results(current, excluded)


def render_robustness_results(current, excluded):
    st.markdown('#### A. Sensitivity of the applied change')
    for sweep in current['sensitivity']['sweeps']:
        st.markdown(f"**{sweep['intervention']['title'] or sweep['intervention']['recommendation_id']}** — axis: "
                    f"{sweep['axis']}.")
        (st.success if sweep['stability']['stable'] else st.warning)(sweep['stability']['statement'])
        frame = sweep_frame(sweep)
        st.dataframe(frame, hide_index=True, width='stretch',
                     column_config={c: st.column_config.NumberColumn(format='%.2f') for c in frame.columns
                                    if c.endswith(('(hours)', '(days earlier)', '(pp)'))})
        fig = go.Figure()
        for seed, rows in frame.groupby('Seed', sort=True):
            fig.add_scatter(x=rows['Setting'], y=rows['Average completion time (hours)'], mode='lines+markers',
                            name=f'seed {seed}', marker={'size': 8}, line={'width': 2},
                            hovertemplate='%{x}: %{y:.2f} hours<extra>seed ' + str(seed) + '</extra>')
        fig.update_layout(title='Change in average completion time by setting (hours; below 0 = faster)',
                          xaxis_title=sweep['axis'], yaxis_title='hours', legend_orientation='h', height=340)
        st.plotly_chart(fig, width='stretch', key='cmp_rb_sweep_' + sweep['intervention']['recommendation_id'])
    st.markdown('#### B. O2 only, O1 only and combined')
    comparison = current['lever_comparison']
    if not comparison.get('available'):
        st.info(comparison['reason'])
    else:
        if comparison['exploratory']:
            st.warning('Exploratory: at least one lever comes from a recommendation that is pending review. This '
                       'comparison is never the primary result.', icon='🧭')
        st.dataframe(lever_arms_frame(comparison), hide_index=True, width='stretch')
        additivity = comparison['additivity']
        st.markdown(f"**Combined effect: {additivity['kind']}.** {additivity['statement']} Sum of the separate effects "
                    f"{additivity['sum_of_separate_days'] * 24:+.2f} hours; combined "
                    f"{additivity['combined_days'] * 24:+.2f} hours.")
    st.markdown('#### C. Lever ranking')
    ranking = current['lever_ranking']
    primary = ranking['primary']
    st.markdown('**Approved production recommendations only:** ' + primary['statement'])
    if primary['informative']:
        st.dataframe(ranking_frame(primary), hide_index=True, width='stretch')
    full = ranking['all']
    st.markdown('**All candidate levers (exploratory):** ' + full['statement'])
    if full['rows']:
        st.dataframe(ranking_frame(full), hide_index=True, width='stretch')
        st.caption('Rule: ' + full['rule'] + ' Levers proposed by several recommendations appear once.')
    if excluded:
        st.caption('Not used as levers: ' + '; '.join(f"{e['recommendation_id']} ({e['reason']})" for e in excluded))
    st.markdown('#### D. Later-period robustness check')
    later = current['later_period']
    st.info(f"**Status: {later['status'].replace('_', ' ')}.** {later['reason']}", icon='ℹ️')
