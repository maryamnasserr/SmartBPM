"""What-if analysis section of the Scenario Comparison page: analyst runs, separate from AI recommendations.

Shows the SAVED results in outputs/reports/final/ (scripts/run_whatif.py) by default; a single point can be re-run
with a small N for exploration. Every view carries the what-if disclaimer.
"""
import json
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from smartbpm import ui_components as ui
from smartbpm import whatif

FILES = {'baseline': 'whatif_baseline', 'sweep': 'whatif_sweep', 'top3': 'whatif_top3', 'rework': 'whatif_rework'}
SEPARATE = ('Analyst what-if runs: separate from AI recommendations. No approval is involved and nothing here is an '
            'AI proposal.')


def load_saved(root):
    folder = Path(root) / 'outputs/reports/final'
    saved = {}
    for name, stem in FILES.items():
        path = folder / (stem + '.json')
        if not path.exists():
            return None
        saved[name] = json.loads(path.read_text(encoding='utf-8'))
    return saved


def ci(summary, digits=3, signed=False):
    fmt = f'{{:{"+" if signed else ""}.{digits}f}}'
    low, high = summary['mc_mean_ci95']
    return f"{fmt.format(summary['mean'])} [{fmt.format(low)}, {fmt.format(high)}]"


def sweep_chart(points, metric, key):
    fig = go.Figure()
    for transition in dict.fromkeys(p['transition'] for p in points):
        rows = [p for p in points if p['transition'] == transition]
        x = [round(100 * p['reduction']) for p in rows]
        mean = [p['summary'][metric]['mean'] for p in rows]
        low = [p['summary'][metric]['mc_mean_ci95'][0] for p in rows]
        high = [p['summary'][metric]['mc_mean_ci95'][1] for p in rows]
        fig.add_scatter(x=x + x[::-1], y=high + low[::-1], fill='toself', line={'width': 0}, opacity=0.25,
                        hoverinfo='skip', showlegend=False)
        fig.add_scatter(x=x, y=mean, mode='lines+markers', name=transition)
    fig.add_vline(x=100, line_dash='dot', annotation_text='theoretical upper bound', annotation_position='top left')
    fig.update_layout(xaxis_title='Reduction of the recorded wait on one transition (%)', yaxis_title=whatif.LABELS[metric],
                      title=whatif.DISCLAIMER, title_font_size=12, legend_title='Transition')
    st.plotly_chart(fig, width='stretch', key=key)


def file_bytes(root, name):
    path = Path(root) / 'outputs/reports/final' / name
    return path.read_bytes() if path.exists() else b''


