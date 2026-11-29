"""Approved recommendation -> verified calibration -> paired retrospective scenario run.

`run_approved_scenario` serves the earlier engines (repetition mixture, observed-gap resampling).
`replay_units` / `run_recommended_replay` serve the comparative trace-replay page (current vs AI-recommended).
"""
from pathlib import Path

from smartbpm.io_utils import digest
from smartbpm.simulation import repeat_scenario, gap_scenario
from smartbpm.simulation.repeat_scenario import ENGINE, calibrate, baseline_check, compare
from smartbpm.simulation_interventions import executable_specs, intervention_for_simulation
from smartbpm.research_traceability import build_traceability, validate_research_trace


def _engine_functions(spec):
    """Repetition uses module-level names so tests can substitute them; gap uses its own engine."""
    if spec['engine'] == ENGINE:
        return (lambda: calibrate(spec['_root'], spec['target_activity'], spec['scope'], spec['dataset_sha256']),
                baseline_check, compare)
    if spec['engine'] == gap_scenario.ENGINE:
        return (lambda: gap_scenario.calibrate(spec['_root'], spec['source_activity'], spec['target_activity'],
                                               spec['scope'], spec['dataset_sha256']),
                gap_scenario.baseline_check, gap_scenario.compare)
    raise ValueError('Unsupported scenario engine')


def run_approved_scenario(root, repository, recommendation_id, scenario_name, number=2000,
                          seeds=(31001,31002,31003,31004,31005)):
    spec = next((s for s in executable_specs(repository) if s['recommendation_id'] == recommendation_id), None)
    if spec is None or not spec['simulation_ready']:
        raise ValueError('Select a currently approved, non-mock, supported recommendation')
    fit, check, run = _engine_functions({**spec, '_root': root})
    model, reference = fit()
    approved = intervention_for_simulation(repository, recommendation_id, engine=spec['engine'],
        dataset_sha256=spec['dataset_sha256'], model=model, scenario_name=scenario_name)
    validation = check(model, reference)
    if not validation['reconstruction_ok'] or not validation['all_sampling_criteria_met']:
        raise ValueError('Retrospective baseline fidelity checks failed; no scenario comparison published')
    report, baseline_events, scenario_events = run(model, approved['scenario']['relative_change'], number, seeds)
    # Recheck current approval after the run; a stale export is never authority.
    current = intervention_for_simulation(repository, recommendation_id, engine=spec['engine'],
        dataset_sha256=spec['dataset_sha256'], model=model, scenario_name=scenario_name)
    if current != approved:
        raise ValueError('Approval or intervention changed during execution; run again after review')
    report.update(intervention=approved, baseline_validation=validation,
                  recommendation_id=recommendation_id, scenario_name=scenario_name)
    record = next(r for r in repository.recommendations() if r['recommendation_id']==recommendation_id)
    report['research_trace'] = build_traceability(record, model, report)
    validate_research_trace(report)
    return report, baseline_events, scenario_events


# --- Counterfactual trace replay: current process vs AI-recommended process -----------------------------------------
def replay_units(repository, cohort):
    """Every stored recommendation with its scenario units mapped against `cohort` (protocol §6).

    Each unit says whether it can be simulated (operator + parameters) or why not (`reason`: a protocol reason
    code, or `not_approved` when the approval gate blocks it). Nothing is executed and the repository is only read.
    """
    from smartbpm.simulation_interventions import operator_units
    return [{'record': record, 'units': operator_units(record, cohort)} for record in repository.recommendations()]


def _approval_state(record):
    return {'review_status': record.get('review_status'), 'reviewer': record.get('reviewer'),
            'review_events': len(record.get('review_history') or []),
            'review_history_sha256': digest(record.get('review_history') or [])}


def _store_name(repository):
    path = getattr(repository, 'path', None)
    return None if path is None else Path(path).name


def replay_interventions(repository, cohort, selections):
    """Interventions for `selections` {recommendation_id: scenario_name}; fail closed unless approved + executable."""
    from smartbpm.simulation.replay_evaluation import Intervention, operator_from_spec
    from smartbpm.simulation_interventions import to_operator_spec
    records = {r['recommendation_id']: r for r in repository.recommendations()}
    interventions = []
    for rid, scenario in sorted(selections.items()):
        record = records.get(rid)
        if record is None:
            raise ValueError(f'Recommendation {rid} is no longer stored')
        spec = to_operator_spec(record, cohort, scenario)
        if not spec['executable']:
            raise ValueError(f"{rid} ({scenario}) cannot be simulated: {spec['reason']}")
        interventions.append(Intervention(rid, spec['scenario'], operator_from_spec(spec),
                                          record['content'].get('title', ''),
                                          {'mapping': spec, **_approval_state(record),
                                           'evidence_ids': record['content'].get('evidence_ids', []),
                                           'evidence_scope': record['generation'].get('package', {}).get('scope'),
                                           'recommendation_store': _store_name(repository)}))
    return interventions


