"""Variant-first flow of the 'Current vs AI-recommended process' page: choose paths → choose cases → replay as recorded
→ replay with approved recommendations → per-path and overall improvement.

Synthetic log (from test_comparative_replay) for the pure helpers; the real cleaned log (read-only) for the AppTests,
marked `integration`. No AI call, no network, no ML partition; results written by the page go to a temporary store.
"""
from pathlib import Path

import pandas as pd
import pytest

from smartbpm import ui_comparative as page
from smartbpm.simulation import replay_breakdown as bd
from smartbpm.simulation import replay_evaluation as ev
from smartbpm.simulation.change_operators import RemoveRework, ScaleGap
from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort
from smartbpm.simulation.replay_selection import select_cases, variant_catalogue
from test_comparative_replay import APP, LOOP, STRAIGHT, SUB, Repository, intervention, rec, synthetic_log

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def population():
    return build_cohort(PRIMARY, events=synthetic_log())


@pytest.fixture(scope='module')
def catalogue(population):
    return variant_catalogue(population)


def full_rec(rid, status='approved', reviewer='Reviewer', legacy=False, target=SUB, change=-0.5, rag=True):
    record = rec(rid, status=status, reviewer=reviewer, target=target, change=change)
    record['generation']['metadata'].update(prompt_version='2.3', rag={'chunks': 3} if rag else None)
    record.update(review_notes=f'note for {rid}', legacy_approval=legacy)
    return record


# --- 1. choose paths -------------------------------------------------------------------------------------------------
def test_path_table_lists_every_path_with_rank_share_and_rework(catalogue):
    table = bd.path_table(catalogue)
    assert table.columns.tolist() == ['Rank', 'Path ID', 'Path', 'Cases', 'Share of all cases (%)', 'Mean days',
                                      'Median days', 'Contains rework']
    assert table.Rank.tolist() == [1, 2, 3] and table.Cases.tolist() == [40, 35, 5]
    assert table['Share of all cases (%)'].sum() == pytest.approx(100)
    assert table['Contains rework'].tolist() == ['no', 'yes', 'no']
    assert table.Path.iloc[1].count('→') == len(LOOP) - 1


def test_quick_picks(catalogue):
    picks = bd.quick_picks(catalogue)
    assert list(picks) == list(bd.PICKS)
    assert picks['All paths'] == ['V0001', 'V0002', 'V0003'] and picks['5 most common paths'] == picks['All paths']
    assert picks['Paths with rework'] == ['V0002']
    assert picks[bd.PICKS[3]] == []          # no path is slower than 11.1 days in the synthetic log


def test_coverage_and_sample_flag(population):
    every = select_cases(population, ['V0001', 'V0002'])
    assert bd.coverage(every, population) == {'paths': 2, 'cases': 75, 'population_cases': 80,
                                              'share_of_all_cases': 75 / 80}
    assert not bd.is_sample(every)
    assert bd.is_sample(select_cases(population, ['V0001', 'V0002'], 10, 7))


# --- 4a. verdict -----------------------------------------------------------------------------------------------------
def _rows(mean, share, p90=(-1.0, -0.5), rework=(-0.1, -0.05)):
    def row(metric, ci, label):
        return {'metric': metric, 'label': label, 'difference': sum(ci) / 2, 'ci95': list(ci)}
    return [row('cycle_time_mean_days', mean, 'mean'), row('share_long_running', share, 'long'),
            row('cycle_time_p90_days', p90, 'p90'), row('rework_rate', rework, 'rework')]


