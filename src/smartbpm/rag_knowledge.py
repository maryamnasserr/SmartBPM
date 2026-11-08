"""Strict local corpus loading. No document execution, downloads or event-log reads."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

DOMESTIC_SCOPES = frozenset({'domestic', 'declarations_general', 'dataset_general', 'challenge_general'})
SCOPES = DOMESTIC_SCOPES | {'international_and_permit', 'repository_index'}
CATEGORIES = {'official_process', 'verified_domestic', 'verified_third_party', 'academic_method', 'unverified'}
REQUIRED = {'passage_id', 'source_id', 'title', 'source_url', 'scope', 'authority', 'locator',
            'text', 'limitations', 'category', 'verification_status', 'reuse_review', 'retrieval_eligible'}


class KnowledgeError(ValueError):
    """A safe, actionable local knowledge error."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise KnowledgeError('Duplicate JSON key in knowledge data')
            result[key] = value
        return result
    try:
        value = json.loads(text, object_pairs_hook=pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        canonical(value)
        return value
    except (ValueError, TypeError, RecursionError):
        raise KnowledgeError('Malformed or nonfinite knowledge JSON') from None


def safe_url(value):
    if not isinstance(value, str) or len(value) > 1000 or any(c.isspace() for c in value):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme == 'https' and bool(parts.hostname) and not parts.username and not parts.password
    except ValueError:
        return False


def validate_record(record):
    if not isinstance(record, dict) or not REQUIRED <= record.keys():
        raise KnowledgeError('Knowledge record is missing required metadata')
    for name in REQUIRED - {'retrieval_eligible'}:
        if not isinstance(record[name], str) or not record[name].strip():
            raise KnowledgeError('Knowledge metadata must contain nonblank strings')
    if not re.fullmatch(r'[A-Z]+-[0-9]{3}', record['passage_id']) or not re.fullmatch(r'S[1-9][0-9]*', record['source_id']):
        raise KnowledgeError('Invalid stable source or passage identifier')
    if not safe_url(record['source_url']) or record['scope'] not in SCOPES or record['category'] not in CATEGORIES:
        raise KnowledgeError('Invalid knowledge URL, process scope or category')
    if type(record['retrieval_eligible']) is not bool or len(record['text']) > 1200 or any(len(record[k]) > 2000 for k in REQUIRED - {'retrieval_eligible'}):
        raise KnowledgeError('Invalid knowledge field type or size')
    return record


def trusted(record):
    """Human source review is explicit; eligibility alone never grants trust."""
    return (record['retrieval_eligible'] is True
            and record['verification_status'] == 'source_verified'
            and record['reuse_review'] == 'short_factual_paraphrase_only'
            and record['category'] == 'official_process' and record['authority'] == 'official'
            and record['scope'] in DOMESTIC_SCOPES)


def load_knowledge(directory):
    """Fail closed on corrupt data; report valid but unsupported records as excluded.

    A reviewed manifest pins every passage digest. Updating records requires an
    explicit manifest review. Hashes detect drift, not malicious local authors.
    """
    directory = Path(directory)
    try:
        manifest = strict_json((directory/'source_manifest.json').read_text(encoding='utf-8-sig'))
        raw = (directory/'knowledge_records.jsonl').read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError):
        raise KnowledgeError('Knowledge files are missing or unreadable; restore data/rag_knowledge') from None
    if not isinstance(manifest, dict) or manifest.get('schema_version') != '1.0' or not isinstance(manifest.get('sources'), list) or not isinstance(manifest.get('passage_sha256'), dict):
        raise KnowledgeError('Invalid knowledge source manifest')
    sources = {}
    for source in manifest['sources']:
        if (not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k].strip()
                for k in ('source_id', 'title', 'url', 'review_status', 'rights_note'))
                or not safe_url(source['url']) or source['source_id'] in sources):
            raise KnowledgeError('Invalid or duplicate source metadata')
        sources[source['source_id']] = source
    records, excluded, ids, texts = [], [], set(), set()
    parsed = []
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = validate_record(strict_json(line))
        except KnowledgeError as exc:
            raise KnowledgeError(f'Knowledge line {number}: {exc}') from None
        pid = record['passage_id']
        text = ' '.join(record['text'].casefold().split())
        if pid in ids or text in texts:
            raise KnowledgeError('Duplicate knowledge ID or passage text')
        ids.add(pid); texts.add(text)
        parsed.append(record)
    for record in parsed:
        pid = record['passage_id']
        source = sources.get(record['source_id'])
        if source is None or source['url'] != record['source_url']:
            raise KnowledgeError('Unknown source ID or mismatched citation URL')
        if manifest['passage_sha256'].get(pid) != digest(record):
            raise KnowledgeError('Knowledge passage differs from reviewed manifest')
        if trusted(record) and source['review_status'] == 'verified_factual_context':
            records.append(record)
        else:
            excluded.append({'passage_id': pid, 'reason': 'Not approved domestic factual context'})
    if set(manifest['passage_sha256']) != ids:
        raise KnowledgeError('Manifest passages do not match knowledge records')
    version = digest({'manifest': manifest, 'records': sorted(records, key=lambda r:r['passage_id'])})
    return {'version': version, 'records': sorted(records, key=lambda r:r['passage_id']),
            'sources': sources, 'excluded': excluded, 'ready': bool(records)}