def run_recommended_replay(repository, cohort, selections, *, replications, seed=None):
    """Approval gate -> paired baseline vs AI-recommended replay -> approval re-check (a stale state is never used)."""
    from smartbpm.simulation import replay_evaluation as evaluation
    before = replay_interventions(repository, cohort, selections)
    result = evaluation.run_comparison(cohort, before, replications=replications,
                                       seed=evaluation.BOOTSTRAP_SEED if seed is None else seed)
    after = replay_interventions(repository, cohort, selections)
    if [i.describe() for i in after] != [i.describe() for i in before]:
        raise ValueError('Approval or recommendation changed during the run; run again after review')
    return result


def read_only_records(path):
    """Records of a recommendation store, read from a temporary COPY so the original file is never opened.

    (Opening a store with `RecommendationRepository` runs its idempotent schema statements; the copy keeps even
    that away from the original.) A missing file gives [].
    """
    import shutil
    import tempfile
    from smartbpm.recommendation_repository import RecommendationRepository
    path = Path(path)
    if not path.is_file():
        return []
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / path.name
        shutil.copy2(path, copy)
        return RecommendationRepository(copy).recommendations()


EXCLUDED = {'mock': 'mock (test) output: never evidence', 'rejected': 'rejected by the reviewer',
            'legacy_blocked': 'approval without a reviewer name: re-review required',
            'unknown_provenance': 'incomplete generation record'}


def candidate_levers(stores, cohort, scenarios=None):
    """Distinct levers (operator + parameters) from `stores` = [(file name, 'production'|'exploratory', records)].

    - Approved records of the production store give evidence status APPROVED (may enter the primary result).
    - Pending records (any store) and approved records of a non-production store are exploratory.
    - Mock, rejected, nameless-approval and unmappable records are excluded, with the reason.
    Each recommendation contributes one unit: `scenarios[rid]` if given, else its first proposed scenario.
    Recommendations proposing the identical change are merged into one lever. Nothing is written anywhere.
    """
    from smartbpm.simulation.replay_evaluation import Intervention, operator_from_spec
    from smartbpm.simulation.replay_experiments import APPROVED, EXPLORATORY_PENDING, Lever
    from smartbpm.simulation_interventions import approval_gate, map_to_operator
    scenarios, groups, excluded = scenarios or {}, {}, []
    for store, role, records in stores:
        for record in records:
            rid = record['recommendation_id']
            gate = approval_gate(record)
            if gate in EXCLUDED:
                excluded.append({'recommendation_id': rid, 'store': store, 'reason': EXCLUDED[gate]})
                continue
            proposed = record['content'].get('proposed_scenarios') or [{}]
            mapped = map_to_operator(record, cohort, scenarios.get(rid, proposed[0].get('name')))
            if not mapped['executable']:
                excluded.append({'recommendation_id': rid, 'store': store, 'reason': mapped['reason']})
                continue
            status = (APPROVED if gate is None and role == 'production' else
                      EXPLORATORY_PENDING if gate == 'pending' else f'approved in the {role} store (exploratory)')
            signature = (mapped['operator'], tuple(sorted(mapped['params'].items())))
            group = groups.setdefault(signature, {'mapped': mapped, 'record': record, 'ids': [], 'stores': set(),
                                                  'statuses': set()})
            group['ids'].append(rid)
            group['stores'].add(store)
            group['statuses'].add(status)
            if status == APPROVED:   # the approved production record defines the lever
                group.update(mapped=mapped, record=record)
    levers = []
    for group in groups.values():
        record, mapped = group['record'], group['mapped']
        status = APPROVED if APPROVED in group['statuses'] else sorted(group['statuses'])[0]
        provenance = {**_approval_state(record), 'mapping': mapped,
                      'evidence_scope': record['generation'].get('package', {}).get('scope'),
                      'recommendation_store': ', '.join(sorted(group['stores']))}
        item = Intervention(record['recommendation_id'], mapped['scenario'], operator_from_spec(mapped),
                            record['content'].get('title', ''), provenance)
        levers.append(Lever(item, status, tuple(sorted(group['ids'])), ', '.join(sorted(group['stores']))))
    return sorted(levers, key=lambda lever: (not lever.primary, lever.name)), excluded


__all__ = ['run_approved_scenario', 'replay_units', 'replay_interventions', 'run_recommended_replay',
           'read_only_records', 'candidate_levers', 'repeat_scenario', 'gap_scenario']
