"""Self-contained research provenance for scenario exports, not new LLM input."""
from copy import deepcopy
from pathlib import Path

import numpy as np

from smartbpm.simulation.common import digest, file_hash

ML_KINDS = frozenset({'predictive_association','global_xai','local_xai'})


def build_traceability(record, model, report):
    if record['review_status'] != 'approved' or record['generation']['metadata']['mock']:
        raise ValueError('Research trace requires a currently approved real recommendation')
    package = record['generation']['package']
    if package['dataset_sha256'] != model['provenance']['dataset_sha256'] or package['scope'] != model['provenance']['scope']:
        raise ValueError('Research trace population mismatch')
    # This descriptive context is measured after generation, never retroactively
    # described as evidence supplied to/cited by the original LLM recommendation.
    groups = {}
    if model.get('engine') == 'observed-gap-scaling-1.0':
        from smartbpm.simulation.gap_scenario import edge_positions
        def member(template):
            return bool(edge_positions(template['activities'], model['source_activity'], model['target_activity']))
        names, method = ('contains_edge', 'no_edge'), 'Weighted historical case spans conditional on containing the cited transition in the exact calibrated scope.'
    else:
        def member(template):
            return template['activities'].count(model['target_activity']) > 1
        names, method = ('repeated', 'not_repeated'), 'Weighted historical case spans conditional on target repetition in the exact calibrated scope.'
    for flag in (False, True):
        durations = []
        for template in model['trace']['templates']:
            if member(template) == flag:
                durations.extend([sum(template['gaps_ns'])/86_400_000_000_000]*template['count'])
        if not durations:
            if names[0] == 'repeated':
                raise ValueError('Research trace requires both repetition groups')
            groups[names[0] if flag else names[1]] = {'cases':0,'mean_recorded_span_days':None,'median_recorded_span_days':None}
            continue
        groups[names[0] if flag else names[1]] = {
            'cases':len(durations),'mean_recorded_span_days':float(np.mean(durations)),
            'median_recorded_span_days':float(np.median(durations))}
    supplied_ml = [e['evidence_id'] for e in package['evidence'] if e['kind'] in ML_KINDS]
    cited_ml = [e['evidence_id'] for e in record['evidence_provenance'] if e['kind'] in ML_KINDS]
    assets = Path(__file__).parent
    files = ['scenario_service.py','research_traceability.py','simulation/repeat_scenario.py',
             'simulation/gap_scenario.py','interventions_catalog.py',
             'simulation/evaluation.py','recommendation_validation.py','schemas/recommendations-v1.json']
    trace = {
        'trace_version':'1.0',
        'dataset':deepcopy(model['provenance']),
        'analysis':{'version':package['analysis_version'],'scope':package['scope'],
                    'evidence_package_id':package['package_id'],
                    'cited_findings':deepcopy(record['evidence_provenance'])},
        'performance_context':{'target_activity':model['target_activity'],'groups':groups,
            'method':method,
            'provided_to_original_llm':False,'cited_by_original_recommendation':False,
            'interpretation':'Additional descriptive context only. Association does not establish avoidability, causation or time saved.'},
        'ML_relationship':{'supplied_evidence_ids':supplied_ml,'cited_evidence_ids':cited_ml,
            'causal_parameter_link':None,
            'interpretation':'No ML finding was cited; do not invent an ML-to-intervention link.' if not cited_ml else
                'ML evidence is predictive association, not a causal intervention parameter.'},
        'recommendation':{'id':record['recommendation_id'],'content':deepcopy(record['content']),
            'generation_id':record['generation']['generation_id'],
            'generation_content_hash':record['generation']['content_hash'],
            'provider':record['generation']['metadata'].get('provider'),
            'model':record['generation']['metadata'].get('model'),
            'prompt_sha256':record['generation']['metadata'].get('prompt_sha256')},
        'approval':{'status':record['review_status'],'notes':record['review_notes'],
                    'history':deepcopy(record['review_history'])},
        'evaluation_distinctions':{'evidence_validity':'Verified schema, exact citations and dataset/scope binding.',
            'simulation_compatibility':report['engine'],
            'operational_mechanism_validated':False,'real_world_feasibility':'unverified',
            'causal_duration_effect_identified':False},
        'simulation':{'engine':report['engine'],'model_id':report['model_id'],
            'scenario_name':report['scenario_name'],'target_activity':report['target_activity'],
            'parameter':report['parameter'],'original_value':report['original_value'],
            'proposed_value':report['proposed_value'],'relative_change':report['relative_change'],
            'cases_per_replication':report['cases_per_replication'],'seeds':deepcopy(report['seeds']),
            'baseline_validation_scope':report['baseline_validation']['validation_scope'],
            'baseline_validation_sha256':digest(report['baseline_validation']),
            'comparison_sha256':digest(report['comparison'])},
        'limitations':deepcopy(report['assumptions']),
        'code_sha256':{name:file_hash(assets/name) for name in files},
    }
    if record['generation']['metadata'].get('rag') is not None:
        # Exact historical source snapshot, never retroactively replaced by today's KB.
        trace['rag'] = deepcopy(record['generation']['metadata']['rag'])
    trace['trace_id'] = digest(trace)
    return trace


def validate_research_trace(report):
    trace = report['research_trace']
    if trace['trace_id'] != digest({k:v for k,v in trace.items() if k!='trace_id'}):
        raise ValueError('Research trace integrity failure')
    simulation = trace['simulation']
    fields = ['engine','model_id','scenario_name','target_activity','parameter','original_value',
              'proposed_value','relative_change','cases_per_replication','seeds']
    if any(simulation[k] != report[k] for k in fields) or simulation['comparison_sha256'] != digest(report['comparison']) or simulation['baseline_validation_sha256'] != digest(report['baseline_validation']):
        raise ValueError('Research trace does not match comparison/configuration')
    if trace['dataset'] != report['dataset'] or trace['recommendation']['id'] != report['recommendation_id'] or trace['approval']['status'] != 'approved':
        raise ValueError('Research trace dataset/recommendation/approval mismatch')
    return True
