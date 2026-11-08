"""Bounded deterministic lexical baseline over a small, reviewed domestic corpus."""
from collections import Counter
import math
import re

from smartbpm.rag_knowledge import DOMESTIC_SCOPES, KnowledgeError, digest, trusted

CONFIG = {'version': 'lexical-1.0', 'maximum_passages': 3, 'minimum_overlap': 1,
          'scope': 'domestic_factual', 'maximum_query_characters': 2000}
STOP = frozenset('a an the is are of to for in on and or by from with this that it as be not no domestic declarations declaration process knowledge evidence activity historical general'.split())
ALIASES = {'repetition':'repeat', 'repeated':'repeat', 'repeats':'repeat', 'resubmission':'repeat',
           'resubmissions':'repeat', 'resubmit':'repeat', 'submissions':'submit', 'submitted':'submit',
           'rejections':'reject', 'rejection':'reject', 'rejected':'reject', 'approval':'approve',
           'approvals':'approve', 'approved':'approve', 'permission':'permit', 'permits':'permit',
           'departments':'department', 'years':'year', 'bottlenecks':'bottleneck'}


def tokens(text):
    return [ALIASES.get(word, word) for word in re.findall(r'[a-z]+', text.lower()) if word not in STOP]


def query_for(package):
    """Only bounded kinds/activity labels; no histories, case IDs or ML rows."""
    parts = []
    for item in package['evidence']:
        parts.extend([item['kind'].replace('_', ' '), *item['activities']])
        if item['kind'] == 'repetition':
            parts.append('repeat submission rejection required controls')
        elif item['kind'] == 'observed_gap':
            parts.append('approval payment throughput bottleneck')
    return ' '.join(parts)[:CONFIG['maximum_query_characters']]


def retrieve_passages(knowledge, query, maximum=3):
    if not isinstance(query, str) or len(query) > CONFIG['maximum_query_characters'] or type(maximum) is not int or not 1 <= maximum <= 3:
        raise KnowledgeError('Invalid retrieval query or passage limit')
    if re.search(r'\binternational\b', query, re.I) and not re.search(r'\bdomestic\b', query, re.I):
        return []
    records = [r for r in knowledge['records'] if trusted(r) and r['scope'] in DOMESTIC_SCOPES]
    terms = set(tokens(query))
    documents = [Counter(tokens(r['title'] + ' ' + r['text'])) for r in records]
    scored = []
    for record, counts in zip(records, documents):
        overlap = terms & counts.keys()
        if len(overlap) < CONFIG['minimum_overlap']:
            continue
        score = sum((1 + math.log(counts[t])) * (1 + math.log((len(records)+1)/(1+sum(t in d for d in documents)))) for t in overlap)
        scored.append((score, record))
    # Scores rank lexical matches; never present them as factual confidence.
    return [r.copy() for _,r in sorted(scored, key=lambda x:(-x[0], x[1]['passage_id']))[:maximum]]


def retrieve_context(knowledge, package):
    query = query_for(package)
    context = {'version': '1.0', 'knowledge_version': knowledge['version'],
               'evidence_package_id': package['package_id'], 'config': CONFIG.copy(), 'query': query,
               'passages': retrieve_passages(knowledge, query),
               'sources': knowledge['sources']}
    context['context_id'] = digest(context)
    return context
