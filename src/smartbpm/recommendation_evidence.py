"""Deterministic, bounded retrieval from verified analytics; no semantic/vector search."""
import json
from pathlib import Path

from smartbpm.dashboard import C, load_dashboard_events, prepare_dashboard
from smartbpm.process_mining import (HIGH_DELAY_DEFINITION, HIGH_DELAY_MIN_FREQUENCY, discover_transitions,
                                     high_delay_transitions, variant_performance)
from smartbpm.io_utils import canonical, digest as fingerprint, file_hash as sha256

VERSION = '13-15.1'
# Package schema: 1.1 adds the optional `high_delay_transitions` summary. 1.0 packages stay valid.
SCHEMA_VERSION = '1.1'
HIGH_DELAY_TOP_N = 10
# Top-N high-delay transitions sent to the LLM and made bindable as observed_gap findings.
PROMPT_HIGH_DELAY_TOP_N = 5
LIMITATIONS = [
    'Historical associations do not establish causes or intervention benefits.',
    'Observed gaps are not measured service times or queue times; staffing is unknown.',
    'Endpoints may be censored; timestamp ties retain source order.',
    'Proposed scenarios are hypothetical, not measured improvements.',
]


def evidence_id(body):
    return 'EV-' + fingerprint(body)[:20]


def validate_package(package):
    from jsonschema import Draft202012Validator
    schema = json.loads((Path(__file__).parent/'schemas/evidence-v1.json').read_text())
    if list(Draft202012Validator(schema).iter_errors(package)):
        raise ValueError('Invalid evidence package schema')
    ids = set()
    for item in package['evidence']:
        body = {k: v for k, v in item.items() if k != 'evidence_id'}
        if item['evidence_id'] != evidence_id(body) or item['evidence_id'] in ids:
            raise ValueError('Evidence ID integrity failure')
        ids.add(item['evidence_id'])
        if not set(item['activities']) <= set(package['activities']):
            raise ValueError('Unknown evidence activity')
        if item['dataset_sha256'] != package['dataset_sha256'] or item['scope'] != package['scope']:
            raise ValueError('Mixed dataset or scope in evidence')
    expected = fingerprint({k: v for k, v in package.items() if k != 'package_id'})
    if package['package_id'] != expected:
        raise ValueError('Evidence package integrity failure')
    return package


