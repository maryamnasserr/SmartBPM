"""LLM-B, the Planner: compiles ONE free recommendation into a Pathway Change Program (prompt c1.0).

Loop: the model may call the read-only data tools (`data_tools`, budget-limited), then returns a program; code adds
identity and provenance fields and runs the validator; validator errors go back to the model for at most
`max_repairs` repairs. `revise()` does the same for a reviewer instruction and returns the next plan version.
Every model call counts against a shared `CallBudget`. Nothing here simulates; see `executor.run_plan`.
"""
import copy
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

from smartbpm.llm_providers import ProviderError
from smartbpm.pathway.data_tools import TOOL_DEFINITIONS
from smartbpm.pathway.validator import load_schema, validate_plan
from smartbpm.recommendation_evidence import canonical

ASSETS = Path(__file__).resolve().parents[1]
PROMPT_B_FILE = 'prompts/compiler_c1_1.txt'
PROMPT_B_VERSION = 'c1.1'
# Recorded pilot (2026-12-09): prompts/compiler_c1_0.txt judged "pre-submission validation" not simulable because the
# share of preventable resubmissions is unknown and the check precedes the first step; c1.1 makes unknown sizes swept
# assumptions and models only the effect on recorded steps for parts outside them.
REASONING_B = 'medium'
MAX_REPAIRS = 2
MAX_TOOL_CALLS = 8
MAX_MODEL_CALLS = 14
CODE_FIELDS = ('recommendation_id', 'plan_version', 'parent_version', 'created_by', 'data_checks')
RECOMMENDATION_FIELDS = ('title', 'problem', 'idea', 'process_change', 'mechanism', 'affected_cases',
                         'expected_effect', 'controls_affected', 'needs_data_not_in_log', 'assumptions')
_STRIP = ('minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'minItems', 'maxItems', 'minLength',
          'description', '$schema', '$id', 'title')


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class CallBudget:
    """Hard limit on real model calls in one session (shared by LLM-A and LLM-B callers)."""
    limit: int
    used: int = 0

    def take(self):
        if self.used >= self.limit:
            raise BudgetExceeded(f'Model call budget of {self.limit} reached; nothing more was sent.')
        self.used += 1


def system_prompt_b():
    template = (ASSETS / PROMPT_B_FILE).read_text(encoding='utf-8')
    if f'Prompt version {PROMPT_B_VERSION}.' not in template.splitlines()[0]:
        raise RuntimeError('Prompt file header differs from PROMPT_B_VERSION')
    return template


def _inline(node, defs):
    if isinstance(node, list):
        return [_inline(n, defs) for n in node]
    if not isinstance(node, dict):
        return node
    if '$ref' in node:
        target = defs
        for part in node['$ref'].removeprefix('#/$defs/').split('/'):
            target = target[part]
        return _inline(copy.deepcopy(target), defs)
    out = {}
    for key, value in node.items():
        if key in _STRIP or key == '$defs':
            continue
        out['anyOf' if key == 'oneOf' else key] = _inline(value, defs)
    return out


def compiler_schema():
    """The PCP schema as the model fills it: code-owned fields removed, references inlined, oneOf -> anyOf and
    numeric/length bounds dropped (strict structured output); the full validator re-checks everything."""
    schema = load_schema()
    defs = schema.get('$defs', {})
    for key in CODE_FIELDS:
        schema['properties'].pop(key, None)
        if key in schema['required']:
            schema['required'].remove(key)
    return _inline(schema, defs)


@dataclass
class CompileResult:
    ok: bool
    plan: dict | None = None
    report: dict | None = None
    versions: list = field(default_factory=list)      # every program the model returned, with its validator report
    repairs: int = 0
    model_calls: int = 0
    tool_calls: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    provenance: dict = field(default_factory=dict)


def _recommendation_view(recommendation):
    return {k: recommendation[k] for k in RECOMMENDATION_FIELDS if k in recommendation}


def _payload(recommendation, profile, tools_available, extra=None):
    activities = [a for a, _ in sorted(profile.activity_cases.items(), key=lambda kv: (-kv[1], kv[0]))]
    payload = {'recommendation': _recommendation_view(recommendation), 'activities': activities,
               'case_attributes': list(profile.attributes), 'ml_flags_available': profile.has_ml_flags,
               'minimum_cases': profile.n_min, 'tools_available': tools_available,
               'output_schema': compiler_schema()}
    payload.update(extra or {})
    return payload


def _assemble(core, recommendation_id, version, parent, created_by, tool_calls):
    plan = {'recommendation_id': recommendation_id, 'plan_version': version, 'parent_version': parent,
            'created_by': created_by,
            'data_checks': [{'tool': c['tool'], 'args': c['arguments'] or {},
                             'finding': canonical(c['answer'])[:300]} for c in tool_calls]}
    plan.update({k: v for k, v in core.items() if k not in CODE_FIELDS})
    return plan


