"""Phase 2: build the protocol cohorts and replay the baseline arm -> outputs/reports/final/simulation/.

    .\\.venv\\Scripts\\python.exe scripts/run_baseline_replay.py              # writes if missing or unchanged
    .\\.venv\\Scripts\\python.exe scripts/run_baseline_replay.py --overwrite  # replace changed files

Writes cohort_manifest.json and baseline_kpis.json for the primary, secondary A and secondary B cohorts
(docs/simulation/SIMULATION_PROTOCOL.md §2-§4). Reads only the hash-verified cleaned log and the saved ML split
METADATA (for the secondary-B cut-off). No scenario, no AI, no network. Protected data/model hashes are checked
before and after. Outputs contain no timestamps of the run, so a rerun reproduces them byte for byte.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from smartbpm.simulation.common import protected_hashes, write_json  # noqa: E402
from smartbpm.simulation.replay_cohort import (PROTOCOL_PATH, PROTOCOL_VERSION, build_cohort,  # noqa: E402
                                              load_verified_events, protocol_cohorts)
from smartbpm.simulation.replay_metrics import compute_kpis  # noqa: E402
from smartbpm.simulation.trace_replay import REPLAY_VERSION, replay  # noqa: E402

OUT = Path('outputs/reports/final/simulation')
LITTLE_TOLERANCE = 1e-9


def run(root=ROOT):
    root = Path(root)
    before = protected_hashes(root)
    events, provenance = load_verified_events(root)
    manifests, kpis = [], {}
    for definition in protocol_cohorts(root):
        cohort = build_cohort(definition, events=events, provenance=provenance)
        result = compute_kpis(replay(cohort))
        error = result['wip']['relative_error']
        if error is None or error >= LITTLE_TOLERANCE:
            raise RuntimeError(f'Little\'s law check failed for {definition.cohort_id}: {error}')
        manifests.append(cohort.manifest.to_dict())
        kpis[definition.cohort_id] = result
    if protected_hashes(root) != before:
        raise RuntimeError('Protected data or model files changed during the baseline replay')
    header = {'protocol_path': PROTOCOL_PATH, 'protocol_version': PROTOCOL_VERSION, 'replay_version': REPLAY_VERSION,
              'arm': 'baseline (every case exactly as recorded)', 'source': provenance}
    return ({**header, 'cohorts': manifests},
            {**header, 'fidelity': {'littles_law_tolerance': LITTLE_TOLERANCE, 'protected_hashes_unchanged': True},
             'cohorts': kpis})


def _write(path, value, overwrite):
    if path.exists() and not overwrite:
        if json.loads(path.read_text(encoding='utf-8')) == json.loads(json.dumps(value)):
            return 'unchanged'
        raise SystemExit(f'{path} exists with different content; rerun with --overwrite')
    write_json(path, value)
    return 'written'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args(argv)
    manifest, kpis = run(args.root)
    out = args.root / OUT
    for name, value in (('cohort_manifest.json', manifest), ('baseline_kpis.json', kpis)):
        print(f'{_write(out / name, value, args.overwrite)}: {(OUT / name).as_posix()}')
    for cohort_id, result in kpis['cohorts'].items():
        print(f"{cohort_id}: n={result['n_cases']}, mean={result['cycle_time_mean_days']:.4f} d, "
              f"median={result['cycle_time_median_days']:.4f} d, long-running={result['share_long_running']:.4f}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
