"""A4: proposal similarity metric for the evaluation report (difflib ratio + token overlap; report only)."""
import importlib.util
import json
from pathlib import Path

import pytest

from smartbpm.eval_similarity import jaccard, normalise, normalised, ratio, similarity_report

ROOT = Path(__file__).resolve().parents[1]


def rec(text, activities=('A', 'B')):
    return {'title': text, 'suggested_change': text, 'expected_mechanism': '', 'assumptions': [], 'risks': [],
            'uncertainty': [], 'affected_activities': list(activities)}


def test_normalisation_ignores_activity_names_case_and_punctuation():
    assert normalise('Review the gap from A to B.', ['A', 'B']) == normalise('review the GAP from X to Y', ['X', 'Y'])
    a, b = normalised(rec('Investigate the handover from A to B.')), normalised(rec('Investigate the handover from C to D', 'CD'))
    assert ratio(a, b) == 1.0 and jaccard(a, b) == 1.0


def test_report_between_arms_and_between_selections():
    proposals = [{'selection_id': 'S1', 'arm': 'groq_only', 'rec': rec('Check whether approvals queue at night')},
                 {'selection_id': 'S1', 'arm': 'groq_rag', 'rec': rec('Check whether approvals queue at night')},
                 {'selection_id': 'S2', 'arm': 'groq_only', 'rec': rec('Examine why employees resubmit declarations')}]
    report = similarity_report(proposals)
    assert report['between_arms'] == [{'selection_id': 'S1', 'ratio': 1.0, 'jaccard': 1.0}]
    within = report['between_selections']['groq_only']
    assert len(within) == 1 and within[0]['ratio'] < 0.6 and within[0]['jaccard'] < 0.3
    assert report['between_selections']['groq_rag'] == []


@pytest.mark.integration
def test_v2_2_pilot_answers_are_copy_like(tmp_path):
    spec = importlib.util.spec_from_file_location('proposal_similarity', ROOT / 'scripts/proposal_similarity.py')
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    lines = []
    assert script.main(['--prompt-version', '2.2', '--out', str(tmp_path / 's.json')], out=lines.append) == 0
    report = json.loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert report['proposals'] == 8 and report['near_duplicate_of_previous_example'] == 7
    ratios = {r['selection_id'][:5]: r['ratio'] for r in report['between_arms']}
    assert set(ratios) == {'SEL-A', 'SEL-B', 'SEL-E'} and ratios['SEL-A'] == ratios['SEL-B'] == 1.0
    assert any('7 of 8 valid proposals' in line for line in lines)
    assert script.main(['--prompt-version', '9.9'], out=lines.append) == 1  # no manifest yet: nothing to compare
