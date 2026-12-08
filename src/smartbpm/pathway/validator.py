"""Deterministic checks of a Pathway Change Program against the event log profile.

Returns machine-readable issues (code, step index, message) that are sent back to LLM-B in the repair loop and shown
in the dashboard, plus the outcome class computed by code (the plan's own `applicability` is only a claim):

    invalid                      at least one error
    no_change                    valid, empty program, nothing proposed (abstention / "do nothing")
    not_simulable                valid, no steps, but the recommendation had parts the log cannot represent
    partly_executable            steps are simulable and some parts are not (listed in not_simulable_parts)
    applicable_with_assumptions  every timing that is not in the data is an explicit, swept assumption
    applicable                   every timing comes from observed or estimated data

The validator reads only the profile (built from the earlier/training part of the log). It never runs a simulation.
"""
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from smartbpm.pathway.profile import LogProfile

PCP_SCHEMA_PATH = Path(__file__).with_name('pcp_schema.json')
VALIDATOR_VERSION = 'pcp-validator-1.0'
CONTROL_KEYWORDS = ('approve', 'reject')          # removing such a step removes a control → guardrail warning
EXPECTED_CASES_TOLERANCE = .10

ERROR_CODES = {
    'schema_invalid': 'The plan does not match the PCP schema.',
    'bad_version': 'plan_version > 1 needs a parent_version smaller than plan_version.',
    'unknown_activity': 'An activity is not in the event log and was not inserted by an earlier step.',
    'unknown_relation': 'The directly-follows relation does not occur in the event log.',
    'unknown_selector_value': 'A path group, variant id or attribute in the case selector does not exist.',
    'ml_flags_unavailable': 'The selector uses ML flags but no out-of-fold flags are available.',
    'selector_too_small': 'The case selector hits fewer cases than the minimum.',
    'pool_too_small': 'Too few real cases to take this timing from the data; mark it as an assumption.',
    'missing_assumption': 'An assumed timing needs value_hours, at least two sweep_hours and a reason; a chosen '
                          'share or change (CUT_LOOP, SCALE_GAP, PROB) needs at least two sweep_values and a reason.',
    'new_activity_needs_assumption': 'A new activity has no observed timing; use timing_source "assumed".',
    'unobserved_order': 'The new order or path does not occur often enough in the log.',
    'inconsistent_plan': 'The applicability claim contradicts the steps or not_simulable_parts.',
}
WARNING_CODES = {
    'removes_control_activity': 'The plan removes an approval/rejection step (a control): check the risk.',
    'expected_cases_mismatch': 'The expected_cases claim differs from the count computed from the data.',
    'applicability_mismatch': 'The claimed applicability differs from the class computed by the validator.',
    'value_not_in_sweep': 'The assumed value is not one of its sweep values.',
    'magnitude_without_sweep': 'A chosen share or change has no sweep_values; it is treated as a fixed estimate.',
}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    step: int | None = None
    detail: str = ''


@dataclass
class ValidationReport:
    outcome_class: str
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    selected_cases: int | None = None
    assumed_values: int = 0
    version: str = VALIDATOR_VERSION

    @property
    def valid(self):
        return not self.errors

    def to_dict(self):
        return {'valid': self.valid, 'outcome_class': self.outcome_class, 'selected_cases': self.selected_cases,
                'assumed_values': self.assumed_values, 'version': self.version,
                'errors': [asdict(e) for e in self.errors], 'warnings': [asdict(w) for w in self.warnings]}


def load_schema():
    return json.loads(PCP_SCHEMA_PATH.read_text(encoding='utf-8'))


_SCHEMA_VALIDATOR = None


def _schema_validator():
    global _SCHEMA_VALIDATOR
    if _SCHEMA_VALIDATOR is None:
        _SCHEMA_VALIDATOR = Draft202012Validator(load_schema())
    return _SCHEMA_VALIDATOR


def _issue(codes, code, step=None, detail=''):
    return Issue(code, codes[code], step, detail)


def _error(code, step=None, detail=''):
    return _issue(ERROR_CODES, code, step, detail)


def _warning(code, step=None, detail=''):
    return _issue(WARNING_CODES, code, step, detail)


