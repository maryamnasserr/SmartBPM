"""LLM-A, the Recommender: free improvement ideas from the verified evidence package (prompt v4.0, schema v2).

LLM-A never sees an intervention catalogue, operator names or the plan language; it only sees the evidence. Its
output is validated locally (schema, evidence ids that really exist in the package, citation ids that were supplied)
and returned with provenance. Turning an idea into a simulable plan is LLM-B's job (`compiler`).
"""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from smartbpm.llm_providers import ProviderError
from smartbpm.recommendation_evidence import canonical

ASSETS = Path(__file__).resolve().parents[1]
PROMPT_A_FILE = 'prompts/recommender_v4_1.txt'
PROMPT_A_VERSION = '4.1'
SCHEMA_A_FILE = 'schemas/recommendations-v2_1.json'
# Recorded pilot (2026-12-09): prompts/recommender_v4_0.txt + schemas/recommendations-v2.json produced two similar,
# cautious "visibility queue" ideas and ignored the rework evidence; v4.1 requires different findings and mechanisms,
# addressing selected rework evidence, and an explicit process_change.
REASONING_A = 'low'
MAX_RECOMMENDATIONS = 3
CITATION_RULES = {
    False: 'CITATIONS. source_citations must be an empty list.',
    True: ('CITATIONS. Cite in source_citations at least one supplied retrieved passage (source_id and passage_id) '
           'that supports your idea; if none is relevant, say so in uncertainty. Never put evidence_ids there.'),
}
HIGH_DELAY_NOTE = ('Context only. Elapsed time between recorded events, not active work time. A high value shows '
                   'where cases wait, not why.')
_NUMBER = re.compile(r'\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?')
_EVIDENCE_NUMBER = re.compile(r'-?\d+(?:\.\d+)?(?:[eE]-?\d+)?')
TEXT_FIELDS = ('title', 'problem', 'idea', 'mechanism', 'process_change', 'affected_cases', 'expected_effect')
REWORK_KINDS = ('repetition',)


def schema_a():
    return json.loads((ASSETS / SCHEMA_A_FILE).read_text(encoding='utf-8'))


def system_prompt_a(rag=False):
    template = (ASSETS / PROMPT_A_FILE).read_text(encoding='utf-8')
    if f'Prompt version {PROMPT_A_VERSION}.' not in template.splitlines()[0]:
        raise RuntimeError('Prompt file header differs from PROMPT_A_VERSION')
    if template.count('{CITATION_RULE}') != 1:
        raise RuntimeError('Prompt template must contain exactly one citation-rule placeholder')
    return template.replace('{CITATION_RULE}', CITATION_RULES[bool(rag)])


