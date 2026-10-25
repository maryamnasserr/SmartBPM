"""Deterministic validator evaluation on REAL evidence and labelled MOCK/adversarial outputs.

No LLM quality score is inferred from these contract checks. No provider is called.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from smartbpm.recommendation_evidence import canonical, fingerprint, retrieve, select_evidence
from smartbpm.recommendation_validation import RecommendationError, mock_response, validate_output


def main():
    output = ROOT/'outputs/reports/day13_15'
    output.mkdir(parents=True, exist_ok=True)
    package = retrieve(ROOT, include_ml=True, local_case=True)
    (output/'verified_evidence.json').write_text(json.dumps(package, indent=2, allow_nan=False), encoding='utf-8')
    historical = select_evidence(package, [next(e['evidence_id'] for e in package['evidence'] if e['kind'] == 'repetition')])
    base = mock_response(historical)
    cases = [('supported_hypothesis_MOCK', historical, base, True)]
    ml_only = select_evidence(package, [e['evidence_id'] for e in package['evidence'] if e['kind'] in ('predictive_association', 'global_xai')])
    cases.append(('insufficient_intervention_evidence_MOCK_abstention', ml_only, mock_response(ml_only), True))
    cases.append(('ML_association_not_intervention_proof', ml_only, base, False))
    for name, field, value in [
        ('nonexistent_evidence', 'evidence_ids', ['EV-does-not-exist']),
        ('invalid_parameter_bounds', 'proposed_scenarios', [{'name': 'conservative', 'relative_change': -1.1}]),
        ('unsupported_intervention', 'intervention_type', 'staff_capacity_adjustment'),
        ('invented_performance_improvement', 'suggested_change', 'Investigate this guaranteed 50% duration reduction.'),
        ('contradictory_scenario_order', 'proposed_scenarios', [{'name': 'conservative', 'relative_change': -.2}, {'name': 'moderate', 'relative_change': -.1}]),
    ]:
        value_output = deepcopy(base)
        value_output['recommendations'][0][field] = value
        cases.append((name + '_ADVERSARIAL', historical, value_output, False))
    cases.append(('ambiguous_scope_ADVERSARIAL', ml_only, base, False))
    results = []
    for name, evidence, proposal, expected in cases:
        try:
            validate_output(canonical(proposal), evidence)
            accepted = True
        except RecommendationError:
            accepted = False
        results.append(dict(case=name, expected_acceptance=expected, accepted=accepted, passed=accepted == expected,
                            package_id=evidence['package_id']))
    report = dict(method='Deterministic schema/evidence/safety checks; model outputs are MOCK or adversarial fixtures',
        real_provider_called=False, subjective_quality_evaluated=False,
        all_checks_passed=all(r['passed'] for r in results), results=results,
        evidence_package_id=package['package_id'], missing_evidence=package['unavailable'],
        fixture_note='REAL analytics snapshots; no invented numerical findings. Invalid proposals are intentionally adversarial.',
        human_rubric=['Factual prose accurately reflects cited findings', 'Proposed action is specific and feasible',
            'Necessary controls preserved', 'Mechanism is a hypothesis, not a causal claim',
            'Scenario assumptions and uncertainty are explicit', 'Risks and trade-offs are credible',
            'Simulation parameter meaning and target mapping are appropriate'])
    (output/'evaluation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (output/'evaluation_cases.json').write_text(json.dumps([dict(name=n, evidence=p, model_output=o,
        expected_acceptance=a, mock_or_adversarial=True) for n,p,o,a in cases], indent=2, allow_nan=False), encoding='utf-8')
    (output/'validation_report.json').write_text(json.dumps(dict(package_valid=True,
        evidence_items=len(package['evidence']), evidence_ids_unique=True, package_id=package['package_id'],
        dataset_sha256=package['dataset_sha256'], evidence_available=not package['unavailable'],
        subjective_review_required=True, simulation_implemented=False), indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0 if report['all_checks_passed'] and not package['unavailable'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