@pytest.mark.parametrize('mean, share, p90, rework, code', [
    ((-1.0, -0.6), (-0.001, 0.001), (-1, -0.5), (-0.1, -0.05), 'recommended'),          # mean −0.8 d, material
    ((-0.2, -0.1), (-0.03, -0.02), (-1, -0.5), (-0.1, -0.05), 'recommended'),           # share −2.5 pp, material
    ((-1.0, -0.6), (-0.001, 0.001), (0.1, 0.3), (-0.1, -0.05), 'recommended_with_caution'),   # p90 worsens
    ((-1.0, -0.6), (-0.001, 0.001), (-1, -0.5), (0.01, 0.02), 'recommended_with_caution'),    # rework worsens
    ((-0.2, -0.1), (-0.004, -0.002), (-1, -0.5), (-0.1, -0.05), 'inconclusive'),        # clear but immaterial
    ((-0.2, 0.1), (-0.004, 0.002), (-1, -0.5), (-0.1, -0.05), 'not_recommended'),       # no clear effect
    ((-1.0, -0.6), (0.01, 0.02), (-1, -0.5), (-0.1, -0.05), 'not_recommended'),         # a primary KPI worsens
])
def test_four_label_verdict(mean, share, p90, rework, code):
    verdict = bd.recommendation_verdict(_rows(mean, share, p90, rework))
    assert verdict['code'] == code and verdict['label'] == bd.VERDICT_LABELS[code]
    assert verdict['thresholds'] == {'cycle_time_mean_days': 0.5, 'share_long_running': 0.01}


def test_verdict_requires_bootstrap_ranges():
    rows = _rows((-1, -0.6), (-0.1, -0.05))
    rows[0]['ci95'] = None
    with pytest.raises(ValueError):
        bd.recommendation_verdict(rows)


# --- 4b–4e on a real comparison of the synthetic log ------------------------------------------------------------------
@pytest.fixture(scope='module')
def o2(population):
    item = intervention(RemoveRework(SUB, 1.0))
    result = ev.run_comparison(population, [item], replications=100, robustness=False)
    return item, result


def test_per_path_pools_rare_paths_and_reports_the_change(o2, catalogue):
    _, result = o2
    table = bd.per_path(result['per_variant'], catalogue)
    assert table['Path ID'].tolist() == ['V0001', 'V0002', bd.RARE_LABEL]
    loop = table.set_index('Path ID').loc['V0002']
    assert loop['Cases'] == 35 and loop['Cases changed'] == 35 and loop['Cases with a changed path'] == 35
    assert loop['Mean before (days)'] == pytest.approx(100 / 24) and loop['Mean after (days)'] == pytest.approx(30 / 24)
    assert loop['Δ %'] == pytest.approx(-70)
    assert loop['Saved per changed case (days)'] == pytest.approx(70 / 24)
    untouched = table.set_index('Path ID').loc['V0001']
    assert untouched['Cases changed'] == 0 and untouched['Δ days'] == 0
    assert pd.isna(untouched['Saved per changed case (days)'])
    assert '1 path with fewer than 10' in table.Path.iloc[-1]


def test_weighted_estimate_uses_real_path_shares(population, catalogue):
    item = intervention(RemoveRework(SUB, 1.0))
    every = ev.run_comparison(select_cases(population, ['V0001', 'V0002']), [item], replications=50, robustness=False)
    w = bd.weighted_estimate(every['per_variant'], catalogue, population.manifest.n_cases)
    assert w['weighted_delta_days'] == pytest.approx(w['unweighted_delta_days'])      # all cases: no reweighting
    assert w['share_of_log'] == pytest.approx(75 / 80)
    assert w['whole_log_delta_days'] == pytest.approx(35 / 80 * (30 - 100) / 24)
    sample = ev.run_comparison(select_cases(population, ['V0001', 'V0002'], 5, 1), [item], replications=50,
                               robustness=False)
    ws = bd.weighted_estimate(sample['per_variant'], catalogue, population.manifest.n_cases)
    assert ws['unweighted_delta_days'] == pytest.approx(5 / 10 * (30 - 100) / 24)    # 5 + 5 sampled cases
    assert ws['weighted_delta_days'] == pytest.approx(35 / 75 * (30 - 100) / 24)     # reweighted to 40 : 35


def test_path_changes_and_example_case(o2, population, catalogue):
    item, _ = o2
    baseline, improved = bd.arm_traces(population, [item])
    changes = bd.path_changes(baseline, improved, catalogue)
    assert changes[['From path ID', 'To path ID', 'Cases']].values.tolist() == [['V0002', 'V0001', 35]]
    example = bd.example_case(baseline, improved, 'V0002')
    assert example['steps'].Step.tolist() == LOOP
    assert example['steps']['AI-recommended'].tolist().count('removed') == 2
    assert example['before_days'] == pytest.approx(100 / 24) and example['after_days'] == pytest.approx(30 / 24)
    assert 'rework loop' in example['sentence'] and '2.9 days shorter' in example['sentence']
    same = bd.example_case(baseline, improved, 'V0001')
    assert 'identical in both scenarios' in same['sentence']


