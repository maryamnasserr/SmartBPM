"""The former fixed interventions written as Pathway Change Programs.

These are NOT offered to the LLMs and NOT shown as options in the app. They exist for two reasons only:
  1. tests: the PCP engine must reproduce the numbers of the old operators (O1, O2, O5, O4) exactly;
  2. evaluation: the "old design" comparison arm (LLM chooses from a fixed list) is replayed through the same engine.
"""
import copy

DEFAULT_CHECK_HOURS = 4.0
DEFAULT_CHECK_SWEEP = (0.0, 4.0, 12.0, 24.0)
CHECK_ACTIVITY = 'Completeness check'


def _plan(recommendation_id, steps, applicability, assumptions=(), note=''):
    return {'recommendation_id': recommendation_id, 'plan_version': 1, 'parent_version': None, 'created_by': 'macro',
            'applicability': applicability, 'data_checks': [], 'case_selector': {'adoption_share': 1.0},
            'steps': list(steps), 'target_variant': [], 'assumptions': list(assumptions),
            'not_simulable_parts': [], 'fidelity_note': note}


def o1(source, target, relative_change, recommendation_id='O1'):
    """O1: every gap on source->target is multiplied by (1 + r)."""
    return _plan(recommendation_id, [{'op': 'SCALE_GAP', 'source': source, 'target': target,
                                      'relative_change': relative_change}], 'applicable',
                 note='macro O1 scale hand-over gap')


def o2(activity, share, recommendation_id='O2'):
    """O2: remove the resubmission loop on `activity` for a keyed share of eligible cases."""
    return _plan(recommendation_id, [{'op': 'CUT_LOOP', 'activity': activity, 'share': share}], 'applicable',
                 note='macro O2 remove rework loop')


def o5(activity, share, after, check_hours=DEFAULT_CHECK_HOURS, sweep=DEFAULT_CHECK_SWEEP, recommendation_id='O5'):
    """O5: O2 plus an early completeness check of `check_hours` after the first occurrence of `after`
    (in the old engine: added to the second event's gap of every case)."""
    steps = [{'op': 'CUT_LOOP', 'activity': activity, 'share': share},
             {'op': 'INSERT', 'activity': CHECK_ACTIVITY, 'after': after, 'timing_source': 'assumed',
              'value_hours': float(check_hours), 'sweep_hours': [float(h) for h in sweep],
              'reason': 'Duration of the new completeness check is not in the log (protocol default, swept).'}]
    return _plan(recommendation_id, steps, 'applicable_with_assumptions',
                 assumptions=[f'Completeness check takes {check_hours:g} h (swept {list(sweep)}).'],
                 note='macro O5 early completeness check')


def o4(plan, recommendation_id=None):
    """O4: the same plan, applied only to cases flagged by the ML model (out-of-fold predictions)."""
    targeted = copy.deepcopy(plan)
    targeted['case_selector']['ml_flagged'] = True
    targeted['recommendation_id'] = recommendation_id or f'{plan["recommendation_id"]}+O4'
    targeted['fidelity_note'] = (plan.get('fidelity_note', '') + '; macro O4 ML-targeted').lstrip('; ')
    return targeted


def none(recommendation_id='NONE'):
    """No intervention: an empty program."""
    return _plan(recommendation_id, [], 'no_change', note='macro: no intervention')