def _loop(client, messages, *, profile, tools, recommendation_id, version, parent, created_by, budget,
          max_repairs, use_tools):
    result = CompileResult(False)
    usage = {'input_tokens': 0, 'output_tokens': 0, 'reasoning_tokens': 0}
    start_calls = len(tools.calls) if tools is not None else 0
    schema = compiler_schema()
    model = None
    while result.model_calls < MAX_MODEL_CALLS:
        offer = use_tools and tools is not None and len(tools.calls) - start_calls < tools.max_calls
        try:
            if budget is not None:
                budget.take()
            answer = client.generate(messages, schema, tools=TOOL_DEFINITIONS if offer else None,
                                     reasoning_effort=REASONING_B)
        except (ProviderError, BudgetExceeded) as error:
            result.errors.append(str(error))
            break
        result.model_calls += 1
        model = answer.model or model
        for key in usage:
            usage[key] += (answer.usage or {}).get(key) or 0
        if answer.tool_calls:
            for call in answer.tool_calls:
                reply = tools.call(call['name'], call['arguments']) if tools is not None else {'error': 'No tools.'}
                messages.append({'type': 'function_call', 'call_id': call['call_id'], 'name': call['name'],
                                 'arguments': json.dumps(call['arguments'] or {})})
                messages.append({'type': 'function_call_output', 'call_id': call['call_id'],
                                 'output': json.dumps(reply)})
            continue
        calls = tools.calls[start_calls:] if tools is not None else []
        if not isinstance(answer.parsed, dict):
            problems = {'errors': [{'code': 'not_json', 'message': 'The answer was not a JSON object.'}]}
            result.versions.append({'plan': None, 'report': problems})
        else:
            plan = _assemble(answer.parsed, recommendation_id, version, parent, created_by, calls)
            report = validate_plan(plan, profile)
            result.versions.append({'plan': plan, 'report': report.to_dict()})
            result.plan, result.report = plan, report.to_dict()
            if report.valid:
                result.ok = True
                break
            problems = {'errors': report.to_dict()['errors']}
        if result.repairs >= max_repairs:
            result.errors.append('The program still had validator errors after the allowed repairs.')
            break
        result.repairs += 1
        messages.append({'role': 'assistant', 'content': answer.content or ''})
        messages.append({'role': 'user', 'content': canonical({'validator_feedback': problems,
                                                               'instruction': 'Fix exactly these problems and return '
                                                                              'the complete corrected program.'})})
    else:
        result.errors.append(f'Stopped after {MAX_MODEL_CALLS} model calls.')
    result.tool_calls = list(tools.calls[start_calls:]) if tools is not None else []
    result.provenance = {'stage': 'llm_b', 'prompt_version': PROMPT_B_VERSION, 'model': model, 'usage': usage,
                         'reasoning_effort': REASONING_B, 'tools_used': use_tools and tools is not None,
                         'prompt_sha256': hashlib.sha256(canonical(messages[:2]).encode('utf-8')).hexdigest()}
    return result


def compile_plan(client, recommendation, recommendation_id, profile, tools=None, *, budget=None,
                 max_repairs=MAX_REPAIRS, use_tools=True):
    """First plan (version 1) for one LLM-A recommendation. `use_tools=False` is the no-tools comparison arm."""
    messages = [{'role': 'system', 'content': system_prompt_b()},
                {'role': 'user', 'content': canonical(_payload(recommendation, profile, use_tools and tools is not None))}]
    return _loop(client, messages, profile=profile, tools=tools, recommendation_id=recommendation_id, version=1,
                 parent=None, created_by='llm_b', budget=budget, max_repairs=max_repairs, use_tools=use_tools)


def revise(client, plan, instruction, recommendation, profile, tools=None, *, budget=None, max_repairs=MAX_REPAIRS,
           use_tools=True):
    """Next plan version from a reviewer instruction (created_by llm_b_revision, parent = current version)."""
    current = {k: v for k, v in plan.items() if k not in CODE_FIELDS}
    extra = {'current_program': current, 'current_validator_report': validate_plan(plan, profile).to_dict(),
             'reviewer_instruction': str(instruction)[:2000]}
    messages = [{'role': 'system', 'content': system_prompt_b()},
                {'role': 'user', 'content': canonical(_payload(recommendation, profile, use_tools and tools is not None,
                                                               extra))}]
    return _loop(client, messages, profile=profile, tools=tools, recommendation_id=plan['recommendation_id'],
                 version=plan['plan_version'] + 1, parent=plan['plan_version'], created_by='llm_b_revision',
                 budget=budget, max_repairs=max_repairs, use_tools=use_tools)
