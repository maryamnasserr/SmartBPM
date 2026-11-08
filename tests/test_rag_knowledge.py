"""Curated knowledge trust boundaries and deterministic lexical known answers."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import pytest

from smartbpm.rag_knowledge import KnowledgeError, digest, load_knowledge
from smartbpm.rag_retrieval import retrieve_passages, retrieve_context
from smartbpm.rag_validation import validate_context
from test_recommendations import package

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def knowledge():
    return load_knowledge(ROOT/'data/rag_knowledge')


@pytest.fixture
def corpus(tmp_path):
    target = tmp_path/'knowledge'
    shutil.copytree(ROOT/'data/rag_knowledge', target, ignore=shutil.ignore_patterns('index'))
    return target


def rewrite(corpus, change):
    records = [json.loads(s) for s in (corpus/'knowledge_records.jsonl').read_text().splitlines()]
    manifest = json.loads((corpus/'source_manifest.json').read_text())
    change(records, manifest)
    manifest['passage_sha256'] = {r['passage_id']:digest(r) for r in records}
    (corpus/'knowledge_records.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    (corpus/'source_manifest.json').write_text(json.dumps(manifest))


def test_curated_ready_and_original_flags(knowledge):
    assert knowledge['ready'] and len(knowledge['records']) == 5
    assert all(not r['license_checked'] for r in knowledge['records'])
    assert {r['source_id'] for r in knowledge['records']} == {'S1'}


def test_missing_files(tmp_path):
    with pytest.raises(KnowledgeError, match='missing or unreadable'):
        load_knowledge(tmp_path)


@pytest.mark.parametrize('text', ['{', '{"a":1,"a":2}', '{"a":NaN}', 'null', '{}', '[]'])
def test_malformed_jsonl(corpus, text):
    (corpus/'knowledge_records.jsonl').write_text(text)
    with pytest.raises(KnowledgeError):
        load_knowledge(corpus)


@pytest.mark.parametrize('field,value', [('source_url','javascript:alert(1)'), ('source_id','S99'),
    ('scope','all_processes'), ('title',''), ('retrieval_eligible','yes'), ('category','trusted_because_I_say_so')])
def test_invalid_metadata(corpus,field,value):
    rewrite(corpus, lambda rows,manifest: rows[0].update({field:value}))
    with pytest.raises(KnowledgeError):
        load_knowledge(corpus)


@pytest.mark.parametrize('mode',['id','text'])
def test_duplicates(corpus,mode):
    rewrite(corpus, lambda rows,m: rows[1].update({('passage_id' if mode=='id' else 'text'):rows[0]['passage_id' if mode=='id' else 'text']}))
    with pytest.raises(KnowledgeError,match='Duplicate'):
        load_knowledge(corpus)


@pytest.mark.parametrize('change',[{'verification_status':'unverified'}, {'reuse_review':'unchecked'},
    {'authority':'third_party_unverified'}, {'scope':'international_and_permit'}, {'retrieval_eligible':False}])
def test_unsupported_excluded(corpus,change):
    rewrite(corpus, lambda rows,m:rows[0].update(change))
    knowledge=load_knowledge(corpus)
    assert len(knowledge['records'])==4 and knowledge['excluded'][0]['passage_id']=='OFF-001'


def test_manifest_detects_unreviewed_change(corpus):
    path=corpus/'knowledge_records.jsonl'
    path.write_text(path.read_text().replace('advance travel permission','a mandatory permit'))
    with pytest.raises(KnowledgeError,match='differs'):
        load_knowledge(corpus)


@pytest.mark.parametrize('query,expected',[
    ('rejection resubmission repeat', 'OFF-003'), ('prior travel permit permission', 'OFF-001'),
    ('approval supervisor payment director', 'OFF-002'), ('pilot department university coverage', 'OFF-004'),
    ('bottlenecks throughput questions', 'OFF-006')])
def test_relevant_known_answers(knowledge,query,expected):
    assert retrieve_passages(knowledge,query)[0]['passage_id']==expected


@pytest.mark.parametrize('query',['','quantum photons galaxies','international budget overspend percentages'])
def test_irrelevant_empty(knowledge,query):
    assert retrieve_passages(knowledge,query)==[]


def test_defensive_scope_filter(knowledge):
    modified=deepcopy(knowledge)
    modified['records'][0]['scope']='international_and_permit'
    assert not retrieve_passages(modified,'prior travel permit permission')


def test_stable_snapshot_and_version_change(knowledge,package,corpus):
    first=retrieve_context(knowledge,package)
    assert first==retrieve_context(load_knowledge(ROOT/'data/rag_knowledge'),package)
    validate_context(first,package['package_id'],require_passages=True)
    rewrite(corpus, lambda rows,m:rows[0].update(limitations='Additional review restriction.'))
    second=retrieve_context(load_knowledge(corpus),package)
    assert second['knowledge_version']!=first['knowledge_version'] and second['context_id']!=first['context_id']
    damaged=deepcopy(first);damaged['passages'][0]['text']='Changed'
    with pytest.raises(KnowledgeError,match='integrity'):
        validate_context(damaged)
    with pytest.raises(KnowledgeError,match='different'):
        validate_context(first,'x'*64)
