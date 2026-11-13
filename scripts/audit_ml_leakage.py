"""Read-only ML/XAI leakage and artifact audit on the SAVED models (no fitting, no test rows).

    .\\.venv\\Scripts\\python.exe scripts/audit_ml_leakage.py            # prints a JSON report

Every read of the ML-ready / ML-audit Parquet is predicate-filtered to train/validation; a guard raises if any
read of those files could return test-partition rows. The locked test partition is never loaded, transformed,
predicted or scored. The cleaned event log is read only to recompute features of train/validation case IDs.
"""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

ML_FILES = ('domestic_declarations_ml_ready.parquet', 'domestic_declarations_ml_audit.parquet')
DEVELOPMENT = {'train', 'validation'}


def _allowed(filters):
    """True only when the filters restrict 'split' to a subset of train/validation."""
    for column, op, value in filters or []:
        if column == 'split' and op == '==' and value in DEVELOPMENT:
            return True
        if column == 'split' and op == 'in' and set(value) <= DEVELOPMENT:
            return True
    return False


def guard_test_rows(read_parquet=pd.read_parquet):
    """Wrap pandas.read_parquet so ML files can only be read without test rows."""
    def guarded(path, *args, **kwargs):
        if Path(str(path)).name in ML_FILES and not _allowed(kwargs.get('filters')):
            raise PermissionError(f'Refusing to read {Path(str(path)).name} without a train/validation split filter')
        return read_parquet(path, *args, **kwargs)
    return guarded


