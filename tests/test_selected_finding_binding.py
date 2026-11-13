"""New check (after pilot v2.1): the proposed transition/activity must be the SELECTED finding the proposal cites."""
import importlib.util
import json
from pathlib import Path

import pytest

from smartbpm.recommendation_llm import groq_config
from smartbpm.recommendation_validation import RecommendationError, mock_response, validate_output

ROOT = Path(__file__).resolve().parents[1]
SEL_B_PILOT = ROOT / 'outputs/eval/live_20261113T163417Z/SEL-B-supervisor-to-payment__groq_only__attempt1.json'
REASON = 'Proposed transition or activity is not the selected finding it cites'
spec = importlib.util.spec_from_file_location('evaluate_rag_binding', ROOT / 'scripts/evaluate_rag.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.fixture(scope='module')
def requests():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    package, knowledge, selections = runner._real_inputs(runner.SELECTIONS)
    return {(r['selection_id'], r['arm']): r for r in runner.build_requests(package, knowledge, selections, groq_config(''))}


def pilot_output():
    return json.loads(json.loads(SEL_B_PILOT.read_text(encoding='utf-8'))['raw_response']['content'])


@pytest.mark.integration
def test_sel_b_pilot_output_fails_with_the_new_reason(requests):
    package = requests[('SEL-B-supervisor-to-payment', 'groq_only')]['package']
    raw = pilot_output()
    with pytest.raises(RecommendationError, match='schema'):  # as recorded: the top-level title fails first
        validate_output(json.dumps(raw), package)
    # Repair only the structural slip (title inside the proposal): the binding check now names the real problem.
    rec = dict(raw['recommendations'][0], title=raw['title'])
    assert (rec['target_activity'], set(rec['affected_activities'])) == ('Payment Handled', {'Request Payment', 'Payment Handled'})
    with pytest.raises(RecommendationError, match=REASON):
        validate_output(json.dumps({'recommendations': [rec], 'abstention_reason': ''}), package)


@pytest.mark.integration
@pytest.mark.parametrize('pair', [('SEL-A-payment-end', 'groq_only'), ('SEL-B-supervisor-to-payment', 'groq_only'),
                                  ('SEL-C-rejection-resubmission', 'groq_only')])
def test_correct_proposal_on_the_selected_finding_passes(requests, pair):
    package = requests[pair]['package']
    assert validate_output(json.dumps(mock_response(package)), package)['recommendations']


@pytest.mark.integration
def test_extra_activity_from_a_cited_variant_is_rejected(requests):
    """Before this check, citing a variant made any of its activities pass the subset rule."""
    package = requests[('SEL-D-budget-owner-path', 'groq_only')]['package']
    rec = mock_response(package)['recommendations'][0]
    variant = next(e for e in package['evidence'] if e['kind'] == 'variant')
    extra = next(a for a in variant['activities'] if a not in rec['affected_activities'])
    rec = dict(rec, evidence_ids=rec['evidence_ids'] + [variant['evidence_id']],
               affected_activities=rec['affected_activities'] + [extra])
    with pytest.raises(RecommendationError, match=REASON):
        validate_output(json.dumps({'recommendations': [rec], 'abstention_reason': ''}), package)


@pytest.mark.integration
def test_repetition_proposal_on_another_activity_is_rejected(requests):
    package = requests[('SEL-C-rejection-resubmission', 'groq_only')]['package']
    rec = mock_response(package)['recommendations'][0]
    assert rec['intervention_type'] == 'repeat_probability_adjustment'
    other = next(e for e in package['evidence'] if e['kind'] == 'repetition' and e['evidence_id'] not in rec['evidence_ids'])
    rec = dict(rec, evidence_ids=rec['evidence_ids'] + [other['evidence_id']],
               affected_activities=rec['affected_activities'] + other['activities'])
    with pytest.raises(RecommendationError, match=REASON):
        validate_output(json.dumps({'recommendations': [rec], 'abstention_reason': ''}), package)
