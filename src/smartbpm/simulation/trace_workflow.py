"""Versioned development-only trace baseline; legacy frozen artifacts are untouched."""
import json
from pathlib import Path
from smartbpm.simulation.common import digest, file_hash, protected_hashes, write_json
from smartbpm.simulation.data import load_permitted
from smartbpm.simulation.evaluation import evaluate, CRITERIA, profile, distances
from smartbpm.simulation.trace_bootstrap import fit_trace_model,validate_trace_model,simulate_traces,expected_profile


def run_trace_validation(model, reference, number_cases=1000, seeds=(42,43,44), approved_intervention=None):
    if approved_intervention is not None:
        raise ValueError('Baseline only: approved intervention execution is not implemented')
    if reference.name != 'validation':
        raise ValueError('Revised trace baseline uses development validation only; no fresh holdout claim')
    report,events = evaluate(model,reference,number_cases,seeds,simulator=simulate_traces)
    report.update(method=model['method'],evaluation_status='exploratory development validation',
        revised_after_legacy_holdout=True,scenario={'type':'baseline','approved_intervention':None},
        criteria_scope='Existing baseline tolerances retained unchanged; no independent new holdout validation',
        training_expectation=expected_profile(model))
    return report,events


def prepare_trace_baseline(root, number_cases=2000, seeds=(27001,27002,27003,27004,27005)):
    if type(number_cases) is not int or not 1<=number_cases<=5000:
        raise ValueError('Synthetic case count must be between one and five thousand')
    if not isinstance(seeds,(tuple,list)) or not 2<=len(seeds)<=20 or any(type(seed) is not int or not 0<=seed<=2**32-1 for seed in seeds) or len(set(seeds))!=len(seeds):
        raise ValueError('Use two to twenty distinct unsigned integer seeds')
    root=Path(root)
    before=protected_hashes(root)
    partitions,split,provenance=load_permitted(root)
    model=fit_trace_model(partitions['train'],provenance)
    # Design is fixed before comparison and persisted only after successful evaluation.
    design={'method':model['method'],'model_id':model['model_id'],
        'fit_partition':'train','comparison_partition':'validation','number_cases':number_cases,
        'seeds':list(seeds),'criteria':CRITERIA,'post_legacy_holdout_revision':True,
        'claim':'Exploratory development comparison, not a new confirmatory holdout'}
    folder=root/'outputs/simulations/trace_baseline'
    report,events=run_trace_validation(model,partitions['validation'],number_cases,seeds)
    report['training_profile']=profile(partitions['train'].events)
    report['training_to_validation_distances']=distances(report['reference_profile'],report['training_profile'])
    if before!=protected_hashes(root):
        raise ValueError('Protected analytical/model artifacts changed')
    write_json(folder/'design.json',design)
    write_json(folder/'model.json',model)
    write_json(folder/'validation.json',report)
    write_json(folder/'split.json',split)
    events.to_parquet(folder/'synthetic_events.parquet',index=False)
    manifest={'model_id':model['model_id'],'files':{name:file_hash(folder/name) for name in
        ['model.json','validation.json','design.json','split.json','synthetic_events.parquet']},
        'protected_sha256':before,'design_sha256':digest(design)}
    write_json(folder/'manifest.json',manifest)
    return report


def load_trace_bundle(root):
    root=Path(root);folder=root/'outputs/simulations/trace_baseline'
    manifest=json.loads((folder/'manifest.json').read_text())
    names={'model.json','validation.json','design.json','split.json','synthetic_events.parquet'}
    if set(manifest['files'])!=names:
        raise ValueError('Unexpected trace artifact manifest')
    for name,expected in manifest['files'].items():
        if file_hash(folder/name)!=expected:
            raise ValueError('Trace baseline artifact integrity failure')
    model=validate_trace_model(json.loads((folder/'model.json').read_text()))
    partitions,split,provenance=load_permitted(root)
    report=json.loads((folder/'validation.json').read_text())
    design=json.loads((folder/'design.json').read_text())
    if model['model_id']!=manifest['model_id'] or model['provenance']!=provenance or digest(design)!=manifest['design_sha256']:
        raise ValueError('Trace baseline provenance changed')
    if split!=json.loads((folder/'split.json').read_text()) or protected_hashes(root)!=manifest['protected_sha256']:
        raise ValueError('Trace baseline source/model artifacts changed')
    # Verify the loaded template payload really comes from current train only.
    if fit_trace_model(partitions['train'],provenance)!=model:
        raise ValueError('Trace templates differ from permitted training records')
    if report['model_id']!=model['model_id'] or report['reference_partition']!='validation' or report['reference_profile']!=profile(partitions['validation'].events):
        raise ValueError('Trace comparison population mismatch')
    return {'model':model,'report':report,'validation':partitions['validation'],'split':split,'design':design,
            'folder':folder,'manifest':manifest}