def audit(root=ROOT):
    from smartbpm.dashboard import C, load_dashboard_events
    from smartbpm.ml_advanced import load_advanced_bundle
    from smartbpm.ml_evaluation import evaluate
    from smartbpm.ml_features import FEATURES, prefix_features
    from smartbpm.ml_training import TARGET
    from smartbpm.ml_xai import global_importance, local_explanation
    root = Path(root)
    models, predictions, report, manifest, validation, importance, background = load_advanced_bundle(root)
    ready = root / 'data/processed/domestic_declarations_ml_ready.parquet'
    train = pd.read_parquet(ready, filters=[('split', '==', 'train')])
    threshold = manifest['outcome_threshold_days']
    checks = {}

    # 1. Model inputs: exactly the six approved prefix features in every saved pipeline.
    checks['saved_pipelines_use_only_six_features'] = {
        family: list(model.feature_names_in_) == FEATURES for family, model in models.items()}

    # 2. Features recomputed from the first two recorded events of the cleaned log (train + validation IDs only).
    development = pd.concat([train, validation], ignore_index=True)
    events = load_dashboard_events(root / 'data/processed/domestic_declarations_cleaned.parquet')
    events = events.loc[events[C.case].isin(set(development[C.case]))]
    recomputed = prefix_features(events).set_index(C.case).loc[development[C.case]]
    checks['features_equal_first_two_events'] = {
        name: bool(np.array_equal(recomputed[name].to_numpy(), development[name].to_numpy())) for name in FEATURES}
    checks['prediction_timestamp_is_second_event'] = bool(
        (recomputed['second_timestamp'].to_numpy() == development['prediction_timestamp'].to_numpy()).all())

    # 3. Preprocessing fitted on training rows only (inspect the fitted transformers of the selected forest).
    forest = models[report['preferred_model']]
    preprocess = forest.named_steps['preprocess']
    elapsed = preprocess.named_transformers_['elapsed']
    train_elapsed = train.prefix_elapsed_hours.to_numpy(dtype=float)
    union_elapsed = development.prefix_elapsed_hours.to_numpy(dtype=float)
    checks['elapsed_imputer_median_is_train_median'] = bool(np.isclose(elapsed.named_steps['impute'].statistics_[0], np.median(train_elapsed)))
    checks['elapsed_scaler_mean_is_train_mean'] = bool(np.isclose(elapsed.named_steps['scale'].mean_[0], np.log1p(train_elapsed).mean()))
    checks['elapsed_scaler_mean_differs_from_train_plus_validation'] = bool(
        not np.isclose(elapsed.named_steps['scale'].mean_[0], np.log1p(union_elapsed).mean()))
    encoder = preprocess.named_transformers_['category'].named_steps['encode']
    columns = preprocess.transformers_[1][2]
    as_text = lambda frame, name: sorted(frame[name].map(lambda v: str(int(v)) if name.startswith('utc_') else v).unique())
    checks['one_hot_categories_are_train_categories'] = {
        name: list(categories) == as_text(train, name) for name, categories in zip(columns, encoder.categories_)}

    # 4. Partition membership and chronology (test boundary from saved metadata only).
    ids = {name: hashlib.sha256('\n'.join(sorted(frame[C.case])).encode()).hexdigest()
           for name, frame in (('train', train), ('validation', validation))}
    checks['train_validation_ids_match_manifest_hashes'] = {
        name: ids[name] == manifest['partition_id_sha256'][name] for name in ids}
    checks['train_validation_disjoint'] = not set(train[C.case]) & set(validation[C.case])
    test_start = pd.Timestamp(manifest['test_start'])
    checks['train_before_validation_before_test_start'] = bool(
        train.prediction_timestamp.max() < pd.Timestamp(manifest['validation_start']) <= validation.prediction_timestamp.min()
        and validation.prediction_timestamp.max() < test_start)
    checks['row_counts'] = {'train': len(train), 'validation': len(validation),
                            'test_from_manifest_only': manifest['partition_counts']['test']}

    # 5. Endpoint purging and target definition (train/validation audit rows only).
    audit_path = root / 'data/processed/domestic_declarations_ml_audit.parquet'
    case_audit = pd.read_parquet(audit_path, filters=[('split', 'in', ['train', 'validation'])])
    unresolved = case_audit.loc[case_audit.eligibility.eq('unresolved_eligible')]
    checks['train_labels_end_before_validation_start'] = bool(
        unresolved.loc[unresolved.split.eq('train'), 'end_timestamp'].max() < pd.Timestamp(manifest['validation_start']))
    checks['validation_labels_end_before_test_start'] = bool(
        unresolved.loc[unresolved.split.eq('validation'), 'end_timestamp'].max() < test_start)
    checks['threshold_is_train_only_p75'] = bool(
        float(case_audit.loc[case_audit.split.eq('train'), 'elapsed_days'].quantile(.75)) == threshold)
    labels = unresolved.set_index(C.case).loc[development[C.case]]
    checks['target_equals_span_above_threshold'] = bool(
        np.array_equal(development[TARGET].to_numpy(), labels.elapsed_days.gt(threshold).astype(int).to_numpy()))
    checks['no_known_positive_in_development_rows'] = bool(development.prefix_elapsed_hours.le(threshold * 24).all())

    # 6. Validation metrics recomputed from the saved models vs stored report.
    metrics = {}
    for row in report['comparison']:
        family = row['family']
        p = predictions[family + '_probability'].to_numpy()
        at_half, tuned = evaluate(validation[TARGET], p, .5), evaluate(validation[TARGET], p, row['recommended_threshold'])
        metrics[family] = {'stored_ap': row['average_precision'], 'recomputed_ap': at_half['average_precision'],
                           'stored_roc_auc': row['roc_auc'], 'recomputed_roc_auc': at_half['roc_auc'],
                           'decision_threshold': row['recommended_threshold'],
                           'stored_f1_at_threshold': row['tuned_metrics']['f1'], 'recomputed_f1_at_threshold': tuned['f1'],
                           'identical': at_half == row['metrics_at_0_5'] and tuned == row['tuned_metrics']}
    checks['validation_metrics'] = metrics

    # 7. XAI fidelity on the saved model, validation rows and training background only.
    positions = [0, len(validation) // 2, len(validation) - 1]
    errors = []
    for position in positions:
        explanation = local_explanation(forest, validation.iloc[[position]][FEATURES], background)
        errors.append(float(explanation['absolute_reconstruction_error']))
    checks['xai_local_reconstruction_error_max'] = max(errors)
    recomputed_importance = global_importance(forest, validation)
    saved = importance.set_index('feature').loc[recomputed_importance.feature]
    checks['xai_permutation_importance_reproduced'] = bool(
        np.allclose(saved.mean_ap_drop.to_numpy(), recomputed_importance.mean_ap_drop.to_numpy(), atol=1e-12))
    checks['background_is_training_cases'] = set(manifest['background_training_case_ids']) <= set(train[C.case])

    params = forest.named_steps['model'].get_params()
    return {'selected_model': report['preferred_model'],
            'hyperparameters': {k: params[k] for k in ('n_estimators', 'max_depth', 'min_samples_leaf', 'max_features',
                                                       'max_samples', 'random_state')},
            'threshold_days': threshold, 'test_evaluated_in_report': report['test_evaluated'], 'checks': checks}


def main():
    pd.read_parquet = guard_test_rows(pd.read_parquet)
    print(json.dumps(audit(), indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
