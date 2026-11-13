"""Approved recommendation -> verified calibration -> paired retrospective scenario run."""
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


__all__ = ['run_approved_scenario', 'repeat_scenario', 'gap_scenario']
