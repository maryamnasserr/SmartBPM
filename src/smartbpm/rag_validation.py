"""Validate source snapshots and exact structured citation joins, offline."""
import re
from smartbpm.rag_knowledge import KnowledgeError, digest, trusted, validate_record, safe_url


def validate_context(context, package_id=None, *, require_passages=False):
    try:
        if not isinstance(context, dict) or context['version'] != '1.0':
            raise KnowledgeError('Invalid RAG context version')
        if context['context_id'] != digest({k:v for k,v in context.items() if k != 'context_id'}):
            raise KnowledgeError('RAG context integrity failure')
        if not all(re.fullmatch(r'[a-f0-9]{64}', context[k]) for k in ('knowledge_version', 'evidence_package_id')):
            raise KnowledgeError('Invalid RAG version or evidence identifier')
        if package_id is not None and context['evidence_package_id'] != package_id:
            raise KnowledgeError('RAG context belongs to different analytical evidence')
        if not isinstance(context['query'], str) or len(context['query']) > 2000 or not isinstance(context['config'], dict):
            raise KnowledgeError('Invalid RAG retrieval configuration')
        passages = context['passages']
        if not isinstance(passages, list) or len(passages) > 3 or (require_passages and not passages):
            raise KnowledgeError('No relevant approved knowledge; disable RAG explicitly or select different evidence')
        ids = set()
        for passage in passages:
            validate_record(passage)
            source = context['sources'].get(passage['source_id'])
            if not trusted(passage) or passage['passage_id'] in ids:
                raise KnowledgeError('Untrusted or duplicate retrieved passage')
            if (not isinstance(source, dict) or source.get('url') != passage['source_url']
                    or not safe_url(source['url']) or source.get('review_status') != 'verified_factual_context'):
                raise KnowledgeError('Invalid retrieved source reference')
            ids.add(passage['passage_id'])
    except (KeyError, TypeError, AttributeError):
        raise KnowledgeError('Malformed RAG context') from None
    return context


def validate_citations(output, context=None):
    if context is not None:
        validate_context(context, require_passages=True)
    allowed = {(p['source_id'],p['passage_id']) for p in context['passages']} if context else set()
    for rec in output['recommendations']:
        refs = rec.get('source_citations', [])
        if context is not None and not refs:
            raise KnowledgeError('RAG recommendation requires retrieved source citations')
        if refs and context is None:
            raise KnowledgeError('Source citations require a saved RAG context')
        for ref in refs:
            if (ref['source_id'],ref['passage_id']) not in allowed:
                raise KnowledgeError('Citation does not refer to a retrieved passage')
        # External references belong in structured fields, never free-form URLs or IDs.
        prose = ' '.join([rec[k] for k in ('title','suggested_change','expected_mechanism')] +
                         rec['assumptions'] + rec['risks'] + rec['uncertainty'])
        if re.search(r'https?://|\bS\d+\b|\b[A-Z]+-\d{3}\b', prose):
            raise KnowledgeError('Put external citations only in source_citations')
    if re.search(r'https?://|\bS\d+\b|\b[A-Z]+-\d{3}\b', output['abstention_reason']):
        raise KnowledgeError('Abstention must not contain unvalidated external citations')


def retrieval_citation_summary(context, citations):
    """Retrieved vs cited passage references ('source_id/passage_id'), for display and audit."""
    retrieved = [f"{p['source_id']}/{p['passage_id']}" for p in (context or {}).get('passages', [])]
    cited = [f"{c['source_id']}/{c['passage_id']}" for c in citations or []]
    return {'retrieved': retrieved, 'cited': cited, 'uncited': [r for r in retrieved if r not in cited],
            'cited_subset_of_retrieved': set(cited) <= set(retrieved)}
