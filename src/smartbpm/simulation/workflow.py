"""Freeze validation-only model choice BEFORE a one-time simulation holdout audit."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

from smartbpm.simulation import VERSION
from smartbpm.simulation.common import digest, file_hash, protected_hashes, write_json
from smartbpm.simulation.data import load_permitted
from smartbpm.simulation.evaluation import CRITERIA, evaluate
from smartbpm.simulation.model import fit_model, validate_model


def design_for(number_cases=2000, replications=10, seed=16000):
    if type(number_cases) is not int or not 1 <= number_cases <= 5000 or type(replications) is not int or not 2 <= replications <= 10:
        raise ValueError('Cases must be one to five thousand; replications two to ten')
    if type(seed) is not int or not 0 <= seed <= 2**32-1011:
        raise ValueError('Seed out of supported range')
    return {'version':VERSION,'orders':[1,2],'minimum_context':10,'max_events':100,
        'cases_per_replication':number_cases,'validation_seeds':[seed+i for i in range(1,6)],
        'holdout_seeds':[seed+1000+i for i in range(1,replications+1)],'criteria':CRITERIA,
        'selection':'Minimum mean normalized criterion error (each ratio capped at ten), tie favors first order; no validation refit',
        'population':'Frozen ML train only; 60/20/20 by start, tied starts together, purge crossing endpoints'}


def run_baseline(root, number_cases=2000, replications=10, seed=16000):
    root = Path(root)
    if shutil.disk_usage(root).free < 50_000_000:
        raise OSError('At least fifty MB free disk required; no data is deleted automatically')
    folder, reports = root/'outputs/simulations/baseline',root/'outputs/reports/day16_17'
    configuration = design_for(number_cases,replications,seed)
    configuration['design_id'] = digest(configuration)
    report_path = reports/'holdout.json'
    if report_path.exists():
        bundle = load_bundle(root)
        if bundle['manifest']['design_id'] != configuration['design_id']:
            raise ValueError('A final holdout already exists with a different design. Do not retune on holdout; use validation-only dashboard runs.')
        return bundle['holdout']
    before = protected_hashes(root)
    partitions,split,provenance = load_permitted(root)
    # Existence of a freeze means the one-time holdout may have been interrupted.
    # Resume only exactly the same design/data/model, never select a new model.
    freeze_path = reports/'frozen_model.json'
    if freeze_path.exists():
        frozen = json.loads(freeze_path.read_text())
        if frozen['design_id'] != configuration['design_id'] or frozen['provenance'] != provenance:
            raise ValueError('Frozen simulation design/provenance differs; refusing holdout reuse or retuning')
        model = validate_model(json.loads((folder/'model.json').read_text()))
        if frozen['model_id'] != model['model_id']:
            raise ValueError('Frozen simulation model changed')
    else:
        write_json(reports/'design.json',configuration)
        # Membership stays local; no case IDs in the concise tracked report.
        write_json(folder/'split_membership.json',split)
        selection,models = [],{}
        for order in configuration['orders']:
            model = fit_model(partitions['train'],order,configuration['minimum_context'],provenance)
            result,_ = evaluate(model,partitions['validation'],number_cases,configuration['validation_seeds'])
            models[order] = model
            write_json(reports/f'validation_order{order}.json',result)
            selection.append({'order':order,'model_id':model['model_id'],'score':result['selection_score'],
                'all_criteria_met':result['all_criteria_met']})
        selected = min(selection,key=lambda x:(x['score'],x['order']))
        model = models[selected['order']]
        write_json(folder/'model.json',model)
        frozen = {'version':VERSION,'design_id':configuration['design_id'],'model_id':model['model_id'],
            'selected_order':model['order'],'selection':selection,'provenance':provenance,
            'created_at_utc':datetime.now(timezone.utc).isoformat(),'protected_before':before,
            'split':{k:v for k,v in split.items() if k != 'membership'},
            'split_membership_sha256':digest(split['membership']),
            'code_sha256':{p.name:file_hash(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
            'environment':{'numpy':np.__version__,'pandas':pd.__version__},
            'holdout_policy':'Selected/frozen before first holdout evaluation. No refit or tuning on holdout.'}
        write_json(reports/'frozen_model.json',frozen)
    # First holdout metric computation: fitting/selection above used train/validation only.
    result,events = evaluate(model,partitions['holdout'],number_cases,configuration['holdout_seeds'])
    after = protected_hashes(root)
    if after != before or after != frozen['protected_before']:
        raise ValueError('Protected source/ML file changed; final simulation report not published')
    folder.mkdir(parents=True,exist_ok=True)
    events.to_parquet(folder/'synthetic_events.parquet',index=False)
    write_json(folder/'last_run.json',{'model_id':model['model_id'],'seed':configuration['holdout_seeds'][0],
        'number_cases':number_cases,'synthetic':True,'profile':result['first_replication_profile']})
    result.update(design_id=configuration['design_id'],selected_order=model['order'],
        split=frozen['split'],provenance=provenance,protected_hashes_unchanged=True,
        conclusion='Adequate under predefined exploratory criteria' if result['all_criteria_met'] else
                   'Not adequately validated under predefined criteria; scenario experimentation is not yet supported')
    # Seal model, split/config snapshots and report, so later UI runs cannot
    # silently turn a different model or reference cohort into this baseline.
    write_json(report_path,result)
    manifest = {'version':VERSION,'design_id':configuration['design_id'],'model_id':model['model_id'],
        'model_sha256':file_hash(folder/'model.json'),'holdout_sha256':file_hash(report_path),
        'design_sha256':file_hash(reports/'design.json'),'freeze_sha256':file_hash(freeze_path),
        'membership_sha256':file_hash(folder/'split_membership.json'),
        'synthetic_events_sha256':file_hash(folder/'synthetic_events.parquet'),
        'validation_sha256':{str(order):file_hash(reports/f'validation_order{order}.json') for order in (1,2)}}
    write_json(reports/'manifest.json',manifest)
    return result


def load_bundle(root):
    root = Path(root)
    folder,reports = root/'outputs/simulations/baseline',root/'outputs/reports/day16_17'
    manifest = json.loads((reports/'manifest.json').read_text())
    if manifest['version'] != VERSION:
        raise ValueError('Simulation artifact version mismatch')
    for path,expected in [(folder/'model.json',manifest['model_sha256']), (reports/'holdout.json',manifest['holdout_sha256']),
            (reports/'design.json',manifest['design_sha256']), (reports/'frozen_model.json',manifest['freeze_sha256']),
            (folder/'split_membership.json',manifest['membership_sha256']),
            (folder/'synthetic_events.parquet',manifest['synthetic_events_sha256'])]:
        if file_hash(path) != expected:
            raise ValueError('Frozen simulation artifact integrity failure')
    for order,expected in manifest['validation_sha256'].items():
        if order not in ('1','2') or file_hash(reports/f'validation_order{order}.json') != expected:
            raise ValueError('Validation selection artifact changed')
    model = validate_model(json.loads((folder/'model.json').read_text()))
    partitions,_,provenance = load_permitted(root)
    if provenance != model['provenance'] or manifest['model_id'] != model['model_id']:
        raise ValueError('Simulation source/model provenance mismatch')
    frozen = json.loads((reports/'frozen_model.json').read_text())
    if protected_hashes(root) != frozen['protected_before']:
        raise ValueError('Protected data/model fingerprints changed since calibration')
    return {'manifest':manifest,'model':model,'validation':partitions['validation'],
        'holdout':json.loads((reports/'holdout.json').read_text()),'frozen':frozen}