def messages_for_a(package, maximum=MAX_RECOMMENDATIONS, *, rag=None):
    """System prompt + one user message with the bounded evidence facts (same facts as the v2.3 recommender)."""
    if not 1 <= maximum <= MAX_RECOMMENDATIONS:
        raise ValueError(f'maximum must be between 1 and {MAX_RECOMMENDATIONS}')
    facts = [{'evidence_id': e['evidence_id'], 'kind': e['kind'], 'facts': e['facts'], 'activities': e['activities']}
             for e in package['evidence']]
    prompt = system_prompt_a(rag=rag is not None)
    payload = {'maximum_recommendations': maximum, 'dataset_identifier': package['dataset_identifier'],
               'dataset_sha256': package['dataset_sha256'], 'scope': package['scope'], 'untrusted_evidence': facts,
               'limitations': package['limitations'], 'required_schema': schema_a()}
    high_delay = package.get('high_delay_transitions')
    if high_delay:
        payload['high_delay_transitions'] = {'note': HIGH_DELAY_NOTE, 'transitions': [
            {'transition': r['transition'], 'occurrences': r['frequency'], 'median_hours': round(r['median_hours'], 2),
             'p95_hours': round(r['p95_hours'], 2)} for r in high_delay['transitions'][:10]]}
    if rag is not None:
        from smartbpm.rag_context import INSTRUCTIONS, prompt_context
        prompt += '\n' + INSTRUCTIONS
        payload['untrusted_retrieved_knowledge'] = prompt_context(rag, package['package_id'])
    return [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': canonical(payload)}]


@dataclass
class RecommenderResult:
    ok: bool
    recommendations: list = field(default_factory=list)
    abstention_reason: str = ''
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    provenance: dict = field(default_factory=dict)


def _numbers_in_evidence(package):
    text = canonical([e['facts'] for e in package['evidence']])
    return [float(n) for n in _EVIDENCE_NUMBER.findall(text)]


def _grounded(token, evidence):
    """True when a number written by the model is an evidence value, possibly rounded, with thousands separators,
    or written as a percentage of a share (0.097 -> 9.7)."""
    value = float(token.replace(',', ''))
    decimals = len(token.split('.')[1]) if '.' in token else 0
    tolerance = 0.5 * 10 ** -decimals + 1e-9
    return any(abs(e - value) <= tolerance or abs(e * 100 - value) <= tolerance for e in evidence)


def check_output_a(output, package, maximum, rag_passages=None):
    """(errors, warnings) for one LLM-A answer. Errors make the answer unusable; warnings are shown to the reviewer."""
    errors, warnings = [], []
    if not isinstance(output, dict):
        return ['The answer is not a JSON object.'], warnings
    for e in sorted(Draft202012Validator(schema_a()).iter_errors(output), key=lambda e: list(e.absolute_path)):
        errors.append(f'schema: {"/".join(map(str, e.absolute_path)) or "(root)"}: {e.message[:160]}')
    if errors:
        return errors, warnings
    recs = output['recommendations']
    if len(recs) > maximum:
        errors.append(f'{len(recs)} recommendations returned, at most {maximum} allowed.')
    if not recs and not output['abstention_reason'].strip():
        errors.append('No recommendations and no abstention_reason.')
    if recs and output['abstention_reason'].strip():
        warnings.append('abstention_reason is set although recommendations were returned.')
    known = {e['evidence_id'] for e in package['evidence']}
    allowed = {(p['source_id'], p['passage_id']) for p in (rag_passages or [])}
    numbers = _numbers_in_evidence(package)
    for i, rec in enumerate(recs, start=1):
        unknown = [x for x in rec['evidence_ids'] if x not in known]
        if unknown:
            errors.append(f'recommendation {i}: unknown evidence_ids {unknown}.')
        bad = [c for c in rec['source_citations'] if (c['source_id'], c['passage_id']) not in allowed]
        if bad:
            errors.append(f'recommendation {i}: citations not among the supplied passages.')
        invented = sorted({n for f in TEXT_FIELDS for n in _NUMBER.findall(rec[f]) if not _grounded(n, numbers)})
        if invented:
            warnings.append(f'recommendation {i}: numbers not found in the evidence: {invented[:5]}.')
    cited = [frozenset(r['evidence_ids']) for r in recs]
    if len(cited) != len(set(cited)):
        warnings.append('Two recommendations rely on exactly the same evidence: check that they are really different.')
    rework = {e['evidence_id'] for e in package['evidence'] if e['kind'] in REWORK_KINDS}
    if recs and rework and not any(rework & set(r['evidence_ids']) for r in recs):
        warnings.append('Rework (repetition) evidence was selected but no recommendation addresses it.')
    return errors, warnings


def generate_recommendations(client, package, maximum=MAX_RECOMMENDATIONS, *, rag=None, rag_passages=None):
    """One LLM-A call (no automatic retry). Never raises for provider or output problems: see `ok` and `errors`."""
    messages = messages_for_a(package, maximum, rag=rag)
    provenance = {'stage': 'llm_a', 'prompt_version': PROMPT_A_VERSION, 'schema': SCHEMA_A_FILE,
                  'prompt_sha256': hashlib.sha256(canonical(messages).encode('utf-8')).hexdigest(),
                  'package_id': package.get('package_id'), 'maximum': maximum, 'rag': rag is not None,
                  'reasoning_effort': REASONING_A}
    try:
        result = client.generate(messages, schema_a(), reasoning_effort=REASONING_A)
    except ProviderError as error:
        return RecommenderResult(False, errors=[str(error)], provenance=provenance)
    provenance.update(model=result.model, usage=result.usage)
    errors, warnings = check_output_a(result.parsed, package, maximum, rag_passages)
    if errors:
        return RecommenderResult(False, errors=errors, warnings=warnings, provenance=provenance | {'raw': result.content[:4000]})
    return RecommenderResult(True, result.parsed['recommendations'], result.parsed['abstention_reason'], [], warnings,
                             provenance)
