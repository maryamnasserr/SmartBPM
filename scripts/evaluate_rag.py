"""Offline retrieval evaluation and optional paired request preparation; never calls Groq."""
import argparse
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.rag_knowledge import load_knowledge, digest
from smartbpm.rag_retrieval import retrieve_passages, retrieve_context, CONFIG
from smartbpm.recommendation_evidence import validate_package, canonical
from smartbpm.recommendation_llm import messages_for

CASES = [
    {'id':'resubmission','query':'rejection resubmission repeat','relevant':['OFF-003']},
    {'id':'permission','query':'prior travel permit permission','relevant':['OFF-001']},
    {'id':'approval','query':'approval supervisor payment director','relevant':['OFF-002']},
    {'id':'coverage','query':'pilot department university coverage','relevant':['OFF-004']},
    {'id':'limitations','query':'bottlenecks throughput questions','relevant':['OFF-006']},
    {'id':'cross_process','query':'international budget overspend percentages','relevant':[]},
    {'id':'unrelated','query':'quantum photons galaxies','relevant':[]},
    {'id':'empty','query':'','relevant':[]},
]
RUBRIC = ['factual_correctness','process_rule_awareness','citation_validity',
          'domestic_scope_relevance','unsupported_claims','actionability',
          'simulation_compatibility','explanation_quality']


def evaluate(knowledge):
    rows=[]
    for case in CASES:
        started=time.perf_counter()
        found=[r['passage_id'] for r in retrieve_passages(knowledge,case['query'])]
        elapsed=(time.perf_counter()-started)*1000
        relevant=set(case['relevant']);hits=len(relevant & set(found))
        rows.append({**case,'retrieved':found,'retrieval_ms':elapsed,
                     'precision':hits/len(found) if found else None,
                     'recall':hits/len(relevant) if relevant else None,
                     'empty_correct':not found if not relevant else None,
                     'top_one_correct':found[0] in relevant if found and relevant else None})
    return {'knowledge_version':knowledge['version'],'retrieval_config':CONFIG,'cases':rows,
            'macro_recall_nonempty':sum(r['recall'] for r in rows if r['recall'] is not None)/5,
            'top_one_accuracy_nonempty':sum(bool(r['top_one_correct']) for r in rows if r['relevant'])/5,
            'correct_empty_cases':sum(r['empty_correct'] is True for r in rows),
            'limitation':'Tiny hand-authored development set, not an independent retrieval benchmark or evidence of better recommendations.'}


def prepare_pair(knowledge,package):
    validate_package(package)
    context=retrieve_context(knowledge,package)
    return {'study_version':'1.0','evidence_package_id':package['package_id'],
            'evidence_sha256':digest(package),'rag_context':context,
            'comparable_settings':{'model':'openai/gpt-oss-20b','temperature':.1,
                'max_completion_tokens':2048,'context_tokens':8192,'reasoning_effort':'low'},
            'arms':{'A_without_RAG':messages_for(package,1),'B_with_RAG':messages_for(package,1,rag=context)},
            'ratings':{arm:{metric:None for metric in RUBRIC} for arm in ('A','B')},
            'executed':False,'conclusion':None,
            'instruction':'Requests prepared offline only. Live execution requires explicit user authorization; model outputs need independent review.'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path,help='Optional exported verified evidence JSON; never a raw event log')
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/reports/rag/retrieval_evaluation.json')
    args=parser.parse_args(argv)
    knowledge=load_knowledge(ROOT/'data/rag_knowledge')
    result={'retrieval':evaluate(knowledge)}
    if args.evidence:
        result['paired_study']=prepare_pair(knowledge,json.loads(args.evidence.read_text(encoding='utf-8-sig')))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print('Offline evaluation written to',args.output)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