def retrieve(root, activity=None, include_ml=True, local_case=False):
    """Recompute mining from fingerprint-checked events; verify saved ML on reload.

    No raw records, resource identifiers or case identifiers are sent to a provider.
    Activity scope retains whole cases. ML evidence always identifies its separate
    global validation scope; it is never described as cohort-specific performance.
    """
    root = Path(root)
    source = root/'data/processed/domestic_declarations_cleaned.parquet'
    provenance = json.loads((root/'outputs/reports/preprocessing_report.json').read_text())
    raw = root/'data/raw/DomesticDeclarations.xes'
    digest = sha256(source)
    if digest != provenance['output_sha256'] or sha256(raw) != provenance['source_sha256']:
        raise ValueError('Source provenance changed; regenerate analytical artifacts first')
    events = load_dashboard_events(source)
    activities = sorted(events[C.activity].unique().tolist())
    if activity is not None:
        if activity not in activities:
            raise ValueError('Unknown scope activity')
        ids = events.loc[events[C.activity].eq(activity), C.case]
        events = events.loc[events[C.case].isin(ids)]
    scope = 'full_log' if activity is None else 'cases_containing:' + activity
    summary, tables = prepare_dashboard(events)
    transitions, _ = discover_transitions(events)
    evidence, unavailable = [], []

    def add(kind, facts, acts, method, source_path):
        body = dict(kind=kind, facts=facts, activities=acts, method=method,
                    source=source_path, source_sha256=sha256(root/source_path),
                    dataset_sha256=digest, scope=scope, analysis_version=VERSION,
                    limitations=LIMITATIONS)
        evidence.append(dict(evidence_id=evidence_id(body), **body))

    add('historical_summary', {k: summary[k] for k in ['total_cases', 'total_events',
        'cases_with_repeated_activities', 'duration_days']}, [],
        'prepare_dashboard: one observed duration per case',
        'data/processed/domestic_declarations_cleaned.parquet')
    repeats = summary['repeated_activity_patterns'][:3]
    for row in repeats:
        act = row[C.activity]
        add('repetition', {'activity': act, 'cases': row['cases'],
            'excess_occurrences': row['excess_occurrences'], 'cohort_cases': summary['total_cases']},
            [act], 'describe_process: occurrences beyond first per case/activity',
            'data/processed/domestic_declarations_cleaned.parquet')
    gaps = transitions.loc[transitions.median_hours.gt(0)].sort_values(
        ['case_count', 'median_hours', 'source', 'target'], ascending=[False, False, True, True]).head(3)
    for row in json.loads(gaps.to_json(orient='records', double_precision=15)):
        add('observed_gap', row, sorted({row['source'], row['target']}),
            'discover_transitions: PM4Py adjacency cross-checked; elapsed gaps only',
            'data/processed/domestic_declarations_cleaned.parquet')
    # Top high-delay transitions also become bindable observed_gap findings, so an observed-gap
    # recommendation on any of them is simulation-compatible. Same facts format; existing items unchanged.
    covered = set(zip(gaps.source, gaps.target))
    top = high_delay_transitions(transitions, min_frequency=HIGH_DELAY_MIN_FREQUENCY, top_n=PROMPT_HIGH_DELAY_TOP_N)
    extra = transitions.set_index(['source', 'target']).loc[
        [pair for pair in zip(top.source, top.target) if pair not in covered]].reset_index()
    for row in json.loads(extra[transitions.columns].to_json(orient='records', double_precision=15)):
        add('observed_gap', row, sorted({row['source'], row['target']}),
            'high_delay_transitions: top transitions by total recorded delay; discover_transitions elapsed gaps only',
            'data/processed/domestic_declarations_cleaned.parquet')
    variants = variant_performance(tables['case_summary'], tables['process_variants']).head(2)
    for row in json.loads(variants.to_json(orient='records', double_precision=15)):
        sequence = json.loads(row.pop('sequence'))
        add('variant', dict(sequence=sequence, **row), sorted(set(sequence)),
            'variant_performance: full sequence grouping and observed case spans',
            'data/processed/domestic_declarations_cleaned.parquet')
    if include_ml:
        try:
            from smartbpm.ml_advanced import load_advanced_bundle
            from smartbpm.ml_xai import analytical_evidence
            models, _, report, manifest, validation, importance, background = load_advanced_bundle(root)
            if manifest['selected_model'] != report['preferred_model']:
                raise ValueError('Model identity mismatch')
            saved = json.loads((root/'outputs/reports/day11_12_analytical_evidence.json').read_text())
            current = analytical_evidence(models, report, manifest, validation, importance, background)
            # CSV round trips can differ at the final binary digit.
            if saved['provenance'] != current['provenance'] or saved['facts']['model'] != current['facts']['model']:
                raise ValueError('Saved XAI evidence provenance mismatch')
            facts = current['facts']
            add('predictive_association', {k: facts[k] for k in ['model', 'prediction_definition',
                'validation_metrics_at_common_0_5']}, [],
                'load_advanced_bundle: hashes, membership, saved predictions and validation metrics rechecked; global validation scope',
                'outputs/models/day11_12/manifest.json')
            add('global_xai', {'global_importance': facts['global_importance'],
                'scope': 'global historical validation', 'limitations': current['limitations']}, [],
                'Validation permutation average-precision drop; original feature groups, not causal effects',
                'outputs/models/day11_12/permutation_importance.csv')
            if local_case:
                # Fixed first validation position, not selected for a persuasive explanation.
                local = analytical_evidence(models, report, manifest, validation, importance,
                                            background, case_id=validation[C.case].iloc[0])['facts']['case']
                local.pop('case_id_display_only')
                add('local_xai', local, [],
                    'First global validation row; exact grouped interventional Shapley; training background',
                    'outputs/models/day11_12/training_background.parquet')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # Do not send raw exception text (which can contain data) to a provider.
            unavailable.append('ML/XAI unavailable or failed verification: ' + type(exc).__name__)
    package = dict(schema_version=SCHEMA_VERSION, analysis_version=VERSION, dataset_sha256=digest,
                   dataset_identifier='DomesticDeclarations.xes', scope=scope, activities=activities,
                   evidence=evidence, unavailable=unavailable, limitations=LIMITATIONS,
                   high_delay_transitions=high_delay_summary(transitions))
    package['package_id'] = fingerprint(package)
    return validate_package(package)


def high_delay_summary(transitions, top_n=HIGH_DELAY_TOP_N, min_frequency=HIGH_DELAY_MIN_FREQUENCY):
    """Aggregate top-N high-delay transitions of the scoped cohort. No event rows or case IDs."""
    ranked = high_delay_transitions(transitions, min_frequency=min_frequency, top_n=top_n)
    rows = json.loads(ranked.to_json(orient='records', double_precision=15))
    return {'definition': HIGH_DELAY_DEFINITION, 'ranking': 'total_delay_hours', 'min_frequency': min_frequency,
            'top_n': top_n,
            'transitions': [{'transition': r['transition'], 'source': r['source'], 'target': r['target'],
                             'frequency': r['frequency'], 'cases': r['case_count'], 'mean_hours': r['mean_hours'],
                             'median_hours': r['median_hours'], 'p95_hours': r['p95_hours'],
                             'total_delay_hours': r['total_delay_hours'], 'delay_share_pct': r['delay_share_pct']}
                            for r in rows]}


def select_evidence(package, selected_ids):
    validate_package(package)
    if len(selected_ids) != len(set(selected_ids)) or not set(selected_ids) <= {e['evidence_id'] for e in package['evidence']}:
        raise ValueError('Unknown or duplicate selected evidence')
    result = {k: v for k, v in package.items() if k != 'package_id'}
    result['evidence'] = [e for e in package['evidence'] if e['evidence_id'] in selected_ids]
    result['package_id'] = fingerprint(result)
    return validate_package(result)
