"""Block 6 blind rubric: building (no arm leaks), consistency check without unblinding, and scoring.

The archived v2.2 (pilot 2) evaluation data serve as a realistic fixture; the final run uses v2.3.
"""
import csv
import importlib.util
import json
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_rubric  # noqa: E402
import score_rubric  # noqa: E402

LEAKS = re.compile(r'\b[A-Z]{2,}-\d{3}\b|\bS[1-9]\d*\b|RAG|groq_rag|groq_only|source_citations|passage', re.I)
REAL_BLIND = ROOT / 'outputs/eval/rubric_v2_2_unused/rubric_blind.csv'  # archived pilot-2 sheet
V22 = build_rubric.manifest_for('2.2')
V22_ARGS = ['--manifest', str(V22), '--prompt-version', '2.2']


def needs_eval_db():
    if not (build_rubric.EVAL_DB.exists() and V22.exists()):
        pytest.skip('Local evaluation database unavailable')


def blind_rows(path):
    with open(path, encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def leaks(rows):
    return [(r['anon_id'], c) for r in rows for c, v in r.items() if c != 'anon_id' and LEAKS.search(v or '')]


@pytest.fixture
def built(tmp_path):
    needs_eval_db()
    blind, key, n = build_rubric.build(tmp_path, manifest_path=V22, prompt_version='2.2')
    return tmp_path, blind, key, n


@pytest.mark.integration
def test_blind_sheet_has_eight_valid_primaries_and_no_arm_leaks(built):
    out, blind, key, n = built
    rows = blind_rows(blind)
    assert n == len(rows) == 8
    assert list(rows[0]) == build_rubric.BLIND_COLUMNS
    assert leaks(rows) == []
    assert all(re.fullmatch(r'P\d{4}', r['anon_id']) for r in rows) and len({r['anon_id'] for r in rows}) == 8
    assert all(not r[item] for r in rows for item in build_rubric.RUBRIC + ['comment'])
    assert not any(v.rstrip().endswith('.') for r in rows for v in r.values())  # trailing full stops normalised
    lines = key.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'DO NOT OPEN UNTIL SCORING IS DONE' and lines[1].startswith('# seed=20261113') and 'prompt_version=2.2' in lines[1]
    assert {r['arm'] for r in score_rubric.read_key(key)} == {'groq_only', 'groq_rag'}


@pytest.mark.integration
def test_committed_blind_sheet_has_no_arm_leaks():
    if not REAL_BLIND.exists():
        pytest.skip('Blind sheet not built yet')
    rows = blind_rows(REAL_BLIND)
    assert len(rows) == 8 and leaks(rows) == []


def test_neutral_removes_arm_revealing_tokens():
    text = build_rubric.neutral('See OFF-002 from S1 (RAG retrieved passage) for groq_rag context.')
    assert not LEAKS.search(text) and text.endswith('context')


@pytest.mark.integration
def test_build_is_deterministic_and_never_overwrites_scores(built):
    out, blind, key, n = built
    first = blind.read_bytes()
    build_rubric.build(out, manifest_path=V22, prompt_version='2.2')  # unscored sheet: rebuilding gives the same file
    assert blind.read_bytes() == first
    rows = blind_rows(blind)
    rows[0]['actionability'] = '4'
    write_rows(blind, rows)
    with pytest.raises(FileExistsError, match='already contains scores'):
        build_rubric.build(out, manifest_path=V22, prompt_version='2.2')


def write_rows(path, rows):
    with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=build_rubric.BLIND_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def fill(blind, key, score_for):
    """Synthetic scores: score_for(arm, selection_id, item) -> value (or '' for missing)."""
    meta = {r['anon_id']: r for r in score_rubric.read_key(key)}
    rows = blind_rows(blind)
    for row in rows:
        for item in build_rubric.RUBRIC:
            row[item] = score_for(meta[row['anon_id']]['arm'], meta[row['anon_id']]['selection_id'], item)
    write_rows(blind, rows)


@pytest.mark.integration
def test_check_confirms_consistency_without_showing_arms(built):
    out, blind, key, n = built
    lines = []
    assert score_rubric.main(['--check', '--blind', str(blind), '--key', str(key)] + V22_ARGS, out=lines.append) == 0
    assert lines[0].startswith('Consistent: 8 blind rows') and '0/8 rows fully scored' in lines[0]
    assert 'groq' not in lines[0].lower() and 'SEL-' not in lines[0]
    rows = blind_rows(blind)
    rows[2]['suggested_change'] += ' edited'
    write_rows(blind, rows)
    lines = []
    assert score_rubric.main(['--check', '--blind', str(blind), '--key', str(key)] + V22_ARGS, out=lines.append) == 2
    assert 'proposal content changed' in lines[0]


@pytest.mark.integration
def test_scoring_synthetic_sheet_per_arm_paired_and_combined(built, tmp_path):
    out, blind, key, n = built
    fill(blind, key, lambda arm, sel, item: '4' if arm == 'groq_only' else ('2' if item == 'actionability' else '3'))
    report, table = tmp_path / 'RUBRIC_RESULTS_test.md', tmp_path / 'results.csv'
    lines = []
    code = score_rubric.main(['--blind', str(blind), '--key', str(key), '--date', '2026-11-13', '--report', str(report),
                              '--csv', str(table)] + V22_ARGS, out=lines.append)
    assert code == 0, lines
    result = score_rubric.summarise(blind_rows(blind), score_rubric.read_key(key), score_rubric.manifest_primaries(V22, '2.2'))
    only, rag = result['per_arm']['groq_only'], result['per_arm']['groq_rag']
    assert (only['n_scored'], rag['n_scored']) == (5, 3)
    assert only['overall_mean'] == 4 and rag['overall_mean'] == pytest.approx((7 * 3 + 2) / 8)
    assert rag['items']['actionability'] == {'mean': 2, 'median': 2}
    assert (only['valid'], only['attempts'], rag['valid'], rag['attempts']) == (5, 5, 3, 5)
    assert [p['selection_id'][:5] for p in result['pairs']] == ['SEL-A', 'SEL-B', 'SEL-E']
    assert result['paired_test']['test'] is None and result['paired_test']['note'].startswith('n too small for a test (3 pairs')
    text = report.read_text(encoding='utf-8')
    assert '| groq_only | 5/5 | 4.00 |' in text and '| groq_rag | 3/5 | 2.88 |' in text
    assert 'EXPLORATORY' in text and 'n too small for a test' in text
    assert len(list(csv.DictReader(open(table, encoding='utf-8')))) == 8


@pytest.mark.integration
def test_missing_or_invalid_score_is_a_clear_error_and_writes_nothing(built, tmp_path):
    out, blind, key, n = built
    fill(blind, key, lambda arm, sel, item: '3')
    rows = blind_rows(blind)
    missing_id, bad_id = rows[0]['anon_id'], rows[1]['anon_id']
    rows[0]['explanation_quality'] = ''
    rows[1]['actionability'] = '7'
    write_rows(blind, rows)
    report = tmp_path / 'never.md'
    lines = []
    code = score_rubric.main(['--blind', str(blind), '--key', str(key), '--report', str(report),
                              '--csv', str(tmp_path / 'never.csv')] + V22_ARGS, out=lines.append)
    assert code == 2 and not report.exists() and not (tmp_path / 'never.csv').exists()
    assert f'{missing_id}: explanation_quality is missing' in lines[0]
    assert f'{bad_id}: actionability = 7 is outside 1-5' in lines[0]


def test_wilcoxon_runs_only_with_enough_pairs():
    """Synthetic in-memory sheet with 6 paired selections: the test is computed; with 5 it is not."""
    def sheet(pairs):
        blind, key, primaries = [], [], []
        for i in range(pairs):
            for arm, value in (('groq_only', 3), ('groq_rag', 3 + (i % 2) + 1)):
                anon = f'P{1000 + 2 * i + (arm == "groq_rag")}'
                row = {c: f'{anon} text' for c in build_rubric.CONTENT}
                blind.append({'anon_id': anon, **row, **{item: str(value) for item in build_rubric.RUBRIC}, 'comment': ''})
                rk = f'{anon}-key'
                key.append({'anon_id': anon, 'selection_id': f'SEL-{i}', 'arm': arm, 'request_key': rk,
                            'generation_id': 'g', 'raw_response_path': 'p', 'content_sha256': build_rubric.content_hash(row)})
                primaries.append({'request_key': rk, 'status': 'valid_stored', 'arm': arm, 'role': 'primary',
                                  'prompt_version': '2.2'})
        return blind, key, primaries
    assert score_rubric.summarise(*sheet(6))['paired_test']['test'] == 'Wilcoxon signed-rank (two-sided)'
    assert score_rubric.summarise(*sheet(5))['paired_test']['test'] is None
