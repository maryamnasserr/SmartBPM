"""Run the fixed post-audit experiments; never tune against evaluation results.

Writes only new scientific_audit artifacts. No LLM requests, model replacement,
review mutation, final ML test inference or new legacy-holdout evaluation.
"""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from smartbpm.dashboard import C, load_dashboard_events
from smartbpm.simulation.common import digest, file_hash, write_json, protected_hashes
from smartbpm.simulation.data import load_permitted, Partition
from smartbpm.simulation.evaluation import profile, distances, evaluate, CRITERIA, mc_summary
from smartbpm.simulation.trace_bootstrap import fit_trace_model, simulate_traces
from smartbpm.simulation.structural_repeat import fit_operator, apply_operator
from smartbpm.simulation.repeat_scenario import calibrate, draw_histories, synthetic_events
from smartbpm.ml_advanced import load_advanced_bundle
from smartbpm.ui_recommendations import repository_for
from smartbpm.scenario_service import run_approved_scenario
from smartbpm.research_traceability import validate_research_trace


def largest_shifts(a,b,column):
    x,y = a[column],b[column]
    sx,sy = sum(x.values()),sum(y.values())
    rows = [{'label':k,'training_count':x.get(k,0),'validation_count':y.get(k,0),
             'training_share':x.get(k,0)/sx,'validation_share':y.get(k,0)/sy,
             'share_difference':y.get(k,0)/sy-x.get(k,0)/sx} for k in set(x)|set(y)]
    return sorted(rows,key=lambda r:(-abs(r['share_difference']),r['label']))[:12]


