"""Process-variant catalogue and reproducible case selection for the comparative what-if page.

The population is a protocol cohort (`replay_cohort.build_cohort`, normally `PRIMARY`). Variant ids (V0001 …) are
the population's ids, ranked by case count, so they do not change when a user selects a subset.

Selection is a simple random sample WITHOUT replacement inside each chosen variant. Each variant has its own random
stream, keyed by (seed, sha256 of the variant's activity sequence), so:
- the same configuration always selects the same case ids;
- adding or removing another variant never changes the cases picked for this one;
- case ids, activity sequences and timestamps are the recorded ones (rows are copied, never altered).

A selection that oversamples small variants is NOT representative of the whole log. KPIs then describe the selected
cases only (`design_weight` = 1); the manifest records how they were chosen. Choosing every case of every variant
reproduces the population cohort exactly (same case-id hash).
"""
import hashlib
import json

import numpy as np
import pandas as pd

from smartbpm.business_view import activity_label
from smartbpm.simulation.replay_cohort import (SAMPLE_SEED, Cohort, CohortDefinition, CohortManifest,
                                               case_ids_sha256)

SELECTION_VERSION = 'replay-selection-1.0'
SELECTION_COHORT_ID = 'variant_selection'
MAX_SEED = 2**32 - 1


def _sequence(text):
    return tuple(json.loads(text)) if isinstance(text, str) else tuple(text)


def _plain(activity):
    try:
        return activity_label(activity)
    except (KeyError, ValueError):
        return str(activity)


def plain_path(sequence, limit=None):
    """'Submitted by employee → Approved by administration → …' (business labels, raw names as fallback)."""
    steps = [_plain(a) for a in _sequence(sequence)]
    if limit and len(steps) > limit:
        steps = steps[:limit - 1] + [f'… (+{len(steps) - limit + 1} more)']
    return ' → '.join(steps)


def variant_catalogue(cohort):
    """One row per variant of the population: id, pooled id, cases, share, steps, path, repeats, historical days.

    `mean_days` / `median_days` are recorded first-to-last spans of that variant's cases (historical, not simulated).
    """
    traces = cohort.traces
    cases = traces.groupby('case_id', sort=True).agg(variant_id=('variant_id', 'first'),
                                                     start=('ts', 'first'), end=('ts', 'last'))
    cases['days'] = (cases.end - cases.start).dt.total_seconds() / 86_400
    spans = cases.groupby('variant_id').days.agg(['mean', 'median'])
    table = cohort.variants[['variant_id', 'pooled_id', 'sequence', 'case_count', 'case_share']].copy()
    sequences = table.sequence.map(_sequence)
    table['n_steps'] = sequences.map(len).astype(int)
    table['has_repeat'] = sequences.map(lambda s: len(set(s)) < len(s))
    table['path'] = sequences.map(plain_path)
    table['mean_days'] = table.variant_id.map(spans['mean'])
    table['median_days'] = table.variant_id.map(spans['median'])
    return table.reset_index(drop=True)


def _variant_stream(seed, sequence):
    key = int.from_bytes(hashlib.sha256(json.dumps(list(_sequence(sequence))).encode('utf-8')).digest()[:8], 'big')
    return np.random.default_rng(np.random.SeedSequence([seed, key]))


def _check(variant_ids, cases_per_variant, seed, known):
    if isinstance(variant_ids, str) or not variant_ids:
        raise ValueError('Select at least one process variant')
    unknown = sorted(set(variant_ids) - set(known))
    if unknown:
        raise ValueError(f'Unknown process variant(s): {unknown}')
    if len(set(variant_ids)) != len(variant_ids):
        raise ValueError('Each process variant can be selected only once')
    if cases_per_variant is not None and (type(cases_per_variant) is not int or cases_per_variant < 1):
        raise ValueError('Cases per variant must be a whole number of at least 1 (or None for all cases)')
    if type(seed) is not int or not 0 <= seed <= MAX_SEED:
        raise ValueError(f'Use a whole-number seed between 0 and {MAX_SEED}')