def _is_control(activity):
    lowered = activity.lower()
    return any(word in lowered for word in CONTROL_KEYWORDS)


def _check_assumption(step, index, errors, warnings):
    """True when this step uses an assumed value (and checks that the assumption is complete)."""
    if step.get('timing_source') != 'assumed':
        return False
    value, sweep, reason = step.get('value_hours'), step.get('sweep_hours') or [], (step.get('reason') or '').strip()
    if value is None or len(sweep) < 2 or not reason:
        errors.append(_error('missing_assumption', index, step['op']))
    elif value not in sweep:
        warnings.append(_warning('value_not_in_sweep', index, f'{value} not in {sweep}'))
    return True


def _check_selector(selector, profile, errors, warnings):
    for activity in selector.get('contains', []) + selector.get('excludes', []):
        if not profile.has_activity(activity):
            errors.append(_error('unknown_activity', None, f'case_selector: {activity}'))
    known_groups, known_variants = set(profile.cases.path_group), set(profile.cases.variant_id)
    for group in selector.get('path_groups', []):
        if group not in known_groups:
            errors.append(_error('unknown_selector_value', None, f'path group: {group}'))
    for variant in selector.get('variant_ids', []):
        if variant not in known_variants:
            errors.append(_error('unknown_selector_value', None, f'variant id: {variant}'))
    for condition in selector.get('attribute_filters', []):
        if condition['name'] not in profile.attributes:
            errors.append(_error('unknown_selector_value', None, f'attribute: {condition["name"]}'))
    if selector.get('ml_flagged') and not profile.has_ml_flags:
        errors.append(_error('ml_flags_unavailable'))
        selector = {k: v for k, v in selector.items() if k != 'ml_flagged'}   # count the rest; report one cause only
    count = profile.count_cases(selector)
    if count < profile.n_min:
        errors.append(_error('selector_too_small', None, f'{count} cases < {profile.n_min}'))
    claimed = selector.get('expected_cases')
    if claimed is not None and abs(claimed - count) > max(5, EXPECTED_CASES_TOLERANCE * count):
        warnings.append(_warning('expected_cases_mismatch', None, f'claimed {claimed}, computed {count}'))
    return count


MAGNITUDE_FIELDS = {'CUT_LOOP': 'share', 'SCALE_GAP': 'relative_change', 'PROB': 'relative_change'}
LLM_CREATORS = ('llm_b', 'llm_b_revision')


def _check_magnitude(step, index, created_by, errors, warnings):
    """True when a share/change chosen by the planner is an explicit, swept assumption."""
    field = MAGNITUDE_FIELDS.get(step['op'])
    if field is None:
        return False
    sweep, reason = step.get('sweep_values') or [], (step.get('reason') or '').strip()
    if not sweep and not reason:
        if created_by in LLM_CREATORS:
            errors.append(_error('missing_assumption', index, f'{step["op"]} {field}'))
        else:
            warnings.append(_warning('magnitude_without_sweep', index, f'{step["op"]} {field}'))
        return False
    if len(sweep) < 2 or not reason:
        errors.append(_error('missing_assumption', index, f'{step["op"]} {field}'))
    elif step[field] not in sweep:
        warnings.append(_warning('value_not_in_sweep', index, f'{step[field]} not in {sweep}'))
    return True


