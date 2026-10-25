"""Predicate-filter frozen ML-training membership BEFORE reading event histories."""
from dataclasses import dataclass
import json
from pathlib import Path

import pandas as pd

from smartbpm.dashboard import C
from smartbpm.process_mining import ordered_events
from smartbpm.simulation.common import digest, file_hash


@dataclass(frozen=True)
class Partition:
    name: str
    events: pd.DataFrame


def chronological_split(events):
    frame = ordered_events(events)
    cases = frame.groupby(C.case, sort=True).agg(start=(C.timestamp, 'first'), end=(C.timestamp, 'last'),
                                               events=(C.activity, 'size')).reset_index()
    if len(cases) < 15:
        raise ValueError('At least fifteen permitted cases required for simulation split')
    times = cases.start.sort_values().reset_index(drop=True)
    validation_start, holdout_start = times.iloc[int(len(times)*.6)], times.iloc[int(len(times)*.8)]
    if not times.iloc[0] < validation_start < holdout_start:
        raise ValueError('Insufficient distinct case-start timestamps')
    cases['partition'] = 'holdout'
    cases.loc[cases.start.lt(holdout_start), 'partition'] = 'validation'
    cases.loc[cases.start.lt(validation_start), 'partition'] = 'train'
    purge = (cases.partition.eq('train') & cases.end.ge(validation_start)) | (
        cases.partition.eq('validation') & cases.end.ge(holdout_start))
    cases.loc[purge, 'partition'] = 'purged_overlap'
    partitions = {}
    for name in ('train', 'validation', 'holdout'):
        ids = cases.loc[cases.partition.eq(name), C.case]
        if ids.empty:
            raise ValueError('Empty simulation partition after endpoint purging')
        partitions[name] = Partition(name, frame.loc[frame[C.case].isin(ids)].copy())
    audit = {'rule': '60/20/20 by case start within frozen ML train; equal starts grouped; endpoints purged at next boundary',
             'validation_start': validation_start.isoformat(), 'holdout_start': holdout_start.isoformat(),
             'counts': {str(k):int(v) for k,v in cases.partition.value_counts().items()},
             'membership': {name:sorted(cases.loc[cases.partition.eq(name), C.case].tolist())
                            for name in ('train','validation','holdout','purged_overlap')}}
    for a,b in (('train','validation'), ('train','holdout'), ('validation','holdout')):
        if set(audit['membership'][a]) & set(audit['membership'][b]):
            raise ValueError('Simulation partition overlap')
    return partitions, audit


def load_permitted(root):
    root = Path(root)
    source = root/'data/processed/domestic_declarations_cleaned.parquet'
    audit_path = root/'data/processed/domestic_declarations_ml_audit.parquet'
    preprocessing = json.loads((root/'outputs/reports/preprocessing_report.json').read_text())
    design = json.loads((root/'outputs/reports/day7_8_split_summary.json').read_text())
    if file_hash(source) != preprocessing['output_sha256'] or file_hash(root/'data/raw/DomesticDeclarations.xes') != preprocessing['source_sha256']:
        raise ValueError('Analytical source provenance changed')
    metadata = pd.read_parquet(audit_path, columns=[C.case, 'split', 'start_timestamp', 'end_timestamp'],
                               filters=[('split','==','train')])
    if metadata.empty or not metadata[C.case].is_unique or metadata.isna().any().any() or not metadata.split.eq('train').all():
        raise ValueError('Invalid frozen ML-training metadata')
    if metadata.end_timestamp.ge(pd.Timestamp(design['validation_start'])).any():
        raise ValueError('Permitted case extends into frozen ML evaluation period')
    allowed = sorted(metadata[C.case].tolist())
    frame = pd.read_parquet(source, columns=[C.case,C.activity,C.timestamp,'_source_order'],
                            filters=[(C.case,'in',allowed)])
    frame = ordered_events(frame)
    if set(frame[C.case]) != set(allowed):
        raise ValueError('Permitted event membership mismatch')
    actual = frame.groupby(C.case)[C.timestamp].agg(['first','last'])
    expected = metadata.set_index(C.case).loc[actual.index]
    if not (actual['first'].eq(expected.start_timestamp).all() and actual['last'].eq(expected.end_timestamp).all()):
        raise ValueError('Frozen endpoint metadata does not match permitted events')
    partitions, split = chronological_split(frame)
    provenance = {'dataset_identifier':'DomesticDeclarations.xes', 'dataset_sha256':file_hash(source),
        'raw_sha256':preprocessing['source_sha256'], 'ml_audit_sha256':file_hash(audit_path),
        'ml_split_summary_sha256':file_hash(root/'outputs/reports/day7_8_split_summary.json'),
        'permitted_id_sha256':digest(allowed), 'permitted_cases':len(allowed), 'permitted_events':len(frame),
        'policy':'Only frozen ML train (including known positives); no ML test/validation histories used',
        'ml_validation_start':design['validation_start'], 'split_membership_sha256':digest(split['membership']),
        'limitations':['Restricted mature ML-training population, not full-log representativeness.',
            'No single-event cases in this permitted population.',
            'Simulation holdout independent of simulator fitting, not independent of previous ML development.',
            'Endpoint purging introduces selection bias; excluded cases remain in the split audit.']}
    return partitions, split, provenance
