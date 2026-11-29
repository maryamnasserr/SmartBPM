"""Fixed case cohorts for counterfactual trace replay (docs/simulation/SIMULATION_PROTOCOL.md §2).

A cohort is a set of recorded cases from the hash-verified cleaned log, in the canonical order
(case id, UTC timestamp, `_source_order`). Variants are used to describe the cohort and to stratify
an optional sample; they never decide which cases belong to the cohort.
"""
from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from smartbpm.business_view import ACTIVITY_LABELS, ACTIVITY_STAGE, path_group
from smartbpm.dashboard import C
from smartbpm.exploration import describe_process
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.common import file_hash
from smartbpm.simulation.replay_parameters import PROTOCOL_VERSION, SAMPLE_SEED  # noqa: F401 (re-exported)

PROTOCOL_PATH = 'docs/simulation/SIMULATION_PROTOCOL.md'
COHORT_CODE_VERSION = 'replay-cohort-1.0'
SOURCE = 'data/processed/domestic_declarations_cleaned.parquet'
SPLIT_METADATA = 'outputs/reports/day7_8_split_summary.json'
COMPLETION_ACTIVITY = 'Payment Handled'
RARE_VARIANT_MIN_CASES = 10
RARE_VARIANT_ID = 'RARE'
TRACE_COLUMNS = ['case_id', 'pos', 'activity', 'resource', 'ts', 'gap_hours', 'variant_id', 'variant_pooled',
                 'path_group', 'start_ts', 'is_complete', 'design_weight']


@dataclass(frozen=True)
class CohortDefinition:
    cohort_id: str
    description: str
    completed_only: bool = False
    start_on_or_after: str | None = None  # ISO-8601 timestamp with offset; compared with each case's first event
    cutoff_source: str | None = None


@dataclass(frozen=True)
class CohortManifest:
    cohort_id: str
    definition: dict
    n_cases: int
    n_events: int
    case_ids_sha256: str
    source_sha256: str
    raw_source_sha256: str | None
    protocol_path: str = PROTOCOL_PATH
    protocol_version: str = PROTOCOL_VERSION
    code_version: str = COHORT_CODE_VERSION
    n_variants: int = 0
    n_rare_variants: int = 0
    n_cases_in_rare_variants: int = 0
    sample: dict | None = None

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Cohort:
    definition: CohortDefinition
    traces: pd.DataFrame = field(repr=False)
    variants: pd.DataFrame = field(repr=False)
    manifest: CohortManifest


PRIMARY = CohortDefinition('primary', 'All cases of the hash-verified cleaned log')
SECONDARY_A = CohortDefinition('secondary_a_completed',
                               f'Completed cases: last activity is "{COMPLETION_ACTIVITY}"', completed_only=True)


def temporal_cutoff(root):
    """Secondary-B cut-off: ML `validation_start`, read from saved split METADATA only (no partition rows)."""
    metadata = json.loads((Path(root) / SPLIT_METADATA).read_text(encoding='utf-8'))
    return metadata['validation_start']


def secondary_b(root):
    cutoff = temporal_cutoff(root)
    return CohortDefinition('secondary_b_temporal', f'Cases whose first event is on/after {cutoff}',
                            start_on_or_after=cutoff, cutoff_source=f'{SPLIT_METADATA}:validation_start')


def protocol_cohorts(root):
    return [PRIMARY, SECONDARY_A, secondary_b(root)]


def case_ids_sha256(case_ids):
    """sha256 of the newline-joined, ordered case-id list."""
    return hashlib.sha256('\n'.join(map(str, case_ids)).encode('utf-8')).hexdigest()


def load_verified_events(root):
    """Existing hash-verified loader (cleaned parquet, preprocessing report and raw XES must agree)."""
    from smartbpm.simulation.repeat_scenario import load_scope
    return load_scope(root, 'full_log', file_hash(Path(root) / SOURCE))


def _select_cases(events, definition):
    grouped = events.groupby(C.case, sort=True)
    keep = pd.Series(True, index=grouped.size().index)
    if definition.completed_only:
        keep &= grouped[C.activity].last().eq(COMPLETION_ACTIVITY)
    if definition.start_on_or_after is not None:
        cutoff = pd.Timestamp(definition.start_on_or_after)
        if cutoff.tzinfo is None:
            raise ValueError('Cohort cut-off must carry a UTC offset')
        keep &= grouped[C.timestamp].first().ge(cutoff.tz_convert('UTC'))
    ids = keep.index[keep]
    return events.loc[events[C.case].isin(ids)].reset_index(drop=True)


def _path_groups(sequences):
    """Plain-language path groups where every label is known (real log); otherwise missing."""
    labels = set().union(*map(set, sequences))
    if not labels <= (set(ACTIVITY_LABELS) & set(ACTIVITY_STAGE)):
        return pd.Series(pd.NA, index=sequences.index, dtype=object)
    counts = sequences.value_counts().to_dict()
    return sequences.map(lambda s: path_group(s, counts))