def test_example_case_explains_a_shorter_wait(population, catalogue):
    item = intervention(ScaleGap(SUB, APP, -0.5))
    baseline, improved = bd.arm_traces(population, [item])
    assert bd.path_changes(baseline, improved, catalogue).empty
    example = bd.example_case(baseline, improved, 'V0001')
    assert example['steps'].Step.tolist() == STRAIGHT and 'removed' not in example['steps']['AI-recommended'].tolist()
    assert f'waiting time before “{APP}” is shorter' in example['sentence']
    assert example['after_days'] == pytest.approx((30 - 5) / 24)


def test_kpi_table_and_approval_tables(o2, population):
    _, result = o2
    table = bd.kpi_table(result['comparison'])
    assert table.KPI.tolist()[0] == 'Mean duration' and len(table) == 5
    rework = table.set_index('KPI').loc['Rework rate (cases repeating a step)']
    assert rework.Unit == '%' and rework['Difference'] == pytest.approx(-35 / 80 * 100)
    repository = Repository([full_rec('GEN-ok-REC-1'), full_rec('GEN-pend-REC-1', status='pending'),
                             full_rec('GEN-old-REC-1', reviewer='', legacy=True),
                             full_rec('GEN-rej-REC-1', status='rejected', rag=False)])
    from smartbpm.scenario_service import replay_units
    approved, other = page.approval_tables(replay_units(repository, population))
    assert approved.to_dict('records') == [{'Recommendation': 'Fewer resubmissions', 'ID': 'GEN-ok-REC-1',
                                            'Prompt version': '2.3', 'RAG': 'yes', 'Reviewer': 'Reviewer',
                                            'Review note': 'note for GEN-ok-REC-1',
                                            'Can be applied to these cases': 'yes'}]
    assert dict(zip(other.ID, other.Status)) == {'GEN-pend-REC-1': 'pending review',
                                                 'GEN-old-REC-1': 'approved without a reviewer name (legacy)',
                                                 'GEN-rej-REC-1': 'rejected'}


def test_full_log_comparison_uses_every_case_and_the_same_gate(population, catalogue):
    repository = Repository([full_rec('GEN-ok-REC-1'), full_rec('GEN-pend-REC-1', status='pending')])
    subset = select_cases(population, ['V0002'])
    from smartbpm.scenario_service import run_recommended_replay
    part = run_recommended_replay(repository, subset, {'GEN-ok-REC-1': 'conservative'}, replications=100, seed=51001)
    full = bd.full_log_comparison(repository, population, catalogue, {'GEN-ok-REC-1': 'conservative'},
                                  replications=100, seed=51001)
    assert full['cohort']['n_cases'] == 80 and part['cohort']['n_cases'] == 35
    assert full['cohort']['case_ids_sha256'] == population.manifest.case_ids_sha256
    assert full['combined_effect']['affected_cases'] == part['combined_effect']['affected_cases']  # same cases act
    diff = lambda r: next(x['difference'] for x in r['comparison'] if x['metric'] == 'cycle_time_mean_days')  # noqa
    assert diff(full) == pytest.approx(diff(part) * 35 / 80)                     # diluted over all declarations
    with pytest.raises(ValueError):                                              # the approval gate still applies
        bd.full_log_comparison(repository, population, catalogue, {'GEN-pend-REC-1': 'conservative'},
                               replications=50, seed=51001)


def test_full_log_key_changes_with_the_recommendation_set(population):
    a = intervention(RemoveRework(SUB, 0.5), rid='GEN-a-REC-1')
    b = intervention(RemoveRework(SUB, 0.3), rid='GEN-a-REC-1')
    ctx = {'store_file': 'x.sqlite3', 'replications': 100}
    key = page.full_log_key(population, {**ctx, 'interventions': [a]}, 51001)
    assert key == page.full_log_key(population, {**ctx, 'interventions': [a]}, 51001)
    assert key != page.full_log_key(population, {**ctx, 'interventions': [b]}, 51001)
    assert key != page.full_log_key(population, {**ctx, 'interventions': [a]}, 7)


# --- AppTests on the real log (read-only) --------------------------------------------------------------------------------
TARGET = 'Declaration SUBMITTED by EMPLOYEE'


