"""Provider-independent scenario preparation; never execute model prose.

The repository is re-read on every call so a previous export cannot bypass a
subsequent rejection. Executable intervention types and their engines come from
`interventions_catalog`; legacy and unknown engines stay baseline-only.

`to_operator_spec` translates a recommendation into a counterfactual trace-replay operator (O1/O2,
docs/simulation/SIMULATION_PROTOCOL.md §6) using the catalogue's `replay_operator`, and applies the same
approval gate as `approved_specs` (latest review approved, reviewer named, non-MOCK).
"""
from copy import deepcopy
import math

from smartbpm import interventions_catalog as catalogue
from smartbpm.simulation.change_operators import REASON_CODES  # noqa: F401  (protocol §6 order; single definition)
from smartbpm.simulation.replay_parameters import O2_SELECTION_SEED as REPLAY_SELECTION_SEED  # §5, provisional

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


# --- Counterfactual trace replay: recommendation -> operator (protocol §6) -------------------------------------
NOT_APPROVED = 'not_approved'   # approval gate, separate from the mapping reason codes (protocol §6)


def _traces(cohort):
    traces = getattr(cohort, 'traces', cohort)
    return traces.sort_values(['case_id', 'pos'], kind='stable')[['case_id', 'activity']]


def rework_pool(cohort, target):
    """O2 eligible cases: target occurs at a first position i and a last position j > i (>= 2 occurrences)."""
    traces = _traces(cohort)
    counts = traces.loc[traces.activity.eq(target)].groupby('case_id').size()
    return int(counts.ge(2).sum())


def relation_pool(cohort, source, target):
    """O1 pool: cases in which the directly-follows relation source -> target occurs at least once."""
    traces = _traces(cohort)
    same_case = traces.case_id.eq(traces.case_id.shift())
    hit = same_case & traces.activity.shift().eq(source) & traces.activity.eq(target)
    return int(traces.case_id[hit].nunique())


def _finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _scenario(content, scenario_name):
    scenarios = content.get('proposed_scenarios') or []
    if scenario_name is None and len(scenarios) == 1:
        return scenarios[0]
    found = next((s for s in scenarios if s.get('name') == scenario_name), None)
    if found is None:
        raise ValueError('Select a scenario from the recommendation')
    return found


def map_to_operator(recommendation, cohort, scenario_name=None):
    """Executability of one scenario unit, ignoring approval (protocol §6). Pure and deterministic.

    Returns {executable: True, operator, params, mapping_version, ...} or
    {executable: False, reason, mapping_version, ...}; reasons are checked in `REASON_CODES` order.
    """
    content = recommendation.get('content', recommendation)
    scenario = _scenario(content, scenario_name)
    activities = list(content.get('affected_activities') or [])
    operator = catalogue.replay_operator(content.get('intervention_type'))
    r = scenario.get('relative_change')
    result = {'mapping_version': catalogue.REPLAY_MAPPING_VERSION,
              'recommendation_id': recommendation.get('recommendation_id'),
              'scenario': scenario.get('name'), 'relative_change': r,
              'cohort_id': getattr(getattr(cohort, 'definition', None), 'cohort_id', None)}

    def fail(reason, **extra):
        return {'executable': False, 'reason': reason, **result, **extra}

    if operator == 'O2' and activities:
        target = activities[0]
        pool = rework_pool(cohort, target)
        if pool == 0:
            return fail('target_absent', operator=operator, target=target, pool_cases=0)
        if not (_finite_number(r) and r < 0 and 0 < abs(r) <= 1):
            return fail('magnitude_out_of_range', operator=operator, target=target, pool_cases=pool)
        params = {'target': target, 's': abs(r), 'seed': REPLAY_SELECTION_SEED}
    elif operator == 'O1' and len(activities) >= 2:
        source, target = activities[0], activities[1]
        pool = relation_pool(cohort, source, target)
        if pool == 0:
            return fail('target_absent', operator=operator, source=source, target=target, pool_cases=0)
        if not (_finite_number(r) and -0.5 <= r < 0):
            return fail('magnitude_out_of_range', operator=operator, source=source, target=target, pool_cases=pool)
        params = {'source': source, 'target': target, 'r': r}
    else:
        return fail('no_operator')
    if pool < catalogue.REPLAY_MIN_POOL_CASES:
        return fail('pool_too_small', operator=operator, pool_cases=pool, **params)
    return {'executable': True, 'operator': operator, 'params': params, **result, 'pool_cases': pool}


def approval_gate(record):
    """None when the existing gate lets a repository record run, else the blocking status.

    Same rule as `approved_specs`: latest review `approved`, non-MOCK, reviewer named (no legacy approval).
    Records without generation provenance fail closed.
    """
    metadata = (record.get('generation') or {}).get('metadata')
    if not isinstance(metadata, dict) or 'mock' not in metadata:
        return 'unknown_provenance'
    if metadata['mock']:
        return 'mock'
    status = record.get('review_status') or 'pending'
    if status != 'approved':
        return status
    if record.get('legacy_approval') or not str(record.get('reviewer') or '').strip():
        return 'legacy_blocked'
    return None


def to_operator_spec(recommendation, cohort, scenario_name=None):
    """Executable trace-replay spec for one scenario unit of an approved real recommendation.

    Mapping problems give their protocol reason code; a mappable unit that fails the approval gate gives
    `reason: not_approved` and no operator or parameters. `approval_status` is always reported.
    """
    mapped = map_to_operator(recommendation, cohort, scenario_name)
    blocked = approval_gate(recommendation)
    spec = {**mapped, 'approval_status': blocked or 'approved'}
    if blocked and spec['executable']:
        spec = {k: v for k, v in spec.items() if k not in ('operator', 'params')}
        spec.update(executable=False, reason=NOT_APPROVED)
    return spec


def operator_units(recommendation, cohort):
    """`to_operator_spec` for every proposed scenario (each magnitude is its own evaluation unit)."""
    content = recommendation.get('content', recommendation)
    return [to_operator_spec(recommendation, cohort, s.get('name')) for s in content.get('proposed_scenarios') or []]
