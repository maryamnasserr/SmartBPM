"""Single source of truth for interventions the LLM may propose and the engines that execute them.

The recommendation JSON schema enum, the prompt's allowed-change paragraph, approval rules and
scenario dispatch are all derived from (or checked against) this catalogue. Every listed type
is executable; anything else is rejected by schema validation.
"""
from types import MappingProxyType

from smartbpm.simulation.replay_parameters import MIN_AFFECTED_CASES as REPLAY_MIN_POOL_CASES  # noqa: F401 (§6, provisional; re-exported)

CATALOGUE_VERSION = '1.0'
RELATIVE_CHANGE_BOUNDS = MappingProxyType({'minimum': -0.5, 'exclusive_maximum': 0})
# Counterfactual trace replay (docs/simulation/SIMULATION_PROTOCOL.md §5-§6): each type's `replay_operator`.
REPLAY_MAPPING_VERSION = 'replay-mapping-1.0'

CATALOGUE = MappingProxyType({
    'repeat_probability_adjustment': MappingProxyType({
        'parameter': 'repeated_activity_probability',
        'evidence_kind': 'repetition',
        'evidence_target_field': 'activity',
        'parameter_units': 'case_fraction',
        'engine': 'historical-repeat-mixture-1.0',
        'replay_operator': 'O2',   # remove_rework(target = affected_activities[0], s = |relative_change|)
        'mechanism': ('Reweight historical histories: the probability that a sampled case repeats the target '
                      'activity becomes p * (1 + relative_change); conditional histories stay fixed.'),
        'prompt': ('repeat_probability_adjustment (parameter repeated_activity_probability): a hypothetical '
                   'reduction in the share of cases that repeat the target activity. Requires a repetition '
                   'finding for that target. A repeat is not necessarily adjacent.'),
        'support_reason': 'Retrospective reweighting sensitivity of historical histories; no causal duration estimate.',
    }),
    'observed_gap_scale_adjustment': MappingProxyType({
        'parameter': 'observed_gap_hours',
        'evidence_kind': 'observed_gap',
        'evidence_target_field': 'target',
        'parameter_units': 'hours_elapsed',
        'engine': 'observed-gap-scaling-1.0',
        'replay_operator': 'O1',   # scale_gap(affected_activities[0] -> [1], r = relative_change)
        'mechanism': ('Resample historical histories and multiply every recorded elapsed gap on the cited '
                      'source -> target transition by (1 + relative_change); routing and all other gaps stay fixed.'),
        'prompt': ('observed_gap_scale_adjustment (parameter observed_gap_hours): a hypothetical proportional '
                   'shortening of the recorded elapsed gap on one directly-follows transition. Requires an '
                   'observed_gap finding; include BOTH source and target in affected_activities and use the edge '
                   'target as target_activity. Observed gaps include waiting; they are not service or queue time.'),
        'support_reason': ('Retrospective transformation of recorded elapsed gaps on one transition; downstream '
                           'and causal responses are not modelled.'),
    }),
})


def types():
    return list(CATALOGUE)


def entry(intervention_type):
    if intervention_type not in CATALOGUE:
        raise ValueError('Intervention type is not in the executable catalogue')
    return CATALOGUE[intervention_type]


def engines():
    return sorted({item['engine'] for item in CATALOGUE.values()})


def replay_operator(intervention_type):
    """Trace-replay operator id for a type, or None when the type has none (reason `no_operator`)."""
    item = CATALOGUE.get(intervention_type) if isinstance(intervention_type, str) else None
    return item['replay_operator'] if item else None


def parameters():
    return [item['parameter'] for item in CATALOGUE.values()]


def prompt_paragraph():
    lines = ['Allowed interventions (the complete executable catalogue; nothing else is accepted):']
    lines += ['- ' + item['prompt'] for item in CATALOGUE.values()]
    lines.append('Each executes only as a retrospective what-if over recorded histories, never as a causal or '
                 'operational duration effect.')
    return '\n'.join(lines)


def binding_problem(intervention_type, binding):
    """Return why cited evidence cannot calibrate the engine, or None when it can."""
    facts = binding.get('facts', {}) if binding else {}
    if intervention_type == 'repeat_probability_adjustment':
        if not 0 < facts.get('cases', 0) < facts.get('cohort_cases', 0):
            return 'Simulation approval requires both repeated and nonrepeated historical cases'
        return None
    if intervention_type == 'observed_gap_scale_adjustment':
        if not facts.get('source') or not facts.get('target') or not facts.get('case_count', 0) > 0 \
                or not facts.get('median_hours', 0) > 0:
            return ('Observed-gap approval requires transition evidence with source, target, case_count > 0 and '
                    'positive median gap; unsupported binding')
        return None
    return 'Intervention type is unsupported'
