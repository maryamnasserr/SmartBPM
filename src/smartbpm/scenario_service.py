"""Approved recommendation -> verified calibration -> paired sensitivity run."""
from smartbpm.simulation.repeat_scenario import ENGINE, calibrate, baseline_check, compare
from smartbpm.simulation_interventions import approved_specs, intervention_for_simulation
from smartbpm.research_traceability import build_traceability, validate_research_trace


def run_approved_scenario(root, repository, recommendation_id, scenario_name, number=2000,
                          seeds=(31001,31002,31003,31004,31005)):
    spec = next((s for s in approved_specs(repository, engine=ENGINE)
                 if s['recommendation_id'] == recommendation_id), None)
    if spec is None or not spec['simulation_ready']:
        raise ValueError('Select a currently approved, non-mock, supported recommendation')
    model, reference = calibrate(root, spec['target_activity'], spec['scope'], spec['dataset_sha256'])
    approved = intervention_for_simulation(repository, recommendation_id, engine=ENGINE,
        dataset_sha256=spec['dataset_sha256'], model=model, scenario_name=scenario_name)
    validation = baseline_check(model, reference)
    if not validation['reconstruction_ok'] or not validation['all_sampling_criteria_met']:
        raise ValueError('Retrospective baseline fidelity checks failed; no scenario comparison published')
    report, baseline_events, scenario_events = compare(model, approved['scenario']['relative_change'], number, seeds)
    # Recheck current approval after the run; a stale export is never authority.
    current = intervention_for_simulation(repository, recommendation_id, engine=ENGINE,
        dataset_sha256=spec['dataset_sha256'], model=model, scenario_name=scenario_name)
    if current != approved:
        raise ValueError('Approval or intervention changed during execution; run again after review')
    report.update(intervention=approved, baseline_validation=validation,
                  recommendation_id=recommendation_id, scenario_name=scenario_name)
    record = next(r for r in repository.recommendations() if r['recommendation_id']==recommendation_id)
    report['research_trace'] = build_traceability(record, model, report)
    validate_research_trace(report)
    return report, baseline_events, scenario_events