def build_cohort(definition, *, root=None, events=None, provenance=None, rare_below=RARE_VARIANT_MIN_CASES):
    """Return the cohort trace table and manifest.

    With `events=None` the log is read through the existing hash-verified loader under `root`.
    Synthetic tests pass `events` (and optionally `provenance`) directly.
    """
    if events is None:
        if root is None:
            raise ValueError('Either root or events is required')
        events, provenance = load_verified_events(root)
    provenance = provenance or {}
    frame = _select_cases(ordered_events(events), definition)
    if frame.empty:
        raise ValueError(f'Cohort {definition.cohort_id} is empty')
    _, tables = describe_process(frame)  # same variant ids (V0001…) as the Day 2 process analysis
    cases = tables['case_summary'].set_index(C.case)
    variants = tables['process_variants'][['variant_id', 'sequence', 'case_count', 'case_share']].copy()
    variants['pooled_id'] = np.where(variants.case_count.lt(rare_below), RARE_VARIANT_ID, variants.variant_id)

    grouped = frame.groupby(C.case, sort=True)
    sequences = grouped[C.activity].agg(tuple)
    ts = frame[C.timestamp]
    previous = grouped[C.timestamp].shift()
    start = grouped[C.timestamp].transform('first')
    pooled = dict(zip(variants.variant_id, variants.pooled_id))
    case = frame[C.case]
    traces = pd.DataFrame({
        'case_id': case.astype(str).to_numpy(),
        'pos': (grouped.cumcount() + 1).astype('int64').to_numpy(),
        'activity': frame[C.activity].astype(str).to_numpy(),
        'resource': (frame[C.resource].astype(object).to_numpy() if C.resource in frame else None),
        'ts': ts.to_numpy(),
        'gap_hours': ((ts - previous).dt.total_seconds() / 3600).to_numpy(),
        'variant_id': case.map(cases.variant_id).to_numpy(),
        'path_group': case.map(_path_groups(sequences)).to_numpy(),
        'start_ts': start.to_numpy(),
        'is_complete': case.map(grouped[C.activity].last().eq(COMPLETION_ACTIVITY)).astype(bool).to_numpy(),
        'design_weight': 1.0,
    })
    traces['ts'] = pd.to_datetime(traces.ts, utc=True).dt.as_unit('ns')
    traces['start_ts'] = pd.to_datetime(traces.start_ts, utc=True).dt.as_unit('ns')
    traces['variant_pooled'] = traces.variant_id.map(pooled)
    traces = traces[TRACE_COLUMNS]

    ids = sequences.index.astype(str).tolist()
    rare = variants.pooled_id.eq(RARE_VARIANT_ID)
    manifest = CohortManifest(
        cohort_id=definition.cohort_id, definition=asdict(definition), n_cases=len(ids), n_events=len(traces),
        case_ids_sha256=case_ids_sha256(ids), source_sha256=provenance.get('dataset_sha256', 'synthetic'),
        raw_source_sha256=provenance.get('source_sha256'), n_variants=len(variants),
        n_rare_variants=int(rare.sum()), n_cases_in_rare_variants=int(variants.loc[rare, 'case_count'].sum()))
    return Cohort(definition, traces, variants.reset_index(drop=True), manifest)


def stratified_sample(cohort, fraction, seed=SAMPLE_SEED):
    """Proportional stratified sample by pooled variant; design weight w_h = N_h / n_h (at least one per stratum)."""
    if not 0 < fraction <= 1:
        raise ValueError('Sample fraction must be in (0, 1]')
    cases = cohort.traces.drop_duplicates('case_id')[['case_id', 'variant_pooled']]
    rng = np.random.default_rng(seed)
    chosen, weights = [], {}
    for stratum, group in sorted(cases.groupby('variant_pooled'), key=lambda item: item[0]):
        ids = np.sort(group.case_id.to_numpy())
        size = max(1, int(round(fraction * len(ids))))
        picked = np.sort(rng.choice(ids, size=size, replace=False))
        chosen.extend(picked)
        weights.update(dict.fromkeys(picked, len(ids) / size))
    traces = cohort.traces.loc[cohort.traces.case_id.isin(chosen)].copy()
    traces['design_weight'] = traces.case_id.map(weights).astype(float)
    traces = traces.reset_index(drop=True)
    ids = traces.case_id.drop_duplicates().tolist()
    sample = {'method': 'proportional stratified by pooled variant', 'fraction': fraction, 'seed': seed,
              'population_cases': cohort.manifest.n_cases, 'population_case_ids_sha256': cohort.manifest.case_ids_sha256}
    fields = cohort.manifest.to_dict() | {'n_cases': len(ids), 'n_events': len(traces),
                                          'case_ids_sha256': case_ids_sha256(ids), 'sample': sample}
    return Cohort(cohort.definition, traces, cohort.variants, CohortManifest(**fields))
