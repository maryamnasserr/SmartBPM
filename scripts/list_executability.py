"""Phase 4 (READ-ONLY): trace-replay executability of every real recommendation in both databases.

    .\\.venv\\Scripts\\python.exe scripts/list_executability.py            # primary cohort, table
    .\\.venv\\Scripts\\python.exe scripts/list_executability.py --json     # same rows as JSON

For each non-MOCK recommendation in the production database (outputs/recommendations/recommendations.sqlite3)
and the evaluation database (outputs/eval/eval_recommendations.sqlite3), and for each proposed scenario, prints
id, database, latest review status, the mapping result (`map_to_operator`, approval ignored) and whether the
existing approval gate lets it run (`to_operator_spec`). Mapping follows docs/simulation/SIMULATION_PROTOCOL.md §6.

Databases are opened with SQLite `mode=ro` (no schema creation, no writes). The event log is read through the
hash-verified loader. Nothing is written; no AI call, no network, no ML partition is read.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from smartbpm.recommendation_repository import RecommendationRepository  # noqa: E402
from smartbpm.simulation.replay_cohort import PRIMARY, build_cohort  # noqa: E402
from smartbpm.simulation_interventions import approval_gate, map_to_operator, to_operator_spec  # noqa: E402

DATABASES = {'production': 'outputs/recommendations/recommendations.sqlite3',
             'evaluation': 'outputs/eval/eval_recommendations.sqlite3'}


class ReadOnlyRepository(RecommendationRepository):
    """Same decoding and review history as the repository, but opened `mode=ro` and without migrations."""
    def __init__(self, path):  # noqa: D107 - deliberately skips the parent's CREATE/ALTER statements
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(self.path)

    def connect(self):
        from contextlib import closing
        db = sqlite3.connect(f'file:{self.path.as_posix()}?mode=ro', uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        return closing(db)


def rows(root=ROOT, cohort=None):
    root = Path(root)
    cohort = cohort or build_cohort(PRIMARY, root=root)
    result, excluded = [], []
    for name, relative in DATABASES.items():
        for record in ReadOnlyRepository(root / relative).recommendations():
            if record['generation']['metadata']['mock']:
                excluded.append({'recommendation_id': record['recommendation_id'], 'database': name, 'reason': 'MOCK'})
                continue
            content = record['content']
            for scenario in content['proposed_scenarios']:
                mapped = map_to_operator(record, cohort, scenario['name'])
                spec = to_operator_spec(record, cohort, scenario['name'])
                result.append({
                    'recommendation_id': record['recommendation_id'], 'database': name,
                    'review_status': record['review_status'], 'reviewer': record['reviewer'] or None,
                    'approval_gate': approval_gate(record) or 'approved',
                    'intervention_type': content['intervention_type'],
                    'affected_activities': content['affected_activities'],
                    'scenario': scenario['name'], 'relative_change': scenario['relative_change'],
                    'mapping': ({'executable': True, 'operator': mapped['operator'], 'params': mapped['params'],
                                 'pool_cases': mapped['pool_cases']} if mapped['executable'] else
                                {'executable': False, 'reason': mapped['reason'],
                                 'pool_cases': mapped.get('pool_cases')}),
                    'runnable': spec['executable'],
                    'mapping_version': mapped['mapping_version'],
                })
    return {'cohort_id': cohort.definition.cohort_id, 'n_cases': cohort.manifest.n_cases,
            'rows': result, 'excluded': excluded}


def _describe(mapping):
    if not mapping['executable']:
        return f"not executable: {mapping['reason']}"
    p = mapping['params']
    text = f"O2 s={p['s']:g} on {p['target']}" if mapping['operator'] == 'O2' else \
        f"O1 r={p['r']:g} on {p['source']} -> {p['target']}"
    return f"{text} ({mapping['pool_cases']} cases)"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--json', action='store_true', help='print JSON instead of a table')
    args = parser.parse_args(argv)
    report = rows()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print(f"Cohort {report['cohort_id']} ({report['n_cases']} cases)")
    for row in report['rows']:
        print(' | '.join([row['recommendation_id'], row['database'], row['review_status'], row['approval_gate'],
                          f"{row['scenario']} {row['relative_change']:g}", _describe(row['mapping']),
                          'RUNNABLE' if row['runnable'] else 'not runnable']))
    units = report['rows']
    executable = sum(r['mapping']['executable'] for r in units)
    runnable = sum(r['runnable'] for r in units)
    print(f"Units: {len(units)} from {len({r['recommendation_id'] for r in units})} non-MOCK recommendations; "
          f"executable {executable}; executable and approved {runnable}")
    for item in report['excluded']:
        print(f"Excluded: {item['recommendation_id']} ({item['database']}, {item['reason']})")


if __name__ == '__main__':
    main()
