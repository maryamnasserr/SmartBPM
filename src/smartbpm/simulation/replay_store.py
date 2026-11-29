"""File-based persistence for comparative what-if experiments (no database).

Layout under `outputs/simulations/comparative/` (git-ignored, reproducible from the code and the log):

    cohorts/<cohort_key>/cohort_manifest.json     selection definition, variants, seed, case-id hash, provenance
    cohorts/<cohort_key>/selected_cases.csv       one row per selected case (id, variant, recorded span)
    cohorts/<cohort_key>/baseline.json            current-process result (KPIs, checks, parameters)
    <category>/<kind>/<key>/<run_id>/config.json  experiment metadata (see `_metadata`)
    <category>/<kind>/<key>/<run_id>/result.json  experiment result

- `category` is `primary` (all recorded cases AND approved recommendations from the production store) or
  `exploratory` (anything else: variant selections, other stores, sensitivity, lever comparison, ranking, checks).
- `kind` is the experiment type (`KINDS`). `key` is a content hash of everything that determines the result, so an
  identical configuration is reloaded instead of rerun; a re-review of a recommendation gives a new key.
- Every run gets its own write-once `run_id` folder (`<5-digit run number>-<UTC time>-<random>`): earlier runs are
  never overwritten. Loading returns the highest run number, i.e. the newest.
- The cohort files are written once per cohort key and referenced by every experiment on that cohort.

`SMARTBPM_COMPARATIVE_STORE` overrides the folder (tests use a temporary one). All access goes through this module,
so another backend (for example a database) could replace it without touching the simulation or the page.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import uuid
from datetime import datetime, timezone

import numpy as np

from smartbpm.io_utils import digest
from smartbpm.simulation import replay_parameters
from smartbpm.simulation.common import write_json
from smartbpm.simulation.replay_evaluation import EVALUATION_VERSION
from smartbpm.simulation.replay_selection import SELECTION_VERSION, selected_case_table
from smartbpm.simulation.trace_replay import REPLAY_VERSION

STORE_DIR = 'outputs/simulations/comparative'
STORE_VERSION = 'comparative-store-2.0'
VERSIONS = {'store': STORE_VERSION, 'replay': REPLAY_VERSION, 'evaluation': EVALUATION_VERSION,
            'selection': SELECTION_VERSION}
CATEGORIES = ('primary', 'exploratory')
KINDS = ('comparison', 'sensitivity', 'lever_comparison', 'lever_ranking', 'later_period')


def jsonable(value):
    """Plain JSON types; NaN/inf become None (`write_json` refuses NaN)."""
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if math.isfinite(value) else None
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return value


def _key(payload):
    return digest(jsonable(payload))[:20]


def cohort_key(manifest):
    return _key({'versions': VERSIONS, 'case_ids_sha256': manifest['case_ids_sha256'],
                 'source_sha256': manifest['source_sha256'], 'sample': manifest.get('sample')})


def experiment_key(kind, payload):
    """Content key of one experiment configuration (kind + everything that determines its result)."""
    if kind not in KINDS:
        raise ValueError(f'Unknown experiment kind {kind!r}')
    return _key({'versions': VERSIONS, 'kind': kind, 'payload': payload,
                 'parameters': replay_parameters.metadata()})


def store_dir(root):
    return Path(os.environ.get('SMARTBPM_COMPARATIVE_STORE') or Path(root) / STORE_DIR)


def _safe(part):
    if not isinstance(part, str) or not part.replace('-', '').isalnum():
        raise ValueError('Invalid storage key')
    return part


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def code_version(root):
    """Git commit of the working tree (and whether it has uncommitted changes); None outside a repository."""
    try:
        commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True,
                                timeout=10, check=True).stdout.strip()
        dirty = subprocess.run(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=root,
                               capture_output=True, text=True, timeout=10, check=True).stdout.strip() != ''
        return {'git_commit': commit, 'uncommitted_changes': dirty}
    except (OSError, subprocess.SubprocessError):
        return {'git_commit': None, 'uncommitted_changes': None}


# --- cohort and baseline --------------------------------------------------------------------------------------------
def ensure_cohort(root, cohort):
    """Write the cohort manifest and case list once per cohort key; return (key, relative case-file path)."""
    key = cohort_key(cohort.manifest.to_dict())
    folder = store_dir(root) / 'cohorts' / _safe(key)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / 'cohort_manifest.json').exists():
        write_json(folder / 'cohort_manifest.json', jsonable({'key': key, 'versions': VERSIONS,
                                                              'manifest': cohort.manifest.to_dict()}))
    if not (folder / 'selected_cases.csv').exists():
        temporary = folder / 'selected_cases.csv.tmp'
        selected_case_table(cohort).to_csv(temporary, index=False)
        temporary.replace(folder / 'selected_cases.csv')
    return key, f'cohorts/{key}/selected_cases.csv'


def save_baseline(root, cohort, result):
    """Save the current-process result once per cohort (identical configuration = identical result)."""
    key, _ = ensure_cohort(root, cohort)
    path = store_dir(root) / 'cohorts' / key / 'baseline.json'
    if load_baseline(root, cohort) is None:
        write_json(path, jsonable({'key': key, 'saved_at': _now(), 'code': code_version(root), **result}))
    return key


def load_baseline(root, cohort):
    """Saved baseline for this exact cohort, or None (missing, unreadable or a different configuration)."""
    key = cohort_key(cohort.manifest.to_dict())
    saved = _read(store_dir(root) / 'cohorts' / _safe(key) / 'baseline.json')
    if not saved or saved.get('key') != key or saved.get('cohort', {}).get('case_ids_sha256') \
            != cohort.manifest.case_ids_sha256:
        return None
    return saved


# --- experiments ----------------------------------------------------------------------------------------------------
def _metadata(root, category, kind, key, run_id, cohort, config):
    manifest = cohort.manifest.to_dict()
    cohort_id, case_file = ensure_cohort(root, cohort)
    return {'experiment_id': f'{kind}-{key}-{run_id}', 'category': category, 'kind': kind, 'key': key,
            'run_id': run_id, 'saved_at': _now(), 'versions': VERSIONS, 'code': code_version(root),
            'protocol_version': replay_parameters.PROTOCOL_VERSION,
            'provisional_parameters': replay_parameters.metadata(),
            'cohort': {'cohort_key': cohort_id, 'case_file': case_file, 'cohort_id': manifest['cohort_id'],
                       'definition': manifest['definition'], 'n_cases': manifest['n_cases'],
                       'case_ids_sha256': manifest['case_ids_sha256'], 'source_sha256': manifest['source_sha256'],
                       'sample': manifest.get('sample')},
            **config}


def save_experiment(root, category, kind, key, cohort, config, result):
    """Write a new run folder (never overwrites); return its metadata."""
    if category not in CATEGORIES:
        raise ValueError(f'Unknown category {category!r}')
    if kind not in KINDS:
        raise ValueError(f'Unknown experiment kind {kind!r}')
    parent = store_dir(root) / category / kind / _safe(key)
    parent.mkdir(parents=True, exist_ok=True)
    sequence = len([p for p in parent.iterdir() if p.is_dir()]) + 1
    while True:   # the run number orders runs exactly; creating the folder claims it atomically
        run_id = (f'{sequence:05d}-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-'
                  + uuid.uuid4().hex[:8])
        if not any(p.name.startswith(f'{sequence:05d}-') for p in parent.iterdir()):
            try:
                (parent / run_id).mkdir()
                break
            except FileExistsError:
                pass
        sequence += 1
    folder = parent / run_id
    metadata = jsonable(_metadata(root, category, kind, key, run_id, cohort, config))
    write_json(folder / 'result.json', jsonable({'experiment_id': metadata['experiment_id'], **result}))
    write_json(folder / 'config.json', metadata)   # written last: a run folder without it is ignored
    return metadata


def load_experiment(root, category, kind, key):
    """Newest complete run for this configuration, as {'config', 'result'}, or None."""
    folder = store_dir(root) / category / kind / _safe(key)
    for run in sorted(folder.iterdir(), reverse=True) if folder.is_dir() else []:
        config, result = _read(run / 'config.json'), _read(run / 'result.json')
        if config and result and config.get('key') == key and config.get('versions') == VERSIONS \
                and result.get('experiment_id') == config.get('experiment_id'):
            return {'config': config, 'result': result}
    return None


def list_experiments(root):
    """Every saved run (summary fields), newest first."""
    rows = []
    base = store_dir(root)
    for category in CATEGORIES:
        for path in (base / category).glob('*/*/*/config.json') if (base / category).exists() else []:
            config = _read(path)
            if config and config.get('versions') == VERSIONS:
                rows.append({'saved_at': config.get('saved_at'), 'category': category, 'kind': config.get('kind'),
                             'experiment_id': config.get('experiment_id'), 'cases': config['cohort']['n_cases'],
                             'labels': '; '.join(config.get('labels', []))})
    return sorted(rows, key=lambda r: (r['saved_at'] or '', r['experiment_id'] or ''), reverse=True)
