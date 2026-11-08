"""Provider-independent scenario preparation; never execute model prose.

The repository is re-read on every call so a previous export cannot bypass a
subsequent rejection. Only the named retrospective mixture engine supports repetition changes.
"""
from copy import deepcopy

UNSUPPORTED = 'Current baseline engines do not implement intervention execution; scenario adapter and population mapping required.'


def approved_specs(repository, *, engine=None):
    """Return compact, bounded specifications from currently approved real outputs.

    The selected engine determines support; legacy engines remain baseline-only. Evidence
    provenance and model-independent numerical constraints remain attached.
    """
    specs = []
    for record in repository.recommendations():
        if record['review_status'] != 'approved' or record['generation']['metadata']['mock']:
            continue
        rec = record['content']
        kind = 'repetition' if rec['intervention_type'] == 'repeat_probability_adjustment' else 'observed_gap'
        binding = next(e for e in record['evidence_provenance'] if e['kind'] == kind and
                       e['facts'].get('activity' if kind == 'repetition' else 'target') == rec['target_activity'])
        supported = (engine == 'historical-repeat-mixture-1.0' and kind == 'repetition'
                     and 0 < binding['facts'].get('cases', 0) < binding['facts'].get('cohort_cases', 0))
        specs.append({
            'spec_version': '1.0', 'recommendation_id': record['recommendation_id'],
            'approval_status': 'approved', 'evidence_ids': deepcopy(rec['evidence_ids']),
            'binding_evidence_id': binding['evidence_id'],
            'dataset_sha256': record['generation']['package']['dataset_sha256'],
            'evidence_package_id': record['generation']['package']['package_id'],
            'scope': record['generation']['package']['scope'],
            'intervention_type': rec['intervention_type'],
            'target_activity': rec['target_activity'],
            'source_activity': binding['facts'].get('source'),
            'parameter': rec['parameter'],
            'change_definition': 'parameter_new = parameter_baseline * (1 + relative_change)',
            'relative_change_bounds': {'minimum': -0.5, 'exclusive_maximum': 0},
            'parameter_units': 'case_fraction' if kind == 'repetition' else 'hours_elapsed',
            'parameter_bounds': {'minimum': 0, 'maximum': 1 if kind == 'repetition' else None},
            'scenarios': deepcopy(rec['proposed_scenarios']),
            'assumptions': deepcopy(rec['assumptions']),
            'baseline_repeated_cases': binding['facts'].get('cases'),
            'baseline_cohort_cases': binding['facts'].get('cohort_cases'),
            'support_status': 'supported_retrospective' if supported else 'unsupported',
            'support_reason': 'Empirical repetition mixture sensitivity only; no causal duration estimate.' if supported else UNSUPPORTED,
            'simulation_ready': supported,
        })
    return specs


def intervention_for_simulation(repository, recommendation_id, *, engine, dataset_sha256, model=None, scenario_name=None):
    """Fail closed using CURRENT server-side approval, not uploaded approval flags.

    Only the retrospective repeat-mixture engine is supported. It requires model,
    target, population and evidence checks; legacy and unknown engines fail closed.
    Model prose is never an executable instruction.
    """
    spec = next((s for s in approved_specs(repository, engine=engine) if s['recommendation_id'] == recommendation_id), None)
    if spec is None:
        raise ValueError('Intervention requires current human approval and a real validated recommendation')
    if spec['dataset_sha256'] != dataset_sha256:
        raise ValueError('Intervention dataset does not match simulation data')
    if not spec['simulation_ready']:
        raise ValueError(UNSUPPORTED)
    from smartbpm.simulation.repeat_scenario import validate_mixture
    if model is None:
        raise ValueError('A verified calibrated scenario model is required')
    validate_mixture(model)
    if model['provenance']['dataset_sha256'] != dataset_sha256 or model['provenance']['scope'] != spec['scope'] or model['target_activity'] != spec['target_activity']:
        raise ValueError('Scenario model target, dataset or scope mismatch')
    if model['repeated_cases'] != spec['baseline_repeated_cases'] or model['cohort_cases'] != spec['baseline_cohort_cases']:
        raise ValueError('Repetition evidence does not match the calibrated historical population')
    scenario = next((s for s in spec['scenarios'] if s['name'] == scenario_name), None)
    if scenario is None:
        raise ValueError('Select a scenario from the approved recommendation')
    spec.update(scenario=deepcopy(scenario), original_value=model['baseline_probability'],
                proposed_value=model['baseline_probability']*(1+scenario['relative_change']), model_id=model['model_id'])
    return spec
