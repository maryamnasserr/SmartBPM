"""Simulation & Comparison main view: plain sentence, KPI cards, trust indicator, and a real gap run via AppTest."""
from pathlib import Path

import pytest

from smartbpm import ui_components as ui
from smartbpm import ui_scenarios as page
from smartbpm.simulation import gap_scenario
from smartbpm.simulation.repeat_scenario import ENGINE

ROOT = Path(__file__).resolve().parents[1]
REPEAT_SPEC = {'target_activity': 'Declaration SUBMITTED by EMPLOYEE'}
GAP_SPEC = {'source_activity': 'A', 'target_activity': 'B'}


def row(metric, baseline, scenario, low, high):
    return {'metric': metric, 'baseline': baseline, 'scenario': scenario, 'absolute_difference': scenario - baseline,
            'paired_difference_ci95': [low, high]}


def test_duration_switches_to_hours_below_one_day():
    assert page.duration_parts(0.5) == ('12', 'hours')
    assert page.duration_parts(2.4) == ('2.4', 'days')
    assert page.duration_parts(1 / 24) == ('1.0', 'hour')
    assert page.signed_duration(-0.25) == '-6.0 hours' and page.signed_duration(1.5) == '+1.5 days'


def test_sentence_in_hours_with_likely_range():
    phrase = page.change_phrase(ENGINE, REPEAT_SPEC, -0.3)
    assert phrase.startswith('If repeats of “') and phrase.endswith('” dropped by 30%')
    sentence = page.effect_sentence(phrase, row('mean_days', 12.0, 11.75, -0.3, -0.2))
    assert sentence == phrase + ', the average declaration would finish about 6.0 hours sooner (likely range: 4.8–7.2 hours).'


def test_sentence_in_days_and_no_clear_effect():
    phrase = page.change_phrase(gap_scenario.ENGINE, GAP_SPEC, -0.5)
    assert phrase == 'If the wait between “A” and “B” were 50% shorter'  # unknown activity: raw name
    assert page.effect_sentence(phrase, row('mean_days', 12, 10.5, -2, -1)).endswith(
        'about 1.5 days sooner (likely range: 1.0–2.0 days).')
    assert page.effect_sentence(phrase, row('mean_days', 12, 11.9, -0.3, 0.1)).endswith(
        'there would be no clear effect on how long the average declaration takes '
        '(likely range: -7.2 to +2.4 hours, which includes no change).')
    assert page.effect_sentence(phrase, row('mean_days', 12, 11.9, -2, 1)).endswith(
        '(likely range: -2.0 to +1.0 days, which includes no change).')


def test_kpi_cards_before_after_and_difference():
    report = {'comparison': [row('mean_days', 12.0, 11.75, -0.3, -0.2), row('median_days', 8.0, 8.0, -0.1, 0.1),
                             row('share_above_threshold', 0.30, 0.25, -0.06, -0.04), row('p90_days', 1, 1, 0, 0)],
              'analytic_expectation': {'long_running_threshold_days': 11.105}}
    cards = page.kpi_cards(report)
    assert [c[0] for c in cards] == ['Average time to finish', 'Typical (median) time to finish', 'Share of slow declarations']
    # Every before/after card states its likely (95%) range in numbers, in the same unit as the change.
    assert cards[0][1:4] == ('12.0 → 11.8 days', '-6.0 hours (range -7.2 to -4.8 hours)', 'inverse')
    assert cards[1][2] == '+0.0 hours (range -2.4 to +2.4 hours)'
    assert cards[1][3] == 'off'  # interval contains zero: grey, no implied improvement
    assert cards[2][1:3] == ('30.0% → 25.0%', '-5.0 percentage points (range -6.0 to -4.0)')
    assert 'about 11.1 days' in cards[2][4]
    assert all('(range ' in card[2] for card in cards)


def test_range_switches_to_days_when_the_range_exceeds_one_day():
    assert page.duration_with_range(-0.5, -1.5, 0.5) == '-0.5 days (range -1.5 to +0.5 days)'


def test_small_bounds_never_read_as_minus_zero():
    assert page.duration_with_range(-0.0068, -0.0119, -0.0018) == '-0.2 hours (range -0.3 to -0.04 hours)'


def test_trust_status_is_honest():
    assert page.trust_status(15, 15) == 'Passed'
    assert page.trust_status(17, 30) == 'Partly passed'
    assert page.trust_status(0, 15) == 'Did not pass' and page.trust_status(0, 0) == 'Not available'


def test_saved_baseline_checks_match_the_saved_reports():
    checks = page.saved_baseline_checks(ROOT)
    if len(checks) < 2:
        pytest.skip('Saved baseline validation reports unavailable')
    assert [(c['passed'], c['total']) for c in checks] == [(9, 15), (8, 15)]
    assert page.saved_baseline_checks(ROOT / 'missing') == []


@pytest.mark.integration
def test_main_view_after_a_tiny_gap_run(gap_repository, model, events, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SMARTBPM_RECOMMENDATION_DB', str(gap_repository.path))
    monkeypatch.setattr(gap_scenario, 'calibrate', lambda *a: (model, profile(events)))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=120).run()
    app.sidebar.radio[0].set_value('Simulation & Comparison').run()
    assert app.sidebar.radio[1].value == 'Current vs AI-recommended'  # the comparative page is the landing view
    app.sidebar.radio[1].set_value('Scenario Comparison').run()
    assert not app.exception and any(t.value == page.PAGE_QUESTION for t in app.title)
    assert any(m.value.startswith('**Testing:**') for m in app.markdown)
    assert any('Run the what-if above' in i.value for i in app.info)
    assert any("What this is and isn't" in i.value and 'utilisation' in i.value for i in app.info)
    next(i for i in app.number_input if i.label == 'Scenario cases per replication').set_value(100)
    next(i for i in app.number_input if i.label == 'Scenario replications').set_value(2)
    next(b for b in app.button if b.label == 'Run baseline and approved scenario').click().run()
    assert not app.exception and not app.error
    labels = [m.label for m in app.metric]
    assert labels[:3] == ['Average time to finish', 'Typical (median) time to finish', 'Share of slow declarations']
    assert '→' in app.metric[0].value
    assert all('(range ' in str(m.delta) for m in app.metric[:3])
    assert any(ui.WAITING_NOTE in i.value and ui.NO_BOTTLENECK_NOTE in i.value for i in app.info)
    assert any(c.value.startswith("Sidebar filters don't apply to this page.") for c in app.caption)
    assert any(m.value.startswith('💡 **What this means:** If the wait between “A” and “B” were 10% shorter')
               for m in app.markdown)
    assert any('checks across runs' in c.value for c in app.caption)
    assert any(b.label == 'Export scenario comparison (JSON)' for b in app.get('download_button'))


from test_gap_engine import gap_repository, model, events  # noqa: E402,F401  (fixtures)
from smartbpm.simulation.evaluation import profile  # noqa: E402