def select_cases(cohort, variant_ids, cases_per_variant=None, seed=SAMPLE_SEED):
    """Return a `Cohort` with the selected cases of `cohort` (rows copied unchanged, `design_weight` = 1).

    `cases_per_variant=None` keeps every case of each selected variant; otherwise at most that many cases are drawn
    per variant (all of them when the variant is smaller). Raises ValueError for invalid input.
    """
    variants = cohort.variants.set_index('variant_id')
    _check(list(variant_ids), cases_per_variant, seed, variants.index)
    cases = cohort.traces.drop_duplicates('case_id')[['case_id', 'variant_id']]
    by_variant = {v: np.sort(g.case_id.to_numpy()) for v, g in cases.groupby('variant_id', sort=True)}
    chosen, rows = [], []
    for variant in sorted(variant_ids):
        ids = by_variant.get(variant, np.array([], dtype=object))
        if cases_per_variant is None or cases_per_variant >= len(ids):
            picked = ids
        else:
            picked = np.sort(_variant_stream(seed, variants.loc[variant, 'sequence'])
                             .choice(ids, size=cases_per_variant, replace=False))
        chosen.extend(picked.tolist())
        rows.append({'variant_id': variant, 'population_cases': int(len(ids)), 'selected_cases': int(len(picked))})
    traces = cohort.traces.loc[cohort.traces.case_id.isin(chosen)].copy()
    traces['design_weight'] = 1.0
    traces = traces.sort_values(['case_id', 'pos'], kind='stable').reset_index(drop=True)
    ids = traces.case_id.drop_duplicates().tolist()
    if len(ids) != len(set(chosen)) or len(chosen) != len(set(chosen)):
        raise ValueError('Case selection produced duplicated or missing cases')
    every_case = cases_per_variant is None or all(r['selected_cases'] == r['population_cases'] for r in rows)
    sample = {
        'method': ('all cases of each selected variant' if every_case else
                   'simple random sample without replacement within each selected variant'),
        'cases_per_variant': cases_per_variant, 'seed': seed, 'stream': 'SeedSequence([seed, sha256(sequence)[:8]])',
        'variants': rows, 'population_cohort': cohort.manifest.cohort_id,
        'population_cases': cohort.manifest.n_cases,
        'population_case_ids_sha256': cohort.manifest.case_ids_sha256,
        'all_population_cases': len(ids) == cohort.manifest.n_cases,
        'selection_version': SELECTION_VERSION,
        'representativeness': ('KPIs describe the selected cases only; unweighted (design weight 1). '
                               'They equal whole-log KPIs only when every case of every variant is selected.'),
    }
    description = (f'{len(ids):,} cases from {len(rows)} variant(s) of cohort {cohort.manifest.cohort_id}; '
                   + sample['method'])
    definition = CohortDefinition(SELECTION_COHORT_ID, description)
    selected = set(variant_ids)
    table = cohort.variants.loc[cohort.variants.variant_id.isin(selected)]
    manifest = CohortManifest(**(cohort.manifest.to_dict() | {
        'cohort_id': SELECTION_COHORT_ID, 'definition': {'cohort_id': SELECTION_COHORT_ID, 'description': description},
        'n_cases': len(ids), 'n_events': len(traces), 'case_ids_sha256': case_ids_sha256(ids),
        'n_variants': len(rows), 'n_rare_variants': int(table.pooled_id.eq('RARE').sum()),
        'n_cases_in_rare_variants': int(sum(r['selected_cases'] for r in rows
                                            if variants.loc[r['variant_id'], 'pooled_id'] == 'RARE')),
        'sample': sample}))
    return Cohort(definition, traces, cohort.variants, manifest)


def selection_table(cohort):
    """Per selected variant: population cases, selected cases, path (for display and export)."""
    sample = cohort.manifest.sample or {}
    rows = pd.DataFrame(sample.get('variants', []))
    if rows.empty:
        return rows
    paths = cohort.variants.set_index('variant_id').sequence.map(plain_path)
    rows['path'] = rows.variant_id.map(paths)
    return rows


def selected_case_table(cohort):
    """One row per selected case: case id, variant, recorded start/end, recorded span and event count."""
    grouped = cohort.traces.groupby('case_id', sort=True)
    table = grouped.agg(variant_id=('variant_id', 'first'), start=('ts', 'first'), end=('ts', 'last'),
                        n_events=('pos', 'size')).reset_index()
    table['recorded_days'] = (table.end - table.start).dt.total_seconds() / 86_400
    return table
