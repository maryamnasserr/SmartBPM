"""Optional `high_delay_transitions` evidence field (schema 1.1) and backward compatibility with 1.0 packages."""
from copy import deepcopy
import json
from pathlib import Path

import pandas as pd
import pytest

from smartbpm.process_mining import discover_transitions
from smartbpm.recommendation_evidence import (SCHEMA_VERSION, fingerprint, high_delay_summary, select_evidence,
                                              validate_package)

ROOT = Path(__file__).resolve().parents[1]
OLD_PACKAGES = ['outputs/reports/day13_15/verified_evidence.json', 'outputs/reports/day17_24/verified_evidence.json',
                'outputs/reports/day33/smartbpm_verified_evidence.json']


def toy_transitions():
    t0 = pd.Timestamp('2020-01-01T00:00:00Z')
    rows = [(f'CASE-{i}', a, t0 + pd.Timedelta(hours=h)) for i in range(40) for a, h in (('A', 0), ('B', 1 + i % 3), ('C', 10))]
    frame = pd.DataFrame(rows, columns=['case:concept:name', 'concept:name', 'time:timestamp'])
    frame['org:resource'] = 'SYSTEM'
    frame['_source_order'] = range(len(frame))
    return discover_transitions(frame)[0]


def rehash(package):
    package = {k: v for k, v in package.items() if k != 'package_id'}
    package['package_id'] = fingerprint(package)
    return package


@pytest.mark.parametrize('path', OLD_PACKAGES)
def test_old_saved_1_0_packages_still_validate(path):
    package = json.loads((ROOT / path).read_text(encoding='utf-8'))
    assert package['schema_version'] == '1.0' and 'high_delay_transitions' not in package
    assert validate_package(package) == package


def test_new_field_requires_schema_1_1():
    old = json.loads((ROOT / OLD_PACKAGES[0]).read_text(encoding='utf-8'))
    upgraded = rehash(dict(deepcopy(old), schema_version=SCHEMA_VERSION, high_delay_transitions=high_delay_summary(toy_transitions())))
    assert SCHEMA_VERSION == '1.1' and validate_package(upgraded)['high_delay_transitions']['top_n'] == 10
    mislabelled = rehash(dict(deepcopy(upgraded), schema_version='1.0'))
    with pytest.raises(ValueError, match='schema'):
        validate_package(mislabelled)
    broken = deepcopy(upgraded)
    broken['high_delay_transitions']['transitions'][0]['case_ids'] = ['CASE-1']
    with pytest.raises(ValueError, match='schema'):
        validate_package(rehash(broken))


def test_summary_contains_only_aggregates():
    summary = high_delay_summary(toy_transitions())
    assert summary['ranking'] == 'total_delay_hours' and summary['min_frequency'] == 30
    first = summary['transitions'][0]
    assert set(first) == {'transition', 'source', 'target', 'frequency', 'cases', 'mean_hours', 'median_hours',
                          'p95_hours', 'total_delay_hours', 'delay_share_pct'}
    # i % 3 over 40 cases gives 14/13/13 cases with A -> B gaps 1/2/3 h and B -> C gaps 9/8/7 h:
    # B -> C = 9*14 + 8*13 + 7*13 = 321 h; A -> B = 79 h; every case spans 10 h, total 400 h.
    assert first['transition'] == 'B → C' and first['frequency'] == 40 and first['cases'] == 40
    assert first['total_delay_hours'] == pytest.approx(321) and first['delay_share_pct'] == pytest.approx(100 * 321 / 400)
    assert 'CASE-' not in json.dumps(summary)


def test_select_evidence_keeps_the_field():
    old = json.loads((ROOT / OLD_PACKAGES[0]).read_text(encoding='utf-8'))
    package = rehash(dict(deepcopy(old), schema_version='1.1', high_delay_transitions=high_delay_summary(toy_transitions())))
    chosen = select_evidence(package, [package['evidence'][0]['evidence_id']])
    assert chosen['high_delay_transitions'] == package['high_delay_transitions']


@pytest.mark.integration
def test_real_retrieve_adds_top10_high_delay_transitions():
    if not (ROOT / 'data/processed/domestic_declarations_cleaned.parquet').exists():
        pytest.skip('Local dataset unavailable')
    from smartbpm.recommendation_evidence import retrieve
    package = retrieve(ROOT, include_ml=False)
    assert package['schema_version'] == '1.1'
    rows = package['high_delay_transitions']['transitions']
    assert len(rows) == 10 and rows[0]['transition'] == 'Request Payment → Payment Handled'
    assert [r['total_delay_hours'] for r in rows] == sorted((r['total_delay_hours'] for r in rows), reverse=True)
    # Evidence items (and therefore their content-addressed IDs) are unchanged by the new field.
    assert {e['kind'] for e in package['evidence']} == {'historical_summary', 'repetition', 'observed_gap', 'variant'}
