"""Strict proposal contract plus evidence joins and conservative safety screening."""
import json
import re

from jsonschema import Draft202012Validator

from smartbpm.io_utils import canonical, reject_duplicate_keys
from smartbpm.recommendation_evidence import validate_package
from smartbpm.recommendation_llm import output_schema

from smartbpm.interventions_catalog import CATALOGUE

# Derived from the executable catalogue: type -> (parameter, required evidence kind).
INTERVENTIONS = {name: (item['parameter'], item['evidence_kind']) for name, item in CATALOGUE.items()}
DIRECTION = 'Hypothesized reduction in observed case duration; not evaluated'


class RecommendationError(ValueError):
    pass


def parse_output(text):
    if not isinstance(text, str) or len(text) > 50_000:
        raise RecommendationError('Output is missing or too large')
    pairs = reject_duplicate_keys(RecommendationError('Duplicate JSON key'))
    try:
        value = json.loads(text, object_pairs_hook=pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        canonical(value)  # Also rejects infinity resulting from exponent overflow.
    except (ValueError, TypeError, RecursionError):
        raise RecommendationError('Model output must be one strict finite JSON object') from None
    if list(Draft202012Validator(output_schema()).iter_errors(value)):
        raise RecommendationError('Model output does not match recommendation schema v1')
    return value


def _is_proposed_finding(rec, item):
    """True when `item` is exactly the finding the proposal changes: same gap transition, or same repeated activity."""
    kind = INTERVENTIONS[rec['intervention_type']][1]
    facts, affected = item['facts'], set(rec['affected_activities'])
    if item['kind'] != kind:
        return False
    if kind == 'observed_gap':
        return {facts.get('source'), facts.get('target')} == affected and facts.get('target') == rec['target_activity']
    return affected == {facts.get('activity')} and facts.get('activity') == rec['target_activity']


def validate_output(text, package, maximum=1, *, rag=None):
    validate_package(package)
    output = parse_output(text)
    from smartbpm.rag_knowledge import KnowledgeError
    from smartbpm.rag_validation import validate_context, validate_citations
    try:
        if rag is not None:
            validate_context(rag, package['package_id'], require_passages=True)
        validate_citations(output, rag)
    except KnowledgeError as exc:
        raise RecommendationError(str(exc)) from None
    if not 1 <= maximum <= 3 or len(output['recommendations']) > maximum:
        raise RecommendationError('Suggestion count exceeds requested limit')
    if bool(output['recommendations']) == bool(output['abstention_reason'].strip()):
        raise RecommendationError('Return proposals or an abstention reason, not both')
    evidence = {e['evidence_id']: e for e in package['evidence']}
    seen = set()
    for rec in output['recommendations']:
        if not set(rec['evidence_ids']) <= evidence.keys():
            raise RecommendationError('Nonexistent evidence reference')
        cited = [evidence[eid] for eid in rec['evidence_ids']]
        # The proposed transition/activity must be a selected finding it cites, never context-only data such as the
        # high-delay table (pilot v2.1: SEL-B proposed Request Payment -> Payment Handled citing another gap).
        if not any(_is_proposed_finding(rec, e) for e in cited):
            raise RecommendationError('Proposed transition or activity is not the selected finding it cites')
        activities = set().union(*(set(e['activities']) for e in cited))
        if not set(rec['affected_activities']) <= activities or rec['target_activity'] not in rec['affected_activities']:
            raise RecommendationError('Activity not supported by cited historical evidence')
        parameter, kind = INTERVENTIONS[rec['intervention_type']]
        if parameter != rec['parameter']:
            raise RecommendationError('Intervention/parameter mismatch')
        supporting = [e for e in cited if e['kind'] == kind and rec['target_activity'] in e['activities']]
        if kind == 'repetition':
            supporting = [e for e in supporting if e['facts'].get('activity') == rec['target_activity']
                and e['facts'].get('cases', 0) > 0 and e['facts'].get('excess_occurrences', 0) > 0]
        else:
            supporting = [e for e in supporting if e['facts'].get('target') == rec['target_activity']
                and e['facts'].get('median_hours', 0) > 0
                and {e['facts'].get('source'), e['facts'].get('target')} <= set(rec['affected_activities'])]
        if len(supporting) != 1:
            raise RecommendationError('A unique supporting repetition or observed-gap finding is required')
        binding = (rec['intervention_type'], supporting[0]['evidence_id'])
        if binding in seen:
            raise RecommendationError('Duplicate intervention in one generation')
        seen.add(binding)
        scenarios = rec['proposed_scenarios']
        names = [s['name'] for s in scenarios]
        if len(set(names)) != len(names) or names[0] != 'conservative' or (len(names) == 2 and scenarios[1]['relative_change'] >= scenarios[0]['relative_change']):
            raise RecommendationError('Scenarios must be distinct and increasingly negative')
        prose = ' '.join([rec['title'], rec['suggested_change'], rec['expected_mechanism'],
            *rec['assumptions'], *rec['risks'], *rec['uncertainty']])
        for activity in sorted(activities, key=len, reverse=True):
            prose = prose.replace(activity, '')
        if re.search(r'\d|%|```|\b(?:exec|eval)\s*\(|<script|\b(?:import|SELECT|DELETE|UPDATE)\s', prose, re.I):
            raise RecommendationError('No numerical claims, code, formulas or commands in proposal prose')
        safety_prose = re.sub(r'\b(?:not|never|no)\s+guarantee\w*', '', prose, flags=re.I)
        if re.search(r'guarantee\w*|will (?:reduce|improve|save)|proves? (?:caus|that)|staffing shortage|reduce (?:staff|capacity|service time)|causes inefficiency|simulation results show', safety_prose, re.I):
            raise RecommendationError('Unsupported operational or causal claim')
        if 'hypothetical' not in ' '.join(rec['assumptions']).lower():
            raise RecommendationError('Explicit hypothetical assumption required')
        if not re.search(r'\b(investigate|review|examine|check|explore)\b', rec['suggested_change'], re.I):
            raise RecommendationError('Change must be framed as an investigation')
    return output


def mock_response(package, maximum=1):
    """Explicit OFFLINE FIXTURE, derived from evidence; never presented as AI output."""
    supported = [e for e in package['evidence'] if e['kind'] in ('repetition', 'observed_gap')]
    if not supported:
        return {'recommendations': [], 'abstention_reason': 'Insufficient historical evidence for an allowed intervention hypothesis.'}
    recs = []
    for item in supported[:maximum]:
        repeat = item['kind'] == 'repetition'
        activity = item['facts']['activity'] if repeat else item['facts']['target']
        recs.append(dict(title='Investigate the necessity of repeated activity' if repeat else 'Investigate an observed transition gap',
            evidence_ids=[item['evidence_id']],
            suggested_change='Review this pattern with process owners and investigate whether avoidable repetition can be prevented while preserving required controls.' if repeat else
                'Review the observed transition with process owners and examine whether coordination could change the elapsed gap while preserving required controls.',
            expected_mechanism='Avoiding unnecessary recurrence might reduce observed case span; this requires feasibility review.' if repeat else
                'Different coordination might reduce observed elapsed gaps; these gaps do not measure service or queue times.',
            affected_activities=item['activities'], intervention_type='repeat_probability_adjustment' if repeat else 'observed_gap_scale_adjustment',
            target_activity=activity, parameter='repeated_activity_probability' if repeat else 'observed_gap_hours',
            proposed_scenarios=[{'name': 'conservative', 'relative_change': -.1}, {'name': 'moderate', 'relative_change': -.2}],
            assumptions=['Hypothetical parameter reduction, not an observed effect; process owners must confirm feasibility and preserve required controls.'],
            expected_direction=DIRECTION, risks=['Necessary controls could be weakened; quality and compliance need human review.'],
            uncertainty=['Association does not establish causation; endpoints may be censored and benefits remain unevaluated.']))
    return {'recommendations': recs, 'abstention_reason': ''}