def _app(tmp_path, monkeypatch, records):
    from streamlit.testing.v1 import AppTest
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').is_file():
        pytest.skip('Verified cleaned log unavailable')
    monkeypatch.setenv('SMARTBPM_COMPARATIVE_STORE', str(tmp_path / 'store'))
    monkeypatch.setattr(page, 'repository_for', lambda root: Repository(records))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=900).run()
    app.radio(key='navigation').set_value('Simulation & Comparison').run()
    assert not app.exception and not app.error
    return app


@pytest.mark.integration
def test_page_section1_paths_quick_picks_and_sampling(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, [full_rec('GEN-ok-REC-1', target=TARGET, change=-0.3)])
    assert app.header[0].value == '1. Choose process paths'
    table = app.dataframe[0].value
    assert len(table) == 99 and table.Cases.sum() == 10_500 and table.Rank.tolist()[:3] == [1, 2, 3]
    labels = [b.label for b in app.button if b.key and b.key.startswith('cmp_pick_')]
    assert labels == ['All paths (99)', '5 most common paths (5)', 'Paths with rework (75)',
                      'Slow paths (mean > 11.1 days, ≥ 30 cases) (8)']
    metrics = {m.label: m.value for m in app.metric}
    assert metrics['Paths selected'] == '99 of 99' and metrics['Share of all 10,500 cases'] == '100.0%'
    app.button(key='cmp_pick_1').click().run()
    assert app.multiselect(key='cmp_variants').value == ['V0001', 'V0002', 'V0003', 'V0004', 'V0005']
    metrics = {m.label: m.value for m in app.metric}
    assert metrics['Paths selected'] == '5 of 99' and metrics['Cases selected'] == '9,403'
    app.button(key='cmp_pick_2').click().run()
    assert len(app.multiselect(key='cmp_variants').value) == 75
    app.radio(key='cmp_size').set_value(page.SIZES[1]).run()
    app.number_input(key='cmp_per_variant').set_value(20).run()
    assert not app.exception and not app.error
    assert any('sampling seed **51900**' in c.value for c in app.caption)
    assert {m.label: m.value for m in app.metric}['Cases selected'] != '1,019'


@pytest.mark.integration
def test_page_full_flow_per_path_results_and_downloads(tmp_path, monkeypatch):
    records = [full_rec('GEN-ok-REC-1', target=TARGET, change=-0.3),
               full_rec('GEN-pend-REC-1', status='pending', target=TARGET),
               full_rec('GEN-old-REC-1', reviewer='', legacy=True, target=TARGET)]
    app = _app(tmp_path, monkeypatch, records)
    app.button(key='cmp_pick_2').click().run()                       # paths with rework
    app.button(key='cmp_run_baseline').click().run()
    assert not app.exception and not app.error
    assert [m.label for m in app.metric][-5:] == ['Mean duration', 'Median duration', '90th percentile',
                                                  'Share > 11.1 days', 'Rework rate']
    frames = [d.value for d in app.dataframe]
    approved = next(f for f in frames if 'Prompt version' in f.columns)
    assert approved.ID.tolist() == ['GEN-ok-REC-1'] and approved.RAG.tolist() == ['yes']
    other = next(f for f in frames if 'Why it is not applied' in f.columns)
    assert set(other.ID) == {'GEN-pend-REC-1', 'GEN-old-REC-1'}
    assert app.checkbox(key='cmp_use_GEN-ok-REC-1').value is True
    app.number_input(key='cmp_replications').set_value(200).run()
    app.button(key='cmp_run_improved').click().run()
    assert not app.exception and not app.error
    assert [s.value for s in app.subheader] == [
        'a. Before vs after for the selected cases', 'b. Improvement per path',
        'c. Overall estimate, weighted by real path shares', 'd. Path changes', 'e. Example case per path',
        'f. What this is – and what it is not']
    boxes = [m.value for m in app.success] + [m.value for m in app.warning] + [m.value for m in app.info] + \
        [m.value for m in app.error]
    assert any(any(f'**{label}.**' in text for label in bd.VERDICT_LABELS.values()) for text in boxes)
    assert any(b.startswith('**Verdict on the selected 1,019 declarations:**') for b in boxes)
    full_lines = [m.value for m in app.markdown if 'Verdict on all 10,500 declarations: ' in m.value]
    assert len(full_lines) == 1 and any(f'{label}**' in full_lines[0] for label in bd.VERDICT_LABELS.values())
    assert any(c.value == bd.FULL_LOG_NOTE for c in app.caption)
    frames = [d.value for d in app.dataframe]
    per_path = next(f for f in frames if 'Cases changed' in f.columns)
    assert per_path['Path ID'].iloc[-1] == bd.RARE_LABEL and per_path['Cases'].sum() == 1_019
    changed = per_path.loc[per_path['Cases changed'] > 0]
    assert (changed['Saved per changed case (days)'] > 0).all()
    assert per_path.loc[per_path['Cases changed'] == 0, 'Saved per changed case (days)'].isna().all()
    assert per_path['Cases changed'].sum() > 0 and (per_path['Δ days'] <= 1e-9).all()
    changes = next(f for f in frames if 'To path ID' in f.columns)
    assert changes.Cases.sum() > 0 and 'V0001' in set(changes['To path ID'])
    example = next(f for f in frames if list(f.columns) == ['Step', 'Recorded', 'AI-recommended'])
    assert 'removed' in example['AI-recommended'].tolist()            # the default example is a changed path
    assert any('Declaration' in m.value and 'shorter' in m.value for m in app.markdown)
    assert any('not a forecast' in i.value.lower() for i in app.info)
    assert {'Weighted mean before', 'Weighted change', 'Change on the whole log'} <= {m.label for m in app.metric}
    downloads = {b.label for b in app.get('download_button')}
    assert {'Download per-path table (CSV)', 'Download before/after KPIs (CSV)'} <= downloads
    assert any(s.value.startswith('Comparison validation:') for s in app.success)
    app.selectbox(key='cmp_example_path').set_value('V0005').run()
    assert not app.exception and not app.error
    assert len([m for m in app.markdown if 'Verdict on all 10,500 declarations: ' in m.value]) == 1  # cached