@st.cache_resource(show_spinner=False)
def _templates(root):
    import importlib.util
    spec = importlib.util.spec_from_file_location('run_whatif_ui', Path(root) / 'scripts/run_whatif.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_templates(Path(root))[0]


def render_whatif(root):
    st.markdown('### What-if analysis: what happens to the whole process if we optimise one step?')
    ui.evidence_badge('whatif')
    st.info(whatif.DISCLAIMER)
    st.caption(SEPARATE)
    saved = load_saved(root)
    if saved is None:
        st.warning('Saved what-if results are missing. Run `.\\.venv\\Scripts\\python.exe scripts/run_whatif.py`.')
        return
    design = saved['baseline']['design']
    st.caption(f"Saved results: {design['replications']} replications × {design['cases_per_replication']} recorded "
               f"histories, seeds {design['seeds'][0]}–{design['seeds'][-1]}; {design['interval']}.")
    st.markdown('**Baseline (complete recorded histories)**')
    st.dataframe([{'metric': whatif.LABELS[m], 'mean [95% interval]': ci(s, 4)}
                  for m, s in saved['baseline']['metrics'].items()], hide_index=True, width='stretch')
    observed = saved['baseline']['observed']
    st.caption(f"Observed full log: mean {observed['mean_days']:.3f} d, median {observed['median_days']:.3f} d "
               f"(difference of the baseline: mean {saved['baseline']['difference_vs_observed']['mean_days']:+.3f} d, "
               f"median {saved['baseline']['difference_vs_observed']['median_days']:+.4f} d).")
    st.markdown('**Optimise one step: top 3 high-delay transitions**')
    st.caption(whatif.UPPER_BOUND_NOTE)
    points = saved['sweep']['points']
    sweep_chart(points, 'median_days', 'whatif_median_chart')
    sweep_chart(points, 'p90_days', 'whatif_p90_chart')
    st.markdown('**Which single step helps most? (same reduction for each transition)**')
    rows = []
    for entry in saved['top3']['comparison']:
        for t in entry['transitions']:
            rows.append({'reduction': f"{round(100 * entry['reduction'])}%", 'transition': t['transition'],
                         'Δ median (days)': ci(t['median_days'], signed=True), 'Δ P90 (days)': ci(t['p90_days'], signed=True),
                         'Δ share above threshold': ci(t['share_above_threshold'], 4, signed=True),
                         'largest drop in': ', '.join(m.replace('_days', '').replace('_', ' ') for m, w in
                                                      entry['largest_drop'].items() if w == t['transition']) or '—'})
    st.dataframe(rows, hide_index=True, width='stretch')
    st.caption('Differences are paired against the baseline with common random numbers. They describe this '
               'modelled reshuffling of recorded waits, not a causal effect.')
    st.markdown('**Less rework: fewer resubmissions of ' + saved['rework']['activity'] + '**')
    st.dataframe([{'reduction of repeat probability': f"{round(100 * lv['reduction'])}%",
                   'repeat probability': round(lv['repeat_probability'], 4),
                   'Δ mean (days)': ci(lv['difference']['mean_days'], signed=True),
                   'Δ median (days)': ci(lv['difference']['median_days'], signed=True),
                   'Δ P90 (days)': ci(lv['difference']['p90_days'], signed=True),
                   'mean repetitions per case': ci(lv['summary']['mean_repetitions_per_case'], 4)}
                  for lv in saved['rework']['levels']], hide_index=True, width='stretch')
    st.caption('Rework uses the repetition engine (its own 0% level is its baseline): fewer cases repeat the activity; '
               'each history is kept as recorded.')
    columns = st.columns(4)
    for column, (label, name) in zip(columns, [('baseline', 'whatif_baseline.csv'), ('sweep', 'whatif_sweep.csv'),
                                               ('top-3 comparison', 'whatif_top3.csv'), ('rework', 'whatif_rework.csv')]):
        column.download_button(f'Export {label} (CSV)', file_bytes(root, name), file_name='smartbpm_' + name,
                               mime='text/csv', key='whatif_export_' + name)
    render_quick_rerun(root, points)


def render_quick_rerun(root, points):
    st.markdown('**Re-run one point with a small N (exploration only; the saved results above are the reference)**')
    transitions = list(dict.fromkeys(p['transition'] for p in points))
    with st.form('whatif_rerun'):
        a, b, c, d = st.columns(4)
        transition = a.selectbox('Transition', transitions, key='whatif_transition')
        reduction = b.slider('Reduction (%)', 0, 100, 25, 5, key='whatif_reduction')
        reps = c.number_input('Replications', min_value=2, max_value=10, value=3, step=1, key='whatif_reps')
        cases = d.number_input('Histories per replication', min_value=100, max_value=2000, value=500, step=100,
                               key='whatif_cases')
        run = st.form_submit_button('Re-run this point')
    if run:
        source, target = transition.split(' → ')
        seeds = whatif.SEEDS[:int(reps)]
        with st.spinner('Re-running on recorded histories...'):
            point = whatif.gap_point(_templates(str(root)), source, target, reduction / 100, seeds, int(cases))
        st.session_state['whatif_rerun_result'] = {'transition': transition, 'reduction': reduction, 'reps': int(reps),
                                            'cases': int(cases), 'point': point}
    result = st.session_state.get('whatif_rerun_result')
    if result:
        point = result['point']
        st.caption(f"Quick re-run: {result['transition']} at {result['reduction']}%, {result['reps']} replications × "
                   f"{result['cases']} histories (same first seeds as the saved run). {whatif.DISCLAIMER}")
        st.dataframe([{'metric': whatif.LABELS[m], 'scenario mean [95% interval]': ci(point['summary'][m], 4),
                       'difference from baseline': ci(point['difference'][m], 4, signed=True)}
                      for m in whatif.METRICS], hide_index=True, width='stretch')
