"""Path-scenario runs A–D of the 'Current vs AI-recommended process' page, headless and reproducible.

    .\\.venv\\Scripts\\python.exe scripts/run_path_scenarios.py              # all four runs
    .\\.venv\\Scripts\\python.exe scripts/run_path_scenarios.py --only C D   # selected runs

Uses exactly the functions the page uses: `select_cases` (page seed), `replay_units` + the approval gate,
`run_recommended_replay` (bootstrap seed 51001, 1,000 replications), the `replay_breakdown` helpers and the same
four-label verdict, plus the verdict on all recorded declarations for subset runs. Recommendation stores are read
from a temporary COPY (`read_only_records`), so the store files are never opened; their SHA-256 is checked before
and after. No AI provider is called, no ML partition is read. Output folders are overwritten:

    outputs/reports/final/simulation_paths/<run>/{per_path.csv, before_after_kpis.csv, path_changes.csv,
                                                  run_metadata.json}
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from smartbpm import ui_comparative as page                                                      # noqa: E402
from smartbpm.scenario_service import read_only_records, replay_interventions, replay_units, run_recommended_replay  # noqa: E402,E501
from smartbpm.simulation import replay_breakdown as bd                                           # noqa: E402
from smartbpm.simulation import replay_store as store                                            # noqa: E402
from smartbpm.simulation.replay_cohort import PRIMARY, SAMPLE_SEED, build_cohort, load_verified_events  # noqa: E402
from smartbpm.simulation.replay_evaluation import (BOOTSTRAP_REPLICATIONS, BOOTSTRAP_SEED,       # noqa: E402
                                                   is_primary_cohort)
from smartbpm.simulation.replay_selection import select_cases, variant_catalogue                 # noqa: E402

OUT = 'outputs/reports/final/simulation_paths'
STORES = {'evaluation': 'outputs/eval/eval_recommendations.sqlite3',
          'production': 'outputs/recommendations/recommendations.sqlite3'}
RUNS = {'A': ('A_eval_all_paths', 'evaluation', 'All paths'),
        'B': ('B_eval_top5_paths', 'evaluation', '5 most common paths'),
        'C': ('C_prod_rework_paths', 'production', 'Paths with rework'),
        'D': ('D_prod_all_paths', 'production', 'All paths')}


class ReadOnlyStore:
    """Repository interface over the records of a temporary copy of a store (the original is never opened)."""

    def __init__(self, path):
        self.path = Path(path)
        self.records = read_only_records(self.path)

    def recommendations(self):
        return self.records


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_one(root, name, store_name, pick, population, catalogue):
    repository = ReadOnlyStore(root / STORES[store_name])
    variants = bd.quick_picks(catalogue)[pick]
    cohort = select_cases(population, sorted(variants), None, SAMPLE_SEED)          # page: _selection(...)
    items = replay_units(repository, cohort)
    approved, blocked = page.approval_tables(items)
    selections = {}
    for item in items:                                                               # page default: apply all
        units = [u for u in item['units'] if u['executable']]
        if units:
            selections[item['record']['recommendation_id']] = units[0]['scenario']
    role, _ = page.store_role(root, repository)
    result = store.jsonable(run_recommended_replay(repository, cohort, selections,
                                                   replications=BOOTSTRAP_REPLICATIONS, seed=BOOTSTRAP_SEED))
    interventions = replay_interventions(repository, cohort, selections)
    baseline, improved = bd.arm_traces(cohort, interventions)
    verdict = bd.recommendation_verdict(result['comparison'])
    if is_primary_cohort(cohort):
        full_verdict, full_cases = verdict, cohort.manifest.n_cases
    else:
        full = store.jsonable(bd.full_log_comparison(repository, population, catalogue, selections,
                                                     replications=BOOTSTRAP_REPLICATIONS, seed=BOOTSTRAP_SEED))
        full_verdict, full_cases = bd.recommendation_verdict(full['comparison']), full['cohort']['n_cases']
    kpis = bd.kpi_table(result['comparison']).assign(Verdict=verdict['label'],
                                                     **{'Verdict on all declarations': full_verdict['label']})
    paths = bd.per_path(result['per_variant'], catalogue)
    weighted = bd.weighted_estimate(result['per_variant'], catalogue, population.manifest.n_cases)
    changes = bd.path_changes(baseline, improved, catalogue)
    folder = root / OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    paths.to_csv(folder / 'per_path.csv', index=False)
    kpis.to_csv(folder / 'before_after_kpis.csv', index=False)
    changes.to_csv(folder / 'path_changes.csv', index=False)
    records = {r['recommendation_id']: r for r in repository.records}
    operators = {i.recommendation_id: i.operator.describe() for i in interventions}
    meta = {
        'run': name, 'created_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'script': 'scripts/run_path_scenarios.py',
        'page': 'Simulation & Comparison / Current vs AI-recommended process (headless, same functions)',
        'recommendation_store': {'file': STORES[store_name], 'role': role, 'read': 'temporary copy (read-only)'},
        'quick_pick': pick, 'selected_paths': sorted(variants), 'case_selection': 'all cases on these paths',
        'coverage': bd.coverage(cohort, population), 'case_ids_sha256': cohort.manifest.case_ids_sha256,
        'source_sha256': population.manifest.source_sha256, 'primary_cohort': is_primary_cohort(cohort),
        'applied_recommendations': [{'recommendation_id': rid, 'scenario': scenario,
                                     'reviewer': records[rid].get('reviewer'),
                                     'review_note': records[rid].get('review_notes'), 'operator': operators[rid]}
                                    for rid, scenario in sorted(selections.items())],
        'approved_table': approved.to_dict('records'), 'not_applied': blocked.to_dict('records'),
        'seeds': {'sample': SAMPLE_SEED, 'bootstrap': BOOTSTRAP_SEED,
                  'o2_selection': sorted({i.operator.seed for i in interventions if hasattr(i.operator, 'seed')})},
        'bootstrap_replications': BOOTSTRAP_REPLICATIONS,
        'verdict': verdict, 'verdict_all_declarations': {**full_verdict, 'n_cases': full_cases,
                                                         'note': bd.FULL_LOG_NOTE},
        'protocol_verdict': result.get('verdict'), 'weighted_estimate': weighted,
        'combined_effect': result['combined_effect'],
        'checks_passed': f"{sum(bool(c['passed']) for c in result['checks'])} of {len(result['checks'])}",
        'breakdown_version': bd.BREAKDOWN_VERSION,
    }
    (folder / 'run_metadata.json').write_text(json.dumps(store.jsonable(meta), indent=2, ensure_ascii=False),
                                              encoding='utf-8')
    return meta


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--only', nargs='+', choices=sorted(RUNS), default=sorted(RUNS))
    args = parser.parse_args(argv)
    root = Path(root)
    hashes = {name: sha256(root / path) for name, path in STORES.items()}
    events, provenance = load_verified_events(root)
    population = build_cohort(PRIMARY, events=events, provenance=provenance)
    catalogue = variant_catalogue(population)
    results = {}
    for letter in args.only:
        name, store_name, pick = RUNS[letter]
        meta = run_one(root, name, store_name, pick, population, catalogue)
        results[letter] = meta
        print(f"{name}: {meta['verdict']['label']} (all declarations: {meta['verdict_all_declarations']['label']}); "
              f"checks {meta['checks_passed']}; {root / OUT / name}")
    after = {name: sha256(root / path) for name, path in STORES.items()}
    if after != hashes:
        raise SystemExit('A recommendation store changed during the run')
    print('Recommendation stores unchanged (SHA-256 verified).')
    return results


if __name__ == '__main__':
    main()