@pytest.mark.integration
def test_all_paths_show_a_single_verdict(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, [full_rec('GEN-ok-REC-1', target=TARGET, change=-0.3)])
    app.button(key='cmp_run_baseline').click().run()
    app.number_input(key='cmp_replications').set_value(200).run()
    app.button(key='cmp_run_improved').click().run()
    assert not app.exception and not app.error
    assert not any('Verdict on all 10,500 declarations' in m.value for m in app.markdown)
    assert not any(c.value == bd.FULL_LOG_NOTE for c in app.caption)
    boxes = [m.value for m in app.success] + [m.value for m in app.warning] + [m.value for m in app.info]
    assert not any('Verdict on the selected' in b for b in boxes)


@pytest.mark.integration
def test_path_scenario_script_reproduces_a_run(tmp_path, monkeypatch):
    import importlib.util
    import json
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').is_file():
        pytest.skip('Verified cleaned log unavailable')
    spec = importlib.util.spec_from_file_location('run_path_scenarios', ROOT / 'scripts/run_path_scenarios.py')
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, 'OUT', str(tmp_path / 'out'))           # absolute: never the real output folder
    first = script.main(['--only', 'C'])['C']
    folder = tmp_path / 'out' / 'C_prod_rework_paths'
    assert sorted(p.name for p in folder.iterdir()) == ['before_after_kpis.csv', 'path_changes.csv', 'per_path.csv',
                                                       'run_metadata.json']
    meta = json.loads((folder / 'run_metadata.json').read_text(encoding='utf-8'))
    assert meta['coverage']['cases'] == 1_019 and meta['primary_cohort'] is False
    assert meta['seeds']['bootstrap'] == 51001 and meta['bootstrap_replications'] == 1000
    assert meta['verdict_all_declarations']['n_cases'] == 10_500
    assert {r['Status'] for r in meta['not_applied']} >= {'rejected'}
    kpis = pd.read_csv(folder / 'before_after_kpis.csv')
    assert {'Verdict', 'Verdict on all declarations'} <= set(kpis.columns)
    again = script.main(['--only', 'C'])['C']                             # reproducible: same numbers
    assert again['weighted_estimate'] == first['weighted_estimate'] and again['verdict'] == first['verdict']
