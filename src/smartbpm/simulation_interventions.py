"""Provider-independent scenario preparation; never execute model prose.

The repository is re-read on every call so a previous export cannot bypass a
subsequent rejection. Executable intervention types and their engines come from
`interventions_catalog`; legacy and unknown engines stay baseline-only.
"""
from copy import deepcopy

from smartbpm import interventions_catalog as catalogue

UNSUPPORTED = 'Current baseline engines do not implement intervention execution; scenario adapter and population mapping required.'
LEGACY_BLOCKED = ('Blocked: legacy approval without a reviewer name. Re-review it on AI Recommendations '
                  '(enter your reviewer name and save the review) before it can run in the simulation.')


def _binding(record):
    rec = record['content']
    item = catalogue.entry(rec['intervention_type'])
    return next(e for e in record['evidence_provenance'] if e['kind'] == item['evidence_kind'] and
                e['facts'].get(item['evidence_target_field']) == rec['target_activity'])


def approved_specs(repository, *, engine=None):
    """Return compact, bounded specifications from currently approved real outputs.

    A spec is simulation-ready only when `engine` is the catalogue engine for its type and the
    binding evidence can calibrate that engine. Evidence provenance stays attached.
    """
    specs = []
    for record in repository.recommendations():
        if record['review_status'] != 'approved' or record['generation']['metadata']['mock']:
            continue
        rec = record['content']
        item = catalogue.entry(rec['intervention_type'])
        binding = _binding(record)
        facts = binding['facts']
        supported = engine == item['engine'] and catalogue.binding_problem(rec['intervention_type'], binding) is None
        legacy = bool(record.get('legacy_approval'))
        repetition = item['evidence_kind'] == 'repetition'
        specs.append({
            'spec_version': '1.1', 'recommendation_id': record['recommendation_id'],
            'approval_status': 'approved', 'evidence_ids': deepcopy(rec['evidence_ids']),
            'binding_evidence_id': binding['evidence_id'],
            'dataset_sha256': record['generation']['package']['dataset_sha256'],
            'evidence_package_id': record['generation']['package']['package_id'],
            'scope': record['generation']['package']['scope'],
            'intervention_type': rec['intervention_type'],
            'engine': item['engine'],
            'target_activity': rec['target_activity'],
            'source_activity': facts.get('source'),
            'parameter': rec['parameter'],
            'change_definition': 'parameter_new = parameter_baseline * (1 + relative_change)',
            'mechanism': item['mechanism'],
            'relative_change_bounds': dict(catalogue.RELATIVE_CHANGE_BOUNDS),
            'parameter_units': item['parameter_units'],
            'parameter_bounds': {'minimum': 0, 'maximum': 1 if repetition else None},
            'scenarios': deepcopy(rec['proposed_scenarios']),
            'assumptions': deepcopy(rec['assumptions']),
            'baseline_repeated_cases': facts.get('cases') if repetition else None,
            'baseline_cohort_cases': facts.get('cohort_cases') if repetition else None,
            'baseline_edge_cases': None if repetition else facts.get('case_count'),
            'baseline_median_gap_hours': None if repetition else facts.get('median_hours'),
            'support_status': 'legacy_blocked' if supported and legacy else 'supported_retrospective' if supported else 'unsupported',
            'support_reason': LEGACY_BLOCKED if supported and legacy else item['support_reason'] if supported else UNSUPPORTED,
            'legacy_approval': legacy,
            'simulation_ready': supported and not legacy,
        })
    return specs


def executable_specs(repository):
    """Approved specs that their own catalogue engine can execute."""
    found = {}
    for engine in catalogue.engines():
        for spec in approved_specs(repository, engine=engine):
            if spec['simulation_ready']:
                found[spec['recommendation_id']] = spec
    return list(found.values())


def _check_model(spec, model, dataset_sha256):
    if model['provenance']['dataset_sha256'] != dataset_sha256 or model['provenance']['scope'] != spec['scope'] \
            or model['target_activity'] != spec['target_activity']:
        raise ValueError('Scenario model target, dataset or scope mismatch')
    if spec['intervention_type'] == 'repeat_probability_adjustment':
        from smartbpm.simulation.repeat_scenario import validate_mixture
        validate_mixture(model)
        if model['repeated_cases'] != spec['baseline_repeated_cases'] or model['cohort_cases'] != spec['baseline_cohort_cases']:
            raise ValueError('Repetition evidence does not match the calibrated historical population')
        return model['baseline_probability']
    from smartbpm.simulation.gap_scenario import validate_gap_model
    validate_gap_model(model)
    if model['source_activity'] != spec['source_activity'] or model['affected_cases'] != spec['baseline_edge_cases']:
        raise ValueError('Observed-gap evidence does not match the calibrated historical population')
    return model['baseline_mean_gap_hours']


def intervention_for_simulation(repository, recommendation_id, *, engine, dataset_sha256, model=None, scenario_name=None):
    """Fail closed using CURRENT server-side approval, not uploaded approval flags.

    The engine must be the catalogue engine for the recommendation's type. Model, target,
    population and evidence checks follow; legacy and unknown engines fail closed.
    Model prose is never an executable instruction.
    """
    spec = next((s for s in approved_specs(repository, engine=engine) if s['recommendation_id'] == recommendation_id), None)
    if spec is None:
        raise ValueError('Intervention requires current human approval and a real validated recommendation')
    if spec['dataset_sha256'] != dataset_sha256:
        raise ValueError('Intervention dataset does not match simulation data')
    if not spec['simulation_ready']:
        raise ValueError(spec['support_reason'])
    if model is None:
        raise ValueError('A verified calibrated scenario model is required')
    original = _check_model(spec, model, dataset_sha256)
    scenario = next((s for s in spec['scenarios'] if s['name'] == scenario_name), None)
    if scenario is None:
        raise ValueError('Select a scenario from the approved recommendation')
    spec.update(scenario=deepcopy(scenario), original_value=original,
                proposed_value=original*(1+scenario['relative_change']), model_id=model['model_id'])
    return spec