def main():
    out = ROOT/'outputs/reports/scientific_audit'
    design = json.loads((out/'design.json').read_text())
    settings = design['baseline_candidate']
    seeds = tuple(settings['seeds']); number = settings['cases_per_replication']
    if seeds != (27001,27002,27003,27004,27005) or number != 2000:
        raise ValueError('Design changed: review and explicitly version the experiment before execution')
    before = protected_hashes(ROOT)
    repository = repository_for(ROOT)
    reviews = digest([(r['recommendation_id'],r['review_history']) for r in repository.recommendations()])
    generations = digest(repository.generations())
    partitions,split,provenance = load_permitted(ROOT)
    train,validation = partitions['train'],partitions['validation']
    starts = train.events.groupby(C.case)[C.timestamp].min().sort_values()
    cutoff = starts.iloc[len(starts)//2]
    recent_ids = starts.loc[starts.ge(cutoff)].index
    recent_events = train.events.loc[train.events[C.case].isin(recent_ids)].copy()
    if train.events[C.timestamp].max() >= validation.events[C.timestamp].min():
        raise ValueError('Calibration endpoint overlaps evaluation start')
    original = fit_trace_model(train,provenance)
    recent = fit_trace_model(Partition('train',recent_events),{
        **provenance,'correction':'later half of original training by start; fixed before evaluation',
        'recent_start_inclusive':cutoff.isoformat()})
    # Persist immutable input/design identities before evaluating either model.
    write_json(out/'calibration_snapshot.json',{'design_sha256':digest(design),
        'criteria_sha256':digest(CRITERIA),'original_model_id':original['model_id'],
        'recent_model_id':recent['model_id'],'recent_cases':recent['training_cases'],
        'recent_cutoff':cutoff.isoformat(),'calibration_end':train.events[C.timestamp].max().isoformat(),
        'evaluation_start':validation.events[C.timestamp].min().isoformat(),
        'evaluation_previously_examined':True,'calibration_membership_sha256':original['training_id_sha256']})
    baseline,_ = evaluate(original,validation,number,seeds,simulator=simulate_traces)
    corrected,_ = evaluate(recent,validation,number,seeds,simulator=simulate_traces)
    write_json(out/'baseline_before.json',baseline)
    write_json(out/'recent_half_validation.json',corrected)
    train_profile,valid_profile = profile(train.events),profile(validation.events)
    shifts = {'train_to_validation_distances':distances(valid_profile,train_profile),
        'training_metrics':train_profile['metrics'],'validation_metrics':valid_profile['metrics'],
        'activity_shifts':largest_shifts(train_profile,valid_profile,'activity_counts'),
        'transition_shifts':largest_shifts(train_profile,valid_profile,'transition_counts'),
        'validation_only_transitions':{k:v for k,v in valid_profile['transition_counts'].items() if k not in train_profile['transition_counts']},
        'validation_variant_mass_unseen_in_training':sum(v for k,v in valid_profile['variant_counts'].items() if k not in train_profile['variant_counts'])/validation.events[C.case].nunique(),
        'split_counts':split['counts'],'purging_limitations':provenance['limitations']}
    write_json(out/'distribution_shift.json',shifts)

    models,_,ml_report,manifest,ml_validation,importance,_ = load_advanced_bundle(ROOT)
    if ml_report['test_evaluated']:
        raise ValueError('Final ML test policy differs from the audited locked-test design')
    preferred = next(r for r in ml_report['comparison'] if r['family']==ml_report['preferred_model'])
    ml = {'artifacts_predictions_and_validation_metrics_verified':True,'models_retrained':False,
        'selected_model':ml_report['preferred_model'],'validation_cases':len(ml_validation),
        'selected_common_0_5_metrics':preferred['metrics_at_0_5'],
        'exploratory_validation_selected_threshold':preferred['recommended_threshold'],
        'selected_threshold_metrics':preferred['tuned_metrics'],
        'feature_allowlist':manifest['feature_schema'],'test_evaluated':False,
        'selection_rule':ml_report['selection_rule'],'validation_caveat':ml_report['validation_caveat'],
        'permutation_importance':importance.to_dict('records'),
        'methodological_weaknesses':['Label is observed span, not true completion or SLA.',
            'Second-event landmark and recorded source ordering require ingestion-time availability verification.',
            'Singleton/known-positive/overlap exclusions restrict generalization.',
            'Family, F1 threshold and XAI reuse validation; reported values are selected-development evidence.',
            'Calibration diagnostics are not fitted calibration correction; no operational cost-based threshold.',
            'Inner folds inherit an outer-training-derived target threshold, not fully prospective target discovery.',
            'Final test remains locked; independent performance is unresolved.'],
        'source_sha256':{'manifest':file_hash(ROOT/'outputs/models/day11_12/manifest.json'),
            'report':file_hash(ROOT/'outputs/models/day11_12/validation_report.json'),
            'leakage_audit':file_hash(ROOT/'outputs/reports/day7_8_leakage_audit.json')}}
    write_json(out/'ML_audit.json',ml)

    record = next(r for r in repository.recommendations() if not r['generation']['metadata']['mock']
                  and r['review_status']=='approved' and r['content']['intervention_type']=='repeat_probability_adjustment')
    scenario = next(s for s in record['content']['proposed_scenarios'] if s['name']=='conservative')
    structural_design = design['structural_experiment']
    if scenario['relative_change'] != structural_design['relative_change']:
        raise ValueError('Saved approved parameter differs from the fixed research design')
    operator = fit_operator(train,record['content']['target_activity'],scenario['relative_change'])
    # The operator is frozen solely from train; never recompute q on validation.
    write_json(out/'structural_operator.json',operator)
    per_seed = []
    for seed in structural_design['seeds']:
        hypothetical,summary = apply_operator(validation.events,operator,seed)
        changed = profile(hypothetical)
        summary['baseline_metrics'] = valid_profile['metrics']
        summary['scenario_metrics'] = changed['metrics']
        summary['transition_TV_from_original_validation'] = distances(valid_profile,changed)['transition_tv']
        summary['mean_span_difference_by_construction'] = changed['metrics']['mean_days']-valid_profile['metrics']['mean_days']
        if summary['mean_span_difference_by_construction'] != 0:
            raise ValueError('Endpoint-preserving operator unexpectedly changed span')
        per_seed.append(summary)
    structural = {'status':'research-only structural what-if; not production approval for marker deletion',
        'calibration_partition':'train','assessment_partition':'validation','operator':operator,
        'assessment_previously_examined':True,'calibration_frozen_before_assessment':True,
        'paired_unit':'same observed validation cases, not resampled different cases',
        'per_replication':per_seed,
        'selected_cases_MC':mc_summary([r['selected_cases'] for r in per_seed]),
        'event_count_difference_MC':mc_summary([r['scenario_metrics']['average_events']-r['baseline_metrics']['average_events'] for r in per_seed]),
        'repetition_fraction_difference_MC':mc_summary([r['scenario_repeat_probability']-r['baseline_repeat_probability'] for r in per_seed]),
        'duration_effect_estimate':None,
        'independent_intervention_validation':'Unavailable: no treated outcomes. Held-out-from-fitting invariant tests do not validate intervention efficacy.',
        'real_downstream_effects':'Unidentified; only assumed deletion-induced adjacency changes are computed.',
        'code_sha256':{'operator':file_hash(ROOT/'src/smartbpm/simulation/structural_repeat.py'),
                       'experiment':file_hash(Path(__file__))},
        'recommendation_reference':{'id':record['recommendation_id'],'evidence_package_id':record['generation']['package']['package_id'],
            'dataset_sha256':record['generation']['package']['dataset_sha256'],
            'recommendation_scope':record['generation']['package']['scope'],
            'calibration_scope':'restricted mature frozen ML-training population, simulation train only',
            'assessment_scope':'simulation validation subset, not full-log population',
            'approval_preserved':True,'additional_structural_assumptions_operationally_approved':False}}
    write_json(out/'structural_whatif.json',structural)

    traced,_,_ = run_approved_scenario(ROOT,repository,record['recommendation_id'],scenario['name'])
    validate_research_trace(traced)
    previous = json.loads((ROOT/'outputs/reports/day30_32/scenario_comparison.json').read_text())
    write_json(out/'traced_comparison.json',traced)
    # This is an explicitly exploratory assumption contrast, not another
    # predictive candidate or a new held-out evaluation. Both arms start with
    # exactly the already-existing retrospective mixture baseline draws.
    contrast_design = {'status':'post-primary-results diagnostic, not confirmatory',
        'question':'How much does the span result depend on the assumed intervention representation?',
        'baseline':'Exact existing full-scope mixture baseline draws',
        'seeds':traced['seeds'],'cases_per_replication':traced['cases_per_replication'],
        'thinning_seeds':[s+100000 for s in traced['seeds']],
        'operator_probability_source':'Frozen original simulation-training calibration; never refitted on these histories',
        'validation_claim':'None; same-population retrospective assumption sensitivity only'}
    write_json(out/'contrast_design.json',contrast_design)
    mixture,_ = calibrate(ROOT,record['content']['target_activity'],record['generation']['package']['scope'],
                          record['generation']['package']['dataset_sha256'])
    if mixture['model_id'] != traced['model_id']:
        raise ValueError('Assumption contrast baseline model changed')
    contrast = []
    for row in traced['per_replication']:
        seed = row['seed']
        draws = draw_histories(mixture,traced['cases_per_replication'],seed,mixture['baseline_probability'])
        base_events = synthetic_events(mixture,draws)
        base_metrics = profile(base_events)['metrics']
        if any(not np.isclose(base_metrics[k],row['baseline'][k]) for k in base_metrics):
            raise ValueError('Assumption contrast does not share the same baseline')
        changed,applied = apply_operator(base_events,operator,seed+100000)
        metrics = profile(changed)['metrics']
        contrast.append({'seed':seed,'same_baseline_verified':True,'baseline':row['baseline'],
            'mixture_scenario':row['scenario'],
            'structural_scenario':{**metrics,'target_repetition_rate':applied['scenario_repeat_probability']},
            'structural_removed_events':applied['removed_events'],
            'structural_duration_effect_estimate':None,
            'structural_new_unseen_bypasses':applied['bypasses_unseen_in_training']})
    write_json(out/'model_assumption_contrast.json',{'design':contrast_design,'per_replication':contrast,
        'interpretation':'Identical baseline observations support different imposed scenario representations. '
            'Mixture span change is composition; structural span change is fixed at zero by assumption. '
            'Neither identifies the causal duration effect of preventing an actual submission.'})
    timestamp_log = load_dashboard_events(ROOT/'data/processed/domestic_declarations_cleaned.parquet')
    timestamp_audit = {'timestamp_columns':[c for c in timestamp_log if 'timestamp' in c.lower()],
        'lifecycle_values':timestamp_log['lifecycle:transition'].value_counts().to_dict() if 'lifecycle:transition' in timestamp_log else None,
        'zero_elapsed_adjacent_pairs':int(timestamp_log.groupby(C.case)[C.timestamp].diff().eq(pd.Timedelta(0)).sum()),
        'service_queue_capacity_identified':False,'completion_certified':False}
    write_json(out/'timestamp_limitations.json',timestamp_audit)
    summary = {'baseline_before_accepted':baseline['all_criteria_met'],
        'recent_half_candidate_accepted':corrected['all_criteria_met'],
        'before_failed_criteria':[k for k,v in baseline['acceptance'].items() if not v['passed']],
        'after_failed_criteria':[k for k,v in corrected['acceptance'].items() if not v['passed']],
        'new_model_adopted':False,'thresholds_changed':False,'evaluation_tuned':False,
        'fresh_independent_holdout_claimed':False,'legacy_holdout_reevaluated':False,
        'structural_invariants_passed':all(r['endpoints_preserved'] and r['unrelated_events_preserved'] for r in per_seed),
        'structural_causal_duration_effect_identified':False,
        'ML_artifacts_verified_not_retrained':True,'ML_test_evaluated':False,
        'traceability_verified':True,'previous_mixture_numerical_results_unchanged':previous['comparison']==traced['comparison'],
        'assumption_contrast_baselines_identical':all(r['same_baseline_verified'] for r in contrast),
        'protected_files_unchanged':before==protected_hashes(ROOT),
        'reviews_unchanged':reviews==digest([(r['recommendation_id'],r['review_history']) for r in repository.recommendations()]),
        'generations_unchanged':generations==digest(repository.generations()),'Groq_requests':0}
    if not all(summary[k] for k in ['protected_files_unchanged','reviews_unchanged','generations_unchanged']):
        raise ValueError('Protected artifact or saved state changed')
    write_json(out/'summary.json',summary)
    print(json.dumps(summary,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