def _check_step(step, index, profile, known, errors, warnings):
    """Checks one step; returns True when it relies on an assumed value. `known` grows with inserted activities."""
    op, n_min = step['op'], profile.n_min

    def need(activity):
        if activity not in known:
            errors.append(_error('unknown_activity', index, activity))
            return False
        return True

    if op == 'REMOVE':
        if need(step['activity']):
            if _is_control(step['activity']):
                warnings.append(_warning('removes_control_activity', index, step['activity']))
            if step['timing_source'] == 'observed':
                pair, pool = profile.bypass_cases(step['activity'])
                if pool < n_min:
                    errors.append(_error('pool_too_small', index,
                                         f'direct {pair[0]} -> {pair[1]}: {pool} cases' if pair else 'no neighbours'))
        return _check_assumption(step, index, errors, warnings)
    if op == 'INSERT':
        need(step['after'])
        new = not profile.has_activity(step['activity'])
        if step['timing_source'] == 'observed':
            if new:
                errors.append(_error('new_activity_needs_assumption', index, step['activity']))
            elif profile.edge_cases(step['after'], step['activity']) < n_min:
                errors.append(_error('pool_too_small', index, f'{step["after"]} -> {step["activity"]}'))
        known.add(step['activity'])
        return _check_assumption(step, index, errors, warnings)
    if op in ('SCALE_GAP', 'PROB', 'PARALLEL', 'REORDER'):
        source, target = (step['source'], step['target']) if op in ('SCALE_GAP', 'PROB') else (step['first'], step['second'])
        if need(source) & need(target):
            cases = profile.edge_cases(source, target)
            if cases == 0:
                errors.append(_error('unknown_relation', index, f'{source} -> {target}'))
            elif cases < n_min:
                errors.append(_error('pool_too_small', index, f'{source} -> {target}: {cases} cases'))
            elif op == 'REORDER' and profile.edge_cases(target, source) < n_min:
                errors.append(_error('unobserved_order', index,
                                     f'{target} -> {source}: {profile.edge_cases(target, source)} cases'))
        return False
    if op == 'CUT_LOOP':
        if need(step['activity']):
            loops = profile.repeat_cases.get(step['activity'], 0)
            if loops < n_min:
                errors.append(_error('pool_too_small', index, f'{loops} cases repeat {step["activity"]}'))
        return False
    if op == 'REROUTE':
        path = step['to_path']
        ok = all([need(a) for a in [step['from_activity'], *path]])
        if ok:
            if path[0] != step['from_activity']:
                errors.append(_error('inconsistent_plan', index, 'to_path must start with from_activity'))
            else:
                cases = profile.path_cases(step['from_activity'], path)
                if cases < n_min:
                    errors.append(_error('unobserved_order', index, f'path followed by {cases} cases'))
        return False
    raise ValueError(f'unhandled op {op}')        # unreachable after schema validation


def _outcome(plan, uses_assumptions):
    if not plan['steps']:
        return 'not_simulable' if plan['not_simulable_parts'] else 'no_change'
    if plan['not_simulable_parts']:
        return 'partly_executable'
    return 'applicable_with_assumptions' if uses_assumptions else 'applicable'


def validate_plan(plan, profile: LogProfile):
    """Validate one PCP. Never raises for a bad plan: every problem becomes an Issue."""
    schema_errors = sorted(_schema_validator().iter_errors(plan), key=lambda e: list(e.absolute_path))
    if schema_errors:
        return ValidationReport('invalid', errors=[
            _error('schema_invalid', None, f'{"/".join(map(str, e.absolute_path)) or "(root)"}: {e.message[:200]}')
            for e in schema_errors])
    errors, warnings = [], []
    version, parent = plan['plan_version'], plan.get('parent_version')
    if version > 1 and (parent is None or parent >= version):
        errors.append(_error('bad_version', None, f'plan_version {version}, parent_version {parent}'))
    selected = _check_selector(plan['case_selector'], profile, errors, warnings)
    known = set(profile.activity_cases)
    assumed = sum(_check_step(step, i, profile, known, errors, warnings)
                  + _check_magnitude(step, i, plan['created_by'], errors, warnings)
                  for i, step in enumerate(plan['steps']))
    claim = plan['applicability']
    if claim in ('not_simulable', 'no_change') and plan['steps']:
        errors.append(_error('inconsistent_plan', None, f'{claim} with {len(plan["steps"])} steps'))
    if claim == 'not_simulable' and not plan['not_simulable_parts']:
        errors.append(_error('inconsistent_plan', None, 'not_simulable needs not_simulable_parts'))
    if claim not in ('not_simulable', 'no_change') and not plan['steps']:
        errors.append(_error('inconsistent_plan', None, f'{claim} without steps'))
    outcome = 'invalid' if errors else _outcome(plan, assumed > 0)
    if not errors and outcome != claim:
        warnings.append(_warning('applicability_mismatch', None, f'claimed {claim}, computed {outcome}'))
    return ValidationReport(outcome, errors, warnings, selected, int(assumed))
